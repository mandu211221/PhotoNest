"""PhotoNest - 미디어 처리: 다양한 포맷, EXIF/GPS, 해시, 썸네일, 라이브 포토"""
from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from PIL import Image, ImageOps

# ---------------------------------------------------------------- 포맷 등록
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except Exception:
    pass
try:
    import pillow_jxl
    if hasattr(pillow_jxl, "register"):
        pillow_jxl.register()
except Exception:
    pass

RAW_EXTS = {".cr2", ".cr3", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng",
            ".orf", ".rw2", ".raf", ".pef", ".srw", ".3fr", ".erf", ".mrw", ".x3f"}
STD_EXTS = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".bmp", ".tif", ".tiff",
            ".gif", ".heic", ".heif", ".avif", ".jxl", ".hdr", ".tga", ".ppm", ".pgm",
            ".pbm", ".pcx", ".ico", ".dds"}
IMAGE_EXTS = STD_EXTS | RAW_EXTS
VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".3gp"}       # 라이브 포토 페어링용
LIVE_VIDEO_EXTS = {".mov", ".mp4", ".m4v"}
ANIMATED_EXTS = {".gif", ".webp", ".png", ".avif", ".jxl"}

MAX_THUMB = 384
PREVIEW_MAX = 1800

try:
    import rawpy
    HAS_RAWPY = True
except Exception:
    rawpy = None
    HAS_RAWPY = False


def ext_of(path: str | Path) -> str:
    return Path(path).suffix.lower()


def is_image(name: str) -> bool:
    return ext_of(name) in IMAGE_EXTS


def is_raw(ext: str) -> bool:
    return ext in RAW_EXTS


# ---------------------------------------------------------------- 해시
def quick_hash(path: str, size: int) -> str:
    h = hashlib.sha256()
    h.update(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(65536))
        if size > 131072:
            f.seek(-65536, 2)
            h.update(f.read(65536))
    return h.hexdigest()[:32]


def full_sha256(path: str, buf: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def dhash_file(path: str) -> int | None:
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            return dhash_image(im)
    except Exception:
        return None


def dhash_image(im: Image.Image) -> int:
    g = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(g.getdata())
    bits = 0
    for row in range(8):
        base = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


# ---------------------------------------------------------------- EXIF
def _to_float(v) -> float | None:
    try:
        return float(v)
    except Exception:
        try:
            return v.numerator / v.denominator
        except Exception:
            return None


def _dms_to_deg(dms) -> float | None:
    try:
        if isinstance(dms, (tuple, list)) and len(dms) >= 3:
            vals = [_to_float(x) or 0.0 for x in dms[:3]]
            return vals[0] + vals[1] / 60.0 + vals[2] / 3600.0
        return _to_float(dms)
    except Exception:
        return None


def _clean_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bytes):
        try:
            v = v.decode("utf-8", "ignore")
        except Exception:
            return ""
    return str(v).strip("\x00 ").strip()


def _parse_exif_time(v) -> int | None:
    s = _clean_str(v)
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return int(time.mktime(time.strptime(s[:19], fmt)))
        except Exception:
            continue
    return None


def _fmt_exposure(v) -> str:
    x = _to_float(v)
    if not x or x <= 0:
        return ""
    if x < 1:
        return f"1/{round(1 / x)}s"
    return f"{x:.1f}s"


