"""PhotoNest - 로컬 AI: 얼굴 검출·임베딩·인물 클러스터링, 동물 검출 (ONNX, 오프라인)"""
from __future__ import annotations

import io
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from PySide6.QtCore import QThread, Signal

import db
import media

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

BASE_DIR = Path(__file__).resolve().parent
# 번들(exe)에서는 모델이 _MEIPASS/models 에 들어 있으므로 읽기 전용 자원 폴더를 기준으로 한다.
MODELS_DIR = db.RES_DIR / "models"
YUNET_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_PATH = MODELS_DIR / "face_recognition_sface_2021dec.onnx"
YOLOX_PATH = MODELS_DIR / "object_detection_yolox_2022nov.onnx"
MOBILE_PATH = MODELS_DIR / "mobilenetv2-7.onnx"

MODEL_URLS = {
    MOBILE_PATH.name: "https://media.githubusercontent.com/media/onnx/models/main/validated/vision/classification/mobilenet/model/mobilenetv2-7.onnx",
    YUNET_PATH.name: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    SFACE_PATH.name: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    YOLOX_PATH.name: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/object_detection_yolox/object_detection_yolox_2022nov.onnx",
}

FACE_SIM_THRESHOLD = 0.42      # 같은 사람으로 묶는 코사인 유사도 기준 (SFace)
FACE_MIN_SCORE = 0.75         # 얼굴 검출 최소 신뢰도
FACE_MIN_SIZE = 24            # 최소 얼굴 크기(px, 축소 이미지 기준)
ANIMAL_CONF = 0.40            # 동물 검출 최소 신뢰도
CONTEXT_CONF = 0.20          # 얼굴 판정에만 사용하는 사람·동물 후보
FACE_ALONE_SCORE = 0.90      # 사람과 동물 영역이 모두 겹치는 경우
ANIM_SIZE = 640

ANIMAL_CLASSES = {14, 15, 16, 17, 18, 19, 20, 21, 22, 23}
COCO_NAMES = {
    14: "bird", 15: "cat", 16: "dog", 17: "horse", 18: "sheep",
    19: "cow", 20: "elephant", 21: "bear", 22: "zebra", 23: "giraffe",
}


def models_present() -> bool:
    return all(p.exists() and p.stat().st_size > 100_000 for p in (YUNET_PATH, SFACE_PATH, YOLOX_PATH, MOBILE_PATH))


def _loadable_path(p: Path) -> Path:
    """OpenCV dnn은 Windows에서 비-ASCII(한글 등) 경로를 열지 못한다(ANSI 코드페이지 문제).

    경로에 비-ASCII 문자가 있으면 모델을 ASCII 전용 임시 폴더로 복사한 경로를 반환하고,
    ASCII 경로면 원본 경로를 그대로 반환한다.
    """
    try:
        if p.exists() and str(p).isascii():
            return p
        if not p.exists():
            return p
    except OSError:
        return p
    import os
    import shutil
    import tempfile
    cand = Path(tempfile.gettempdir()) / "PhotoNest_models"
    if not str(cand).isascii():
        alt = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Temp" / "PhotoNest_models"
        if str(alt).isascii():
            cand = alt
    if not str(cand).isascii():
        return p  # ASCII 경로를 만들 수 없으면 원본으로 시도
    try:
        cand.mkdir(parents=True, exist_ok=True)
        dst = cand / p.name
        src_size = p.stat().st_size
        if not (dst.exists() and dst.stat().st_size == src_size):
            shutil.copy2(p, dst)
        return dst
    except OSError:
        return p


def download_models(progress_cb=None) -> bool:
    """모델 파일이 없으면 내려받는다. (배포 시 models/ 폴더를 함께 넣으면 불필요)"""
    import urllib.request
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in MODEL_URLS.items():
        dst = MODELS_DIR / name
        if dst.exists() and dst.stat().st_size > 100_000:
            continue
        if progress_cb:
            progress_cb(f"모델 다운로드: {name}")
        tmp = dst.with_suffix(".part")
        try:
            urllib.request.urlretrieve(url, tmp)
            tmp.replace(dst)
        except Exception:
            tmp.unlink(missing_ok=True)
            return False
    return models_present()


