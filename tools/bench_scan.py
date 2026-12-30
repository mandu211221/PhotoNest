"""스캔 속도 벤치마크 — 병렬화 전후 비교용.

사용법 (프로젝트 폴더에서):
    .venv\\Scripts\\python.exe -u tools\\bench_scan.py [사진 장수] [파일 크기]

합성 사진(노이즈 JPEG)을 만든 뒤 Scanner.run() 을 직접 호출해 시간을 측정한다.
1차 실행 = 전체 스캔(메타데이터 읽기), 2차 실행 = 증분 재스캔(변경 없음).
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

DATA = ROOT / "test_lib" / "bench_data"
PHOTOS = ROOT / "test_lib" / "bench_photos"
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(PHOTOS, ignore_errors=True)
PHOTOS.mkdir(parents=True)
os.environ["PHOTONEST_DATA_DIR"] = str(DATA)

N = int(sys.argv[1]) if len(sys.argv) > 1 else 600
SIZE = int(sys.argv[2]) if len(sys.argv) > 2 else 800

from PIL import Image  # noqa: E402

t0 = time.time()
for i in range(N):
    sub = PHOTOS / f"d{i % 6}"
    sub.mkdir(exist_ok=True)
    w, h = 400 + (i % 5) * 100, 300 + (i % 7) * 80
    im = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
    im.save(sub / f"IMG_{i:05d}.jpg", quality=82)
print(f"픽스처 생성: {N}장 ({time.time() - t0:.1f}초)", flush=True)

from PySide6.QtCore import QCoreApplication  # noqa: E402

qapp = QCoreApplication(sys.argv)

import db  # noqa: E402
from scanner import Scanner  # noqa: E402

conn = db.init_db()
rid = db.add_root(conn, str(PHOTOS))
conn.commit()

results: list[dict] = []
scanner = Scanner([rid])
scanner.finished_scan.connect(results.append)

for run in (1, 2):
    t = time.time()
    scanner.run()
    dt = time.time() - t
    r = results[-1]
    tag = "전체 스캔" if run == 1 else "증분 재스캔"
    print(f"[{tag}] {dt:.2f}초  added={r['added']} updated={r['updated']} "
          f"unchanged={r['unchanged']} total={r['total']}  ({r['total'] / max(dt, 0.001):.0f}장/초)", flush=True)

db.conn_close = None
conn.close()
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(PHOTOS, ignore_errors=True)
print("BENCH OK", flush=True)
