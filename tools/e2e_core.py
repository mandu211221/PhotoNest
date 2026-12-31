"""핵심 파이프라인 E2E 테스트: 스캔 → 중복 → AI(얼굴·동물) → 카탈로그/원본 백업·복구"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import db  # noqa: E402
import media  # noqa: E402

if "--keep" not in sys.argv:
    shutil.rmtree(db.DATA_DIR, ignore_errors=True)

import backup  # noqa: E402
import duplicates  # noqa: E402
from ai import AIWorker  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer  # noqa: E402
from scanner import Scanner  # noqa: E402

app = QCoreApplication(sys.argv)
conn = db.init_db()

photos_root = ROOT / "test_lib" / "photos"
if not db.list_roots(conn):
    db.add_root(conn, str(photos_root))

# ------------------------------------------------------------------ 1) 스캔
loop = QEventLoop()
res = {}
sc = Scanner(None)
sc.progress.connect(lambda d, t, nm: None)
sc.finished_scan.connect(lambda s: (res.update(s), loop.quit()))
sc.failed.connect(lambda m: (res.update({"error": m}), loop.quit()))
QTimer.singleShot(120000, loop.quit)
sc.start()
loop.exec()
print("[scan]", res)
assert not res.get("error")

# ------------------------------------------------------------------ 2) 결과 점검
rows = conn.execute("SELECT * FROM photos WHERE missing=0").fetchall()
print(f"[photos] {len(rows)}장")
by_ext = {}
for r in rows:
    by_ext[r["ext"]] = by_ext.get(r["ext"], 0) + 1
print("[ext]", by_ext)
gps = sum(1 for r in rows if r["lat"] is not None)
print(f"[gps] {gps}장")
live = [(r["name"], r["live_kind"], r["live_path"], r["live_len"]) for r in rows if r["live_kind"]]
print("[live]", live)
print("[날짜없음]", [r["name"] for r in rows if not r["taken_at"]])
for r in rows:
    if r["name"] in ("IMG_0001.jpg", "format_test.heic", "IMG_0100.jpg", "IMG_1000.jpg"):
        print("   ", r["name"], r["taken_at"], r["camera"], r["lat"], r["lon"], r["width"], r["height"], r["qhash"][:10] if r["qhash"] else None)
assert any(r["live_kind"] == "paired" for r in rows), "라이브 페어 감지 실패"
assert any(r["live_kind"] and r["live_kind"] != "paired" for r in rows), "모션 포토 감지 실패"
assert not any(r["name"].startswith("._") or r["name"] == "SYNO_THUMB.jpg" for r in rows), "숨김/시놀로지 폴더 무시 실패"

# ------------------------------------------------------------------ 3) 중복
t0 = time.time()
groups = duplicates.find_duplicate_groups(conn, 6, lambda s: None)
print(f"[dup] {len(groups)}그룹 ({time.time()-t0:.2f}s)")
for g in groups:
    print("   ", g["kind"], [f"{i['name']}({i['width']}x{i['height']})" for i in g["items"]], "best=", g["best"], "savings=", g["savings"])
kinds = {g["kind"] for g in groups}
assert "exact" in kinds and "similar" in kinds, "완전/유사 중복 모두 감지되어야 함"

# ------------------------------------------------------------------ 4) AI
loop2 = QEventLoop()
ai_res = {}
w = AIWorker(False)
w.progress.connect(lambda d, t, nm: None)
w.finished_ai.connect(lambda s: (ai_res.update(s), loop2.quit()))
w.failed.connect(lambda m: (ai_res.update({"error": m}), loop2.quit()))
QTimer.singleShot(300000, loop2.quit)
w.start()
loop2.exec()
print("[ai]", ai_res)
assert not ai_res.get("error"), ai_res
st = db.ai_stats(conn)
print("[ai stats]", st)
people = db.people_list(conn)
print("[people]", [(p["id"], p["name"], p["cnt"], p["cover_face_id"]) for p in people])
animals = db.animals_list(conn)
print("[animals]", animals)
for r in rows:
    info = db.photo_ai_info(conn, r["id"])
    if info["people"] or info["animals"]:
        print("   ", r["name"], info)

# ------------------------------------------------------------------ 5) 태그/즐겨찾기 샘플
pid0 = rows[0]["id"]
db.add_tag(conn, [pid0], "가족여행")
db.add_tag(conn, [pid0], "제주도")
db.set_favorite(conn, [pid0], True)
if people:
    db.rename_person(conn, people[0]["id"], "엄마")

# ------------------------------------------------------------------ 6) 카탈로그 백업/검증/복구
bres = backup.backup_catalog(conn, db.BACKUP_DIR)
print("[catalog backup]", bres["path"], bres["size"], bres["manifest"])
man = backup.validate_catalog_zip(bres["path"])
print("[catalog validate]", man)
# 복구 시뮬레이션: 태그 지운 뒤 복구
db.delete_tag(conn, "가족여행")
db.remove_tag(conn, pid0, "제주도")
conn.commit()
backup.restore_catalog(conn, bres["path"])
print("[after restore] tags=", db.all_tags(conn), "people=", [(p["name"], p["cnt"]) for p in db.people_list(conn)],
      "photos=", db.photo_count(conn), "fav=", conn.execute("SELECT favorite FROM photos WHERE id=?", (pid0,)).fetchone()["favorite"])
assert ("가족여행", 1) in db.all_tags(conn), "카탈로그 복구 후 태그가 되살아나지 않음"

# ------------------------------------------------------------------ 7) 원본 백업 → 복구
bk_root = ROOT / "test_lib" / "nas_backup"
restore_root = ROOT / "test_lib" / "restored"
for d in (bk_root, restore_root, ROOT / "test_lib" / "test_backups"):
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)

def run_worker(mode: str, target=None):
    lp = QEventLoop()
    out = {}
    ww = backup.OriginalsWorker(mode, str(bk_root), str(target) if target else None)
    ww.progress.connect(lambda d, t, nm: None)
    ww.finished_job.connect(lambda s: (out.update(s), lp.quit()))
    ww.failed.connect(lambda m: (out.update({"error": m}), lp.quit()))
    QTimer.singleShot(120000, lp.quit)
    ww.start()
    lp.exec()
    # finished_job emit 직후에는 native 스레드가 아직 종료 중일 수 있다.
    # 이 상태에서 ww 참조가 사라지면 GC가 C++ 객체를 파괴해 Qt가 abort()로 죽이므로 대기로 방지.
    ww.wait()
    return out

r1 = run_worker("backup")
print("[orig backup]", r1)
r2 = run_worker("backup")
print("[orig backup 2회차(증분)]", r2)
assert r2["copied"] == 0 and r2["skipped"] == r1["total"]
r3 = run_worker("restore", restore_root)
print("[orig restore]", r3)
assert r3["copied"] == r1["copied"], "복구 장수가 백업 장수와 다름"
cnt_files = sum(1 for _ in restore_root.rglob("*") if _.is_file())
print("[restored files]", cnt_files)
r4 = run_worker("restore", restore_root)
print("[orig restore 2회차(건너뜀)]", r4)
assert r4["copied"] == 0

print("E2E-CORE OK")