# ------------------------------------------------------------------ 이미지 로드
def load_rgb(path: str, max_side: int = 1600) -> np.ndarray | None:
    """AI 입력용 RGB uint8 배열 (EXIF 회전 적용, 축소)."""
    try:
        ext = media.ext_of(path)
        if media.is_raw(ext):
            if not media.HAS_RAWPY:
                return None
            import rawpy
            with rawpy.imread(path) as raw:
                arr = raw.postprocess(half_size=True, use_camera_wb=True)
            im = Image.fromarray(arr)
        else:
            im = Image.open(path)
            im.load()
            im = ImageOps.exif_transpose(im)
            if im.mode != "RGB":
                im = im.convert("RGB")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return np.asarray(im, dtype=np.uint8)
    except Exception:
        return None


# ------------------------------------------------------------------ 얼굴
class FaceEngine:
    def __init__(self):
        self.detector = cv2.FaceDetectorYN.create(
            str(_loadable_path(YUNET_PATH)), "", (320, 320), FACE_MIN_SCORE, 0.3, 5000)
        self.recognizer = cv2.FaceRecognizerSF.create(str(_loadable_path(SFACE_PATH)), "")

    def detect(self, rgb: np.ndarray):
        """반환: list of dict(x,y,w,h 정규화, score, vec(float32 128, L2 정규화), crop_jpeg bytes)"""
        h0, w0 = rgb.shape[:2]
        # 얼굴 검출은 최대 1280px 로
        scale = 1.0
        small = rgb
        if max(h0, w0) > 1280:
            scale = 1280.0 / max(h0, w0)
            small = cv2.resize(rgb, (int(w0 * scale), int(h0 * scale)), interpolation=cv2.INTER_AREA)
        sh, sw = small.shape[:2]
        bgr = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
        self.detector.setInputSize((sw, sh))
        try:
            _, faces = self.detector.detect(bgr)
        except Exception:
            return []
        if faces is None or len(faces) == 0:
            return []
        out = []
        for row in faces:
            x, y, fw, fh = [float(v) for v in row[:4]]
            score = float(row[-1])
            if fw < FACE_MIN_SIZE or fh < FACE_MIN_SIZE or score < FACE_MIN_SCORE:
                continue
            try:
                aligned = self.recognizer.alignCrop(bgr, row)
                feat = self.recognizer.feature(aligned).reshape(-1).astype(np.float32)
                n = float(np.linalg.norm(feat)) or 1.0
                feat = feat / n
                ok, buf = cv2.imencode(".jpg", aligned, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
                crop = buf.tobytes() if ok else None
            except Exception:
                continue
            x = max(0.0, x / sw)
            y = max(0.0, y / sh)
            out.append({"x": x, "y": y, "w": min(1.0 - x, fw / sw), "h": min(1.0 - y, fh / sh),
                        "score": score, "vec": feat, "crop": crop})
        return out


def is_human_face(face, regions, pet_score):
    """사진 전체가 아닌 얼굴 범위와 겹치는 검출 결과만 비교한다."""
    if pet_score >= 0.55:
        return False
    x, y, w, h = (face[k] for k in ("x", "y", "w", "h"))
    if w <= 0 or h <= 0:
        return False
    person = animal = 0.0
    for box in regions or ():
        bx, by, bw, bh = (box[k] for k in ("x", "y", "w", "h"))
        dx = max(0, min(x + w, bx + bw) - max(x, bx))
        dy = max(0, min(y + h, by + bh) - max(y, by))
        if dx * dy < 0.6 * w * h:
            continue
        if box["label"] == "person":
            # 안고 있는 동물이 사람의 몸통 영역에 들어오는 경우를 구분한다.
            if y + h / 2 <= by + 0.55 * bh:
                person = max(person, box["conf"])
        else:
            animal = max(animal, box["conf"])
    if animal:
        return person > animal and face["score"] >= FACE_ALONE_SCORE
    return bool(person) or pet_score < 0.20 or face["score"] >= FACE_ALONE_SCORE


# ------------------------------------------------------------------ 동물 (YOLOX)
class AnimalEngine:
    def __init__(self):
        self.net = cv2.dnn.readNet(str(_loadable_path(YOLOX_PATH)))
        self.classifier = cv2.dnn.readNetFromONNX(np.frombuffer(MOBILE_PATH.read_bytes(), np.uint8))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
        self.mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
        self.std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)
        grids, strides = [], []
        for stride in (8, 16, 32):
            n = ANIM_SIZE // stride
            xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            grids.append(np.stack((xv, yv), 2).reshape(1, -1, 2))
            strides.append(np.full((1, n * n, 1), stride, dtype=np.float32))
        self.grids = np.concatenate(grids, 1).astype(np.float32)
        self.strides = np.concatenate(strides, 1)
        self._out_names = self.net.getUnconnectedOutLayersNames()

    def detect(self, rgb: np.ndarray):
        return self.animals(rgb, self.detect_regions(rgb))

    def pet_scores(self, rgb, box, pad=0.10):
        """ImageNet 개 118종과 집고양이 5종의 확률을 각각 합산한다."""
        height, width = rgb.shape[:2]
        x, y, w, h = (box[k] for k in ("x", "y", "w", "h"))
        left, top = max(0, int((x - pad*w)*width)), max(0, int((y - pad*h)*height))
        right = min(width, int((x + (1+pad)*w)*width))
        bottom = min(height, int((y + (1+pad)*h)*height))
        if right <= left or bottom <= top:
            return 0., 0.
        crop = cv2.resize(rgb[top:bottom, left:right], (224, 224)).astype(np.float32)
        self.classifier.setInput(cv2.dnn.blobFromImage((crop / 255. - self.mean) / self.std))
        logits = self.classifier.forward().reshape(-1)
        prob = np.exp(logits - logits.max())
        prob /= prob.sum()
        return float(prob[151:269].sum()), float(prob[281:286].sum())

    def animals(self, rgb, regions):
        out = []
        for r in regions or ():
            if r["label"] == "person":
                continue
            dog, cat = self.pet_scores(rgb, r)
            best = max(dog, cat)
            if best >= 0.55 and best >= 3 * min(dog, cat):
                # 약한 후보는 두 번째 모델이 강하게 지지할 때만 복원한다.
                if r["conf"] >= ANIMAL_CONF or best >= 0.85:
                    out.append(dict(r, label="dog" if dog > cat else "cat",
                                    conf=(r["conf"] + best) / 2))
            elif r["conf"] >= ANIMAL_CONF:
                out.append(r)
        return out

    def classify_faces(self, rgb, candidates, regions, animals):
        faces = []
        for f in candidates:
            dog, cat = self.pet_scores(rgb, f, pad=0.25)
            if is_human_face(f, regions, dog + cat):
                faces.append(f)
            elif max(dog, cat) >= 0.55:
                # 전신 검출이 놓친 반려동물은 얼굴 주변까지 같은 종으로 판정될 때만 추가한다.
                label = "dog" if dog > cat else "cat"
                if any(a["label"] == label for a in animals):
                    continue
                wide = self.pet_scores(rgb, f, pad=1.0)
                score = wide[0 if dog > cat else 1]
                if score >= 0.65:
                    animals.append(dict(label=label, conf=min(score, max(dog, cat)),
                                        **{k: f[k] for k in ("x", "y", "w", "h")}))
        return faces

    def detect_regions(self, rgb: np.ndarray):
        h0, w0 = rgb.shape[:2]
        ratio = min(ANIM_SIZE / h0, ANIM_SIZE / w0)
        nw, nh = int(w0 * ratio), int(h0 * ratio)
        canvas = np.full((ANIM_SIZE, ANIM_SIZE, 3), 114, dtype=np.float32)
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR).astype(np.float32)
        canvas[:nh, :nw] = resized
        blob = np.transpose(canvas, (2, 0, 1))[np.newaxis, ...]
        try:
            self.net.setInput(blob)
            outs = self.net.forward(self._out_names)
            dets = np.array(outs[0], dtype=np.float32).reshape(-1, 85)
        except Exception:
            return None
        dets[:, :2] = (dets[:, :2] + self.grids[0]) * self.strides[0]
        dets[:, 2:4] = np.exp(dets[:, 2:4]) * self.strides[0]
        obj = dets[:, 4:5]
        cls_scores = dets[:, 5:] * obj
        cls_ids = np.argmax(cls_scores, axis=1)
        scores = cls_scores[np.arange(len(dets)), cls_ids]
        keep_mask = np.isin(cls_ids, [0, *ANIMAL_CLASSES]) & (scores >= CONTEXT_CONF)
        if not keep_mask.any():
            return []
        boxes = dets[keep_mask, :4].copy()
        boxes[:, 0] -= boxes[:, 2] / 2
        boxes[:, 1] -= boxes[:, 3] / 2
        boxes /= ratio
        scores = scores[keep_mask]
        cls_ids = cls_ids[keep_mask]
        # 클래스별 NMS
        out = []
        for cid in np.unique(cls_ids):
            idx = np.where(cls_ids == cid)[0]
            b = boxes[idx]
            s = scores[idx]
            order = s.argsort()[::-1]
            while len(order):
                i = order[0]
                x1, y1, bw, bh = b[i]
                out.append({"label": "person" if cid == 0 else COCO_NAMES[int(cid)], "conf": float(s[i]),
                            "x": float(x1 / w0), "y": float(y1 / h0),
                            "w": float(bw / w0), "h": float(bh / h0)})
                if len(order) == 1:
                    break
                rest = order[1:]
                xx1 = np.maximum(x1, b[rest, 0])
                yy1 = np.maximum(y1, b[rest, 1])
                xx2 = np.minimum(x1 + bw, b[rest, 0] + b[rest, 2])
                yy2 = np.minimum(y1 + bh, b[rest, 1] + b[rest, 3])
                inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
                union = bw * bh + b[rest, 2] * b[rest, 3] - inter + 1e-9
                iou = inter / union
                order = rest[iou < 0.5]
        return out