def read_exif(im: Image.Image) -> dict:
    out = {"camera": "", "lens": "", "iso": "", "fnum": "", "exposure": "", "focal": "",
           "taken_at": None, "lat": None, "lon": None}
    try:
        exif = im.getexif()
    except Exception:
        return out
    if not exif:
        return out
    try:
        make = _clean_str(exif.get(0x010F))
        model = _clean_str(exif.get(0x0110))
        cam = model if (make and model.lower().startswith(make.lower())) else f"{make} {model}".strip()
        out["camera"] = cam
        sub = exif.get_ifd(0x8769) or {}
        dto = sub.get(0x9003) or sub.get(0x9004) or exif.get(0x0132)
        out["taken_at"] = _parse_exif_time(dto)
        out["lens"] = _clean_str(sub.get(0xA434))[:80]
        iso = sub.get(0x8827)
        if iso:
            out["iso"] = f"ISO {int(_to_float(iso) or 0)}"
        fn = _to_float(sub.get(0x829D))
        if fn:
            out["fnum"] = f"f/{fn:.1f}".replace(".0", "") if fn >= 10 else f"f/{fn:.1f}"
        out["exposure"] = _fmt_exposure(sub.get(0x829A))
        fl = _to_float(sub.get(0x920A))
        if fl:
            out["focal"] = f"{fl:.0f}mm"
        gps = exif.get_ifd(0x8825) or {}
        if gps:
            lat = _dms_to_deg(gps.get(2))
            lon = _dms_to_deg(gps.get(4))
            if lat is not None and lon is not None and (abs(lat) > 0.0001 or abs(lon) > 0.0001):
                if _clean_str(gps.get(1)).upper().startswith("S"):
                    lat = -lat
                if _clean_str(gps.get(3)).upper().startswith("W"):
                    lon = -lon
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    out["lat"], out["lon"] = lat, lon
    except Exception:
        pass
    return out


# ---------------------------------------------------------------- 라이브 포토
_MOTION_XMP_HINTS = (b"MotionPhoto", b"MicroVideo", b"Container:Directory", b"video/mp4")


def detect_motion_photo(path: str, size: int) -> int | None:
    """JPEG/HEIC 등 모션 포토(구글/삼성)면 파일 끝에서부터 동영상 바이트 길이를 반환."""
    ext = ext_of(path)
    if ext not in (".jpg", ".jpeg", ".jpe", ".jfif", ".heic", ".heif"):
        return None
    try:
        with open(path, "rb") as f:
            head = f.read(512 * 1024)
            if not any(h in head for h in _MOTION_XMP_HINTS):
                return None
            length = None
            m = re.search(rb"MicroVideoOffset(?:=\"|>)(\d+)", head)
            if m:
                length = int(m.group(1))
            else:
                idx = head.find(b"video/mp4")
                if idx >= 0:
                    seg = head[max(0, idx - 800): idx + 800]
                    m = re.search(rb"Item:Length(?:=\"|>)(\d+)", seg)
                    if m:
                        length = int(m.group(1))
            if not length or length <= 0 or length >= size:
                return None
            f.seek(size - length)
            head2 = f.read(16)
            if len(head2) >= 8 and head2[4:8] in (b"ftyp", b"moov", b"mdat", b"wide"):
                return length
    except Exception:
        return None
    return None


def find_live_pair(path: str, sibling_files: list[str] | None = None) -> str | None:
    """같은 폴더·같은 파일명의 동영상(.mov/.mp4)을 찾는다. sibling_files 가 있으면 그것 사용."""
    p = Path(path)
    if p.suffix.lower() in VIDEO_EXTS:
        return None
    if sibling_files is not None:
        names = {n.lower(): n for n in sibling_files}
        for ve in (".mov", ".mp4", ".m4v"):
            hit = names.get((p.stem + ve).lower())
            if hit:
                return str(p.with_name(hit))
        return None
    for ve in (".mov", ".mp4", ".m4v", ".MOV", ".MP4", ".M4V"):
        c = p.with_suffix(ve)
        try:
            if c.exists():
                return str(c)
        except OSError:
            pass
    return None


def extract_motion_video(path: str, length: int, out_path: str) -> str:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    size = Path(path).stat().st_size
    start = max(0, size - length)
    with open(path, "rb") as src, open(out, "wb") as dst:
        src.seek(start)
        while True:
            b = src.read(1024 * 1024)
            if not b:
                break
            dst.write(b)
    return str(out)


