"""테스트용 샘플 사진 생성 (EXIF/GPS/중복/유사/Live Photo/모션 포토)"""
from __future__ import annotations

import io
import os
import random
import shutil
import struct
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent / "test_lib"
OUT = ROOT / "photos"
TMP = Path(os.environ.get("TEMP", "."))


def make_exif(dt: str | None = None, gps: tuple[float, float] | None = None, camera: str = "PhotoNest Cam"):
    exif = Image.Exif()
    exif[0x010F] = camera.split()[0]
    exif[0x0110] = camera
    if dt:
        sub = exif.get_ifd(0x8769)
        sub[0x9003] = dt
        sub[0x9004] = dt
        sub[0x8827] = 200
        from PIL.TiffImagePlugin import IFDRational
        sub[0x829D] = IFDRational(28, 10)
        sub[0x829A] = IFDRational(4, 1000)
        sub[0x920A] = IFDRational(35, 1)
        sub[0xA434] = "Test 35mm f/2.8"
    if gps:
        lat, lon = gps
        g = exif.get_ifd(0x8825)

        from PIL.TiffImagePlugin import IFDRational

        def dms(v):
            v = abs(v)
            d = int(v)
            m = int((v - d) * 60)
            s = round(((v - d) * 60 - m) * 60, 2)
            return (IFDRational(d, 1), IFDRational(m, 1), IFDRational(int(s * 100), 100))

        g[1] = "N" if lat >= 0 else "S"
        g[2] = dms(lat)
        g[3] = "E" if lon >= 0 else "W"
        g[4] = dms(lon)
        g[5] = IFDRational(0, 1)
        g[6] = IFDRational(0, 1)
    return exif


def gradient(w: int, h: int, c1, c2, seed: int = 0, shapes: bool = True) -> Image.Image:
    rnd = random.Random(seed)
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(0, w, 2):
            t = (x / w + y / h) / 2
            col = (int(c1[0] + (c2[0] - c1[0]) * t), int(c1[1] + (c2[1] - c1[1]) * t), int(c1[2] + (c2[2] - c1[2]) * t))
            px[x, y] = col
            if x + 1 < w:
                px[x + 1, y] = col
    if shapes:
        d = ImageDraw.Draw(im)
        for _ in range(14):
            x0, y0 = rnd.randint(0, w - 60), rnd.randint(0, h - 60)
            x1, y1 = x0 + rnd.randint(20, w // 3), y0 + rnd.randint(20, h // 3)
            col = (rnd.randint(30, 255), rnd.randint(30, 255), rnd.randint(30, 255))
            if rnd.random() < 0.5:
                d.ellipse([x0, y0, x1, y1], fill=col)
            else:
                d.rounded_rectangle([x0, y0, x1, y1], radius=18, fill=col)
    return im


def build_motion_photo(jpg_bytes: bytes, out: Path):
    """JPEG 앞부분에 XMP(모션 포토) 를 끼워 넣고 끝에 가짜 mp4(ftyp) 를 붙인다."""
    xmp = (b'http://ns.adobe.com/xap/1.0/\x00<?xpacket begin=""?>'
           b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" GCamera:MotionPhoto="1" '
           b'GCamera:MicroVideoOffset="2048"/></rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
    app1 = b"\xff\xe1" + struct.pack(">H", len(xmp) + 2) + xmp
    # SOI(2) + APP0(가변) 뒤가 아니라 SOI 바로 뒤에 APP1 삽입 (JFIF는 APP0 우선이지만 디코더는 허용)
    data = jpg_bytes[:2] + app1 + jpg_bytes[2:]
    video = struct.pack(">I", 16) + b"ftypmp42" + b"\x00" * (2048 - 12)
    out.write_bytes(data + video)


def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    # 1) 얼굴 사진 (lena) - 실제 사람 얼굴 1개
    lena = TMP / "lena.jpg"
    if not lena.exists():
        import urllib.request
        urllib.request.urlretrieve("https://raw.githubusercontent.com/opencv/opencv/master/samples/data/lena.jpg", lena)
    Image.open(lena).convert("RGB").save(OUT / "IMG_0001.jpg", quality=92, exif=make_exif("2026:12:30 14:22:10", (37.5665, 126.9780), "Apple iPhone 15"))
    # 같은 얼굴이 여러 사진에 (약간 변형)
    lim = Image.open(lena).convert("RGB")
    ImageEnhance.Brightness(lim).enhance(1.12).save(OUT / "IMG_0002.jpg", quality=88, exif=make_exif("2026:12:29 09:10:00", (37.5665, 126.9780), "Apple iPhone 15"))
    lim.rotate(4, expand=True, fillcolor=(20, 20, 20)).save(OUT / "IMG_0003.jpg", quality=88, exif=make_exif("2026:11:15 18:40:00", None, "Apple iPhone 15"))
    # 2) 실제 동물 사진 (COCO val2017: 고양이 2마리 / 개) — 내려받아 둔다
    def fetch(name: str, url: str) -> Path:
        p = ROOT / name
        if not p.exists():
            import urllib.request
            urllib.request.urlretrieve(url, p)
        return p

    try:
        cats = fetch("animals_cats.jpg", "http://images.cocodataset.org/val2017/000000039769.jpg")
        Image.open(cats).convert("RGB").save(OUT / "IMG_0100.jpg", quality=90, exif=make_exif("2026:12:28 11:05:00", (37.4563, 126.7052), "Samsung Galaxy S25"))
        dogs = fetch("animals_dogs.jpg", "http://images.cocodataset.org/val2017/000000000139.jpg")
        Image.open(dogs).convert("RGB").save(OUT / "IMG_0101.jpg", quality=90, exif=make_exif("2026:12:27 15:20:00", None, "Samsung Galaxy S25"))
    except Exception as e:
        print("animal fetch skip:", e)
    dog = Path(r"C:\Users\zerow\.cache\opencode-chat-bridge\sessions\telegram\1795210548\mandu_dog_source.jpg")
    if dog.exists():
        Image.open(dog).convert("RGB").save(OUT / "IMG_0102.jpg", quality=90, exif=make_exif("2026:12:28 11:05:00", (37.4563, 126.7052), "Samsung Galaxy S25"))
    # 3) 완전 중복 (같은 바이트)
    base = gradient(900, 700, (40, 90, 220), (240, 120, 60), seed=3)
    base.save(OUT / "DUP_A.jpg", quality=90, exif=make_exif("2026:10:05 12:00:00", None, "Sony A7C"))
    shutil.copy2(OUT / "DUP_A.jpg", OUT / "DUP_A_copy.jpg")
    shutil.copy2(OUT / "DUP_A.jpg", ROOT / "DUP_A_backup.jpg")
    # 4) 유사 중복 (리사이즈 + 재압축 + 약간 밝게)
    sim = gradient(1000, 750, (30, 160, 120), (250, 220, 80), seed=7)
    sim.save(OUT / "SIM_1.jpg", quality=92, exif=make_exif("2026:09:20 15:30:00"))
    sim2 = ImageEnhance.Brightness(sim.resize((800, 600))).enhance(1.06).filter(ImageFilter.GaussianBlur(0.6))
    sim2.save(OUT / "SIM_2.jpg", quality=72)
    # 5) 날짜 다양화용 사진들
    dates = ["2026:12:30 08:00:00", "2026:12:30 08:05:00", "2026:12:25 19:00:00", "2026:12:24 21:30:00",
             "2026:08:14 10:10:00", "2026:08:14 10:11:00", "2026:05:01 07:45:00", "2025:12:31 23:59:00"]
    for i, dt in enumerate(dates):
        im = gradient(1200, 800, (random.randint(20, 200), random.randint(20, 120), random.randint(60, 255)),
                      (random.randint(60, 255), random.randint(100, 255), random.randint(20, 200)), seed=20 + i)
        ex = make_exif(dt, (37.5665 + i * 0.03, 126.978 + i * 0.05) if i % 2 == 0 else None)
        im.save(OUT / f"IMG_1{i:03d}.jpg", quality=86, exif=ex)
    # 6) Live Photo 페어 (JPG + MOV) — MOV 는 테스트용 더미
    gradient(1400, 1050, (20, 40, 90), (230, 80, 140), seed=41).save(OUT / "IMG_LIVE_01.jpg", quality=90, exif=make_exif("2026:12:30 16:00:00", (37.5111, 127.0590), "Apple iPhone 15"))
    (OUT / "IMG_LIVE_01.mov").write_bytes(b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 64)
    # 7) 모션 포토 (XMP + mp4 꼬리)
    buf = io.BytesIO()
    gradient(1000, 750, (60, 20, 90), (30, 200, 200), seed=55).save(buf, "JPEG", quality=88, exif=make_exif("2026:12:29 20:00:00", (37.3947, 126.9568), "Google Pixel 9"))
    build_motion_photo(buf.getvalue(), OUT / "MOTION_0001.jpg")
    # 8) 다양한 포맷: PNG(투명), WEBP, BMP, TIF, GIF, HEIC(가능하면), AVIF
    rgba = Image.new("RGBA", (640, 480), (20, 30, 60, 0))
    d = ImageDraw.Draw(rgba)
    d.ellipse([60, 40, 580, 440], fill=(124, 108, 255, 255))
    d.rounded_rectangle([200, 160, 440, 320], radius=40, fill=(34, 211, 238, 255))
    rgba.save(OUT / "format_test.png")
    gradient(800, 600, (250, 180, 60), (230, 70, 120), seed=61).save(OUT / "format_test.webp", quality=85)
    gradient(640, 480, (90, 200, 120), (30, 60, 180), seed=62).save(OUT / "format_test.bmp")
    gradient(640, 480, (200, 120, 240), (60, 200, 230), seed=63).save(OUT / "format_test.tiff", compression="tiff_deflate")
    gradient(480, 360, (250, 250, 120), (60, 60, 220), seed=64).save(OUT / "format_test.gif")
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        gradient(1000, 750, (255, 150, 100), (80, 60, 200), seed=65).save(OUT / "format_test.heic", quality=80, exif=make_exif("2026:12:27 13:00:00", (35.1796, 129.0756), "Apple iPhone 15"))
    except Exception as e:
        print("HEIC skip:", e)
    try:
        gradient(900, 600, (100, 220, 255), (250, 80, 80), seed=66).save(OUT / "format_test.avif", quality=70)
    except Exception as e:
        print("AVIF skip:", e)
    try:
        import pillow_jxl  # noqa: F401
        gradient(800, 600, (220, 255, 100), (40, 90, 220), seed=67).save(OUT / "format_test.jxl", quality=80)
    except Exception as e:
        print("JXL skip:", e)
    # 9) 하위 폴더 + Synology 시스템 폴더(무시되어야 함) + 숨김 파일
    sub = OUT / "2026" / "제주도"
    sub.mkdir(parents=True, exist_ok=True)
    gradient(1200, 900, (10, 90, 160), (255, 190, 100), seed=71).save(sub / "JEJU_0001.jpg", quality=88, exif=make_exif("2026:07:20 17:20:00", (33.4996, 126.5312), "Sony A7C"))
    gradient(1200, 900, (240, 110, 90), (30, 30, 90), seed=72).save(sub / "JEJU_0002.jpg", quality=88, exif=make_exif("2026:07:20 17:22:00", (33.4996, 126.5312), "Sony A7C"))
    (OUT / "._IMG_0001.jpg").write_bytes(b"appledouble")   # 숨김 파일 → 무시
    ea = OUT / "@eaDir"
    ea.mkdir(exist_ok=True)
    gradient(300, 300, (0, 0, 0), (50, 50, 50), seed=99).save(ea / "SYNO_THUMB.jpg")
    print("fixtures ready:", OUT)


if __name__ == "__main__":
    main()