# ------------------------------------------------------------------ 백그라운드 분석 워커
class AIWorker(QThread):
    progress = Signal(int, int, str)   # done, total, current
    batch_changed = Signal()
    status = Signal(str)
    finished_ai = Signal(dict)
    failed = Signal(str)

    def __init__(self, reanalyze: bool = False, parent=None):
        super().__init__(parent)
        self.reanalyze = reanalyze
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        if cv2 is None:
            self.failed.emit("opencv-python-headless 가 설치되어 있지 않습니다.")
            return
        if not models_present():
            self.status.emit("AI 모델을 내려받는 중...")
            if not download_models(self.status.emit):
                self.failed.emit("AI 모델 파일을 준비하지 못했습니다. models/ 폴더를 확인하세요.")
                return
        try:
            face_engine = FaceEngine()
            animal_engine = AnimalEngine()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"AI 모델 로드 실패: {e}")
            return

        conn = db.connect()
        if self.reanalyze:
            db.reset_ai(conn)
        todo = conn.execute(
            "SELECT p.id, p.path FROM photos p WHERE p.missing=0 "
            "AND p.id NOT IN (SELECT photo_id FROM ai_done) ORDER BY p.taken_at DESC"
        ).fetchall()
        total = len(todo)
        if total == 0:
            self.finished_ai.emit({"processed": 0, "faces": 0, "animals": 0, "photos_with_faces": 0})
            return

        # 기존 인물 centroid 로드
        # 숨긴 그룹과 일치하는 얼굴도 같은 그룹에 묶어 새 카드로 되살아나지 않게 한다.
        people = conn.execute("SELECT id, centroid, count FROM people WHERE centroid IS NOT NULL ORDER BY id").fetchall()
        p_ids = [r["id"] for r in people]
        p_counts = [max(1, r["count"] or 1) for r in people]
        if people:
            C = np.stack([np.frombuffer(r["centroid"], dtype=np.float32) for r in people]).astype(np.float32)
            norms = np.linalg.norm(C, axis=1, keepdims=True)
            C = C / np.maximum(norms, 1e-6)
        else:
            C = np.zeros((0, 128), dtype=np.float32)

        faces_dir = db.DATA_DIR / "faces"
        faces_dir.mkdir(parents=True, exist_ok=True)
        processed = face_total = animal_total = with_faces = 0
        errors = 0
        t0 = time.time()

        def flush_people():
            for i, pid in enumerate(p_ids):
                conn.execute("UPDATE people SET centroid=?, count=? WHERE id=?",
                             (C[i].astype(np.float32).tobytes(), p_counts[i], pid))

        for n, row in enumerate(todo, 1):
            if self._stop:
                break
            pid, path = row["id"], row["path"]
            rgb = load_rgb(path, 1600)
            if rgb is None:
                conn.execute("INSERT OR REPLACE INTO ai_done(photo_id, done_at, face_count, has_animal) VALUES(?,?,0,0)",
                             (pid, int(time.time())))
                errors += 1
                continue
            # ---- 동물
            try:
                regions = animal_engine.detect_regions(rgb)
                animals = animal_engine.animals(rgb, regions)
                faces = animal_engine.classify_faces(rgb, face_engine.detect(rgb), regions, animals)
            except Exception as exc:
                conn.rollback()
                conn.close()
                self.failed.emit(f"사진 분석 오류: {exc}")
                return
            if animals:
                conn.executemany(
                    "INSERT INTO animals(photo_id, label, conf, x, y, w, h) VALUES(?,?,?,?,?,?,?)",
                    [(pid, a["label"], a["conf"], a["x"], a["y"], a["w"], a["h"]) for a in animals])
                animal_total += len(animals)
            # ---- 얼굴
            if faces:
                with_faces += 1
            for f in faces:
                vec = f["vec"]
                person_id = None
                if len(C) > 0:
                    sims = C @ vec
                    best = int(np.argmax(sims))
                    if float(sims[best]) >= FACE_SIM_THRESHOLD:
                        person_id = p_ids[best]
                        k = p_counts[best]
                        mean = C[best] * k + vec
                        C[best] = mean / max(float(np.linalg.norm(mean)), 1e-6)
                        p_counts[best] = k + 1
                cur = conn.execute(
                    "INSERT INTO faces(photo_id, x, y, w, h, score, vec, person_id, crop) VALUES(?,?,?,?,?,?,?,?,NULL)",
                    (pid, f["x"], f["y"], f["w"], f["h"], f["score"], vec.astype(np.float32).tobytes(), person_id))
                face_id = cur.lastrowid
                if person_id is None:
                    cur2 = conn.execute(
                        "INSERT INTO people(name, centroid, count, cover_face_id, created_at) VALUES(NULL, ?, 1, ?, ?)",
                        (vec.astype(np.float32).tobytes(), face_id, int(time.time())))
                    person_id = cur2.lastrowid
                    p_ids.append(person_id)
                    p_counts.append(1)
                    if C.shape[0] == 0:
                        C = vec.reshape(1, 128).astype(np.float32)
                    else:
                        C = np.vstack([C, vec.reshape(1, 128).astype(np.float32)])
                conn.execute("UPDATE faces SET person_id=?, crop=? WHERE id=?", (person_id, f"{face_id}.jpg", face_id))
                if f["crop"]:
                    try:
                        (faces_dir / f"{face_id}.jpg").write_bytes(f["crop"])
                    except Exception:
                        pass
                face_total += 1
            conn.execute("INSERT OR REPLACE INTO ai_done(photo_id, done_at, face_count, has_animal) VALUES(?,?,?,?)",
                         (pid, int(time.time()), len(faces), 1 if animals else 0))
            processed += 1
            if n % 8 == 0:
                flush_people()
                conn.commit()
                self.batch_changed.emit()
            if n % 3 == 0 or n == total:
                self.progress.emit(n, total, Path(path).name)

        flush_people()
        conn.commit()
        self.finished_ai.emit({"processed": processed, "faces": face_total, "animals": animal_total,
                               "photos_with_faces": with_faces, "errors": errors,
                               "seconds": round(time.time() - t0, 1), "stopped": self._stop})