# ---------------------------------------------------------------- 메타데이터 읽기
def read_metadata(path: str, st) -> dict:
    """스캔용: 해상도·EXIF·GPS·해시·라이브 정보."""
    ext = ext_of(path)
    size = st.st_size
    meta = {
        "width": None, "height": None, "taken_at": int(st.st_mtime), "taken_src": "mtime",
        "camera": "", "lens": "", "iso": "", "fnum": "", "exposure": "", "focal": "",
        "lat": None, "lon": None, "qhash": quick_hash(path, size), "dhash": None,
        "live_path": None, "live_kind": None, "live_len": None,
    }

    # 라이브 포토 페어(.mov/.mp4)
    pair = find_live_pair(path)
    if pair:
        meta["live_path"] = pair
        meta["live_kind"] = "paired"
    else:
        ml = detect_motion_photo(path, size)
        if ml:
            meta["live_kind"] = "motion"
            meta["live_len"] = ml

    if is_raw(ext) and HAS_RAWPY:
        try:
            with rawpy.imread(path) as raw:
                meta["width"] = raw.sizes.width
                meta["height"] = raw.sizes.height
                try:
                    cam = raw.camera_manufacturer + " " + raw.camera_model
                    meta["camera"] = cam.strip()
                except Exception:
                    pass
                try:
                    th = raw.extract_thumb()
                    if th.format == rawpy.ThumbFormat.JPEG:
                        import io
                        with Image.open(io.BytesIO(th.data)) as im:
                            meta["dhash"] = dhash_image(ImageOps.exif_transpose(im))
                            ex = read_exif(im)
                            if ex["taken_at"]:
                                meta["taken_at"] = ex["taken_at"]
                                meta["taken_src"] = "exif"
                except Exception:
                    pass
            return meta
        except Exception:
            pass

    try:
        with Image.open(path) as im:
            ex = read_exif(im)
            meta["width"], meta["height"] = im.size
            for k in ("camera", "lens", "iso", "fnum", "exposure", "focal", "lat", "lon"):
                meta[k] = ex[k]
            if ex["taken_at"]:
                meta["taken_at"] = ex["taken_at"]
                meta["taken_src"] = "exif"
            try:
                meta["dhash"] = dhash_image(ImageOps.exif_transpose(im))
            except Exception:
                pass
    except Exception:
        pass
    return meta


# ---------------------------------------------------------------- 썸네일 / 미리보기
def _open_rgb(path: str) -> Image.Image:
    ext = ext_of(path)
    if is_raw(ext) and HAS_RAWPY:
        with rawpy.imread(path) as raw:
            try:
                th = raw.extract_thumb()
                if th.format == rawpy.ThumbFormat.JPEG:
                    import io
                    im = Image.open(io.BytesIO(th.data)).convert("RGB")
                    return ImageOps.exif_transpose(im)
            except Exception:
                pass
            arr = raw.postprocess(half_size=True, use_camera_wb=True)
        return Image.fromarray(arr)
    im = Image.open(path)
    im.load()
    return im


def _normalize(im: Image.Image) -> Image.Image:
    """EXIF 회전 적용 + RGB 변환 (투명 PNG는 어두운 배경 합성)."""
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    if im.mode in ("RGBA", "LA", "PA"):
        bg = Image.new("RGB", im.size, (18, 21, 32))
        alpha = im.convert("RGBA")
        bg.paste(alpha, mask=alpha.split()[-1])
        return bg
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def make_thumb(path: str, out_path: str, max_side: int = MAX_THUMB) -> bool:
    """썸네일 캐시 파일 생성 (JPEG). 성공 여부 반환."""
    try:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        im = _open_rgb(path)
        if not is_raw(ext_of(path)):
            im = _normalize(im)
        elif im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        tmp = out.with_suffix(".tmp")
        im.save(tmp, "JPEG", quality=82)
        tmp.replace(out)
        return True
    except Exception:
        return False


def load_preview_jpeg(path: str, max_side: int = PREVIEW_MAX) -> bytes | None:
    """뷰어용 큰 미리보기 (JPEG 바이트). RAW/HEIC/AVIF/JXL 모두 처리."""
    ext = ext_of(path)
    try:
        if is_raw(ext) and HAS_RAWPY:
            try:
                with rawpy.imread(path) as raw:
                    th = raw.extract_thumb()
                    if th.format == rawpy.ThumbFormat.JPEG and len(th.data) < 4_000_000:
                        return th.data
                    arr = raw.postprocess(half_size=True, use_camera_wb=True)
                im = Image.fromarray(arr)
            except Exception:
                return None
        else:
            im = _open_rgb(path)
            im = _normalize(im)
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        import io
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception:
        return None
