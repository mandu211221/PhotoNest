# -*- coding: utf-8 -*-
"""v1.4.0 AI 모델 로드 문제 진단:
1) 소스 models/ vs dist/PhotoNest/_internal/models/ 해시 비교
2) dist zip 안의 모델 엔트리 추출 후 해시 비교
3) dist 모델로 cv2.FaceDetectorYN / FaceRecognizerSF / YOLOX 로드 시도
"""
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = [
    "face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx",
    "object_detection_yolox_2022nov.onnx",
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


ok = True

print("== 1) 소스 vs dist 해시 ==")
for n in NAMES:
    src = ROOT / "models" / n
    dst = ROOT / "dist" / "PhotoNest" / "_internal" / "models" / n
    hs, hd = sha(src), sha(dst)
    same = hs == hd
    ok = ok and same
    print(f"{n}: src={hs[:16]}... dist={hd[:16]}... {'OK' if same else 'MISMATCH'}")

print("\n== 2) zip 안 엔트리 ==")
zpath = ROOT / "dist" / "PhotoNest-Portable-1.4.0-win64.zip"
tmp = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    r"C:\Users\zerow\AppData\Local\Temp\opencode\pn_model_check")
tmp.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(zpath) as z:
    for n in NAMES:
        entry = "PhotoNest/_internal/models/" + n
        info = z.getinfo(entry)
        data = z.read(entry)
        zp = tmp / n
        zp.write_bytes(data)
        hz = hashlib.sha256(data).hexdigest().upper()
        hd = sha(ROOT / "dist" / "PhotoNest" / "_internal" / "models" / n)
        same = hz == hd
        ok = ok and same
        print(f"{n}: zip_size={info.file_size} zip_sha={hz[:16]}... "
              f"{'OK' if same else 'MISMATCH vs dist ' + hd[:16]}")

print("\n== 3) OpenCV 로드 테스트 (dist 모델) ==")
import cv2  # noqa: E402

print("opencv version:", cv2.__version__)
mdir = ROOT / "dist" / "PhotoNest" / "_internal" / "models"
try:
    det = cv2.FaceDetectorYN.create(str(mdir / NAMES[0]), "", (320, 320))
    print("yunet OK")
except Exception as e:
    ok = False
    print("yunet FAIL:", e)
try:
    rec = cv2.FaceRecognizerSF.create(str(mdir / NAMES[1]), "")
    print("sface OK")
except Exception as e:
    ok = False
    print("sface FAIL:", e)
try:
    yolox = cv2.dnn.readNet(str(mdir / NAMES[2]))
    print("yolox OK")
except Exception as e:
    ok = False
    print("yolox FAIL:", e)

print("\nMODEL_CHECK", "OK" if ok else "FAIL")