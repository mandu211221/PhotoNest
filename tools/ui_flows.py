"""UI 기능 흐름 테스트: 검색/필터/즐겨찾기/태그/격리/백업/설정"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from PySide6.QtCore import QElapsedTimer, QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_mod  # noqa: E402
import backup  # noqa: E402
import db  # noqa: E402
import duplicates  # noqa: E402
import media  # noqa: E402
import theme  # noqa: E402
from timeline import P_FAV  # noqa: E402


def pump(ms: int):
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)


def wait_until(cond, timeout=60.0) -> bool:
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < timeout * 1000:
        if cond():
            return True
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        pump(20)
    return False


def check(name: str, cond: bool, extra: str = ""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra else ""), flush=True)
    if not cond:
        raise AssertionError(name)


qapp = QApplication(sys.argv)
theme.apply_theme(qapp)
win = app_mod.MainWindow()
win.resize(1480, 920)
win.show()
pump(300)
check("시작 스캔 완료 대기", wait_until(lambda: win.scanner is None, 60))
pump(800)
total = db.photo_count(win.conn)
check("사진 30장 로드", total == 30, f"total={total}")

# ------------------------------------------------------------------ 1) 검색
win.show_page("photos")
pump(200)
win.search.setText("Sony")
pump(450)
check("검색어 입력 → 450ms 디바운스 적용", "Sony" in win.lbl_subtitle.text() or "Sony" in win.photos_page._subtitle(len(win.photos_page.timeline.items)), win.lbl_subtitle)
sony = win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0 AND camera LIKE '%Sony%'").fetchone()["c"]
check("카메라 검색 결과 수 일치", len(win.photos_page.timeline.items) == sony, f"{len(win.photos_page.timeline.items)} vs {sony}")
win.search.setText("가족여행")
pump(450)
tag_cnt = win.conn.execute("SELECT COUNT(*) c FROM photo_tags pt JOIN tags t ON t.id=pt.tag_id WHERE t.name='가족여행'").fetchone()["c"]
check("태그 이름으로 검색", len(win.photos_page.timeline.items) == tag_cnt, f"{len(win.photos_page.timeline.items)} vs {tag_cnt}")
win.search.setText("")
pump(450)
check("검색어 지우면 전체 복귀", len(win.photos_page.timeline.items) == 30)

# ------------------------------------------------------------------ 2) 필터(사람/동물/태그/즐겨찾기)
people = db.people_list(win.conn)
check("강아지를 제외한 인물 1명", len(people) == 1)
pid = people[0]["id"]
win.people_page.open_photos.emit(app_mod.PhotoFilter(person_id=pid))
pump(300)
check("인물 클릭 → 해당 인물 사진만", len(win.photos_page.timeline.items) == people[0]["cnt"] == 3, f"{len(win.photos_page.timeline.items)}")
check("상단 제목이 인물 이름", "엄마" in win.lbl_title.text(), win.lbl_title.text())
animals = db.animals_list(win.conn)
win.animals_page.open_photos.emit(app_mod.PhotoFilter(animal="cat"))
pump(300)
check("동물 클릭 → 고양이 사진 1장", len(win.photos_page.timeline.items) == 1)
from unittest.mock import patch
from PySide6.QtWidgets import QInputDialog
for old, new in (("cat", "bear"), ("bear", "cat")):
    win.animals_page.open_photos.emit(app_mod.PhotoFilter(animal=old))
    pump(150)
    page = win.photos_page
    page.timeline.select_all()
    check("동물 종류 수정 버튼 표시", page.edit_animal.isVisible())
    with patch.object(QInputDialog, "getItem", return_value=(db.ANIMAL_LABELS[new], True)):
        page.edit_animal.click()
    check("종류 수정 후 기존 목록에서 제거", not page.timeline.items)
    check("다른 동물 유지", {a["label"] for a in db.animals_list(win.conn)} == {new, "dog"})
win.tags_page.open_photos.emit(app_mod.PhotoFilter(tag="가족여행"))
pump(300)
check("태그 보기 → 태그 사진 수 일치", len(win.photos_page.timeline.items) == tag_cnt)
win.show_page("favorites")
pump(300)
favs = win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0 AND favorite=1").fetchone()["c"]
check("즐겨찾기 페이지", len(win.photos_page.timeline.items) == favs, f"{len(win.photos_page.timeline.items)} vs {favs}")

# ------------------------------------------------------------------ 3) 뷰어: 즐겨찾기 토글 + 태그 추가/삭제
win.show_page("photos")
pump(300)
items = win.photos_page.timeline.items
target = next(it for it in items if not it[3])   # 즐겨찾기 아닌 사진
tpid = target[0]
ids = [it[0] for it in items]
win.open_viewer(ids, ids.index(tpid))
pump(1200)
v = win.viewer
check("뷰어 열림 + 미리보기 로드", v.isVisible() and v.canvas.pixmap is not None and not v.canvas.pixmap.isNull())
v._toggle_fav()
pump(200)
check("뷰어 즐겨찾기 → DB 반영", bool(db.get_photo(win.conn, tpid)["favorite"]))
check("뷰어 즐겨찾기 → 타임라인 반영", win.photos_page.timeline.by_id[tpid][P_FAV] == 1)
v.tag_input.setText("#UI테스트")
v._add_tag()
pump(200)
check("뷰어 태그 추가", "UI테스트" in db.tags_of(win.conn, tpid))
v._remove_tag("UI테스트")
pump(200)
check("뷰어 태그 삭제", "UI테스트" not in db.tags_of(win.conn, tpid))
v.go(1)
pump(500)
check("뷰어 다음 사진 이동", v.pos == (ids.index(tpid) + 1) % len(ids))
v.close_viewer()
pump(300)
check("뷰어 닫힘", not v.isVisible())
favs2 = win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0 AND favorite=1").fetchone()["c"]
check("사이드바 즐겨찾기 수 갱신", f"즐겨찾기 {favs2}장" in win.lbl_lib_sub.text(), win.lbl_lib_sub.text())

# ------------------------------------------------------------------ 4) 사람 이름 변경/합치기/숨기기 (DB + 페이지)
db.rename_person(win.conn, people[0]["id"], "테디")
win.people_page.refresh()
pump(200)
check("인물 이름 변경 반영", any((p["name"] or "") == "테디" for p in db.people_list(win.conn)))

# ------------------------------------------------------------------ 5) 썸네일/미리보기 전 포맷
os.makedirs(db.DATA_DIR / "thumbs", exist_ok=True)
rows = win.conn.execute("SELECT id, path, ext FROM photos WHERE missing=0").fetchall()
from thumbs import _build_thumb, _build_preview, thumb_file
bad_thumb = []
for r in rows:
    if _build_thumb(r["id"]) is None:
        bad_thumb.append((r["name"] if "name" in r.keys() else r["id"], r["ext"]))
check("모든 사진 썸네일 생성", not bad_thumb, str(bad_thumb))
bad_prev = [r["ext"] for r in rows if not _build_preview(r["id"], 800)]
check("모든 사진 미리보기 로드(HEIC/AVIF/JXL 등 포함)", not bad_prev, str(bad_prev))

# ------------------------------------------------------------------ 6) 중복 격리 (실제 이동 → 매니페스트 확인 → 원위치 후 재스캔)
win.show_page("duplicates")
check("중복 자동 검사 완료", wait_until(lambda: win.duplicates_page.groups is not None, 40))
dp = win.duplicates_page
pump(400)
check("추천 선택됨(그룹 수만큼)", len(dp.selected) == len(dp.groups), f"{len(dp.selected)} / {len(dp.groups)}")
g0 = next(g for g in dp.groups if g["kind"] == "exact")
victim = next(it for it in g0["items"] if it["id"] != g0["best"])
qres = duplicates.quarantine_photos(win.conn, [victim["id"]])
pump(200)
check("격리 이동 1장", qres["moved"] == 1 and qres["failed"] == 0, str(qres))
check("격리 후 DB에서 제거", db.get_photo(win.conn, victim["id"]) is None)
man = Path(qres["dest"]) / "manifest.json"
import json
mdata = json.loads(man.read_text(encoding="utf-8"))
moved_to = Path(mdata[0]["to"])
check("격리 파일/매니페스트 존재", moved_to.exists() and man.exists())
check("원본 경로는 비었음", not Path(victim["path"]).exists())
# 원위치 복원 + 격리 폴더 정리 후 재스캔
shutil.copy2(moved_to, victim["path"])
shutil.rmtree(qres["dest"], ignore_errors=True)
win.start_scan()
check("재스캔 완료", wait_until(lambda: win.scanner is None, 60))
pump(400)
check("재스캔 후 사진 30장 복구", db.photo_count(win.conn) == 30, f"{db.photo_count(win.conn)}")
check("재스캔 후 AI 대기 1장", db.ai_stats(win.conn)["pending"] == 1)
# 새로 추가된 사진 AI 재분석 (증분)
win.start_ai()
check("증분 AI 완료", wait_until(lambda: not win.ai_running, 120))
pump(400)
check("증분 AI 후 대기 0장", db.ai_stats(win.conn)["pending"] == 0)
check("증분 AI 후 인물/동물 유지", len(db.people_list(win.conn)) == 1 and
      {a["label"] for a in db.animals_list(win.conn)} == {"dog", "cat"})

# ------------------------------------------------------------------ 7) 카탈로그 백업 (UI 버튼 경로)
win.show_page("settings")
pump(300)
nas_dir = ROOT / "test_lib" / "nas_backup_ui"
if nas_dir.exists():
    shutil.rmtree(nas_dir, ignore_errors=True)
win.settings_page.ed_backup_root.setText(str(nas_dir))
win.settings_page.cmb_dup.setCurrentIndex(1)
win.settings_page.save()
pump(200)
check("설정 저장", db.load_settings().get("backup_root") == str(nas_dir), str(db.load_settings().get("backup_root")))
win.show_page("backup")
pump(300)
bp = win.backup_page
n_before = len(db.list_backups(win.conn, "catalog"))
bp.do_catalog_backup()
check("카탈로그 백업 완료", wait_until(lambda: len(db.list_backups(win.conn, "catalog")) == n_before + 1, 20))
b = db.list_backups(win.conn, "catalog")[0]
check("카탈로그 zip 존재 + 검증", os.path.exists(b["path"]) and bool(backup.validate_catalog_zip(b["path"])))
bp.refresh()
pump(200)
check("최근 백업 목록 표시", bp.cat_list.count() >= 1)
# 원본 백업 (UI 경로)
bp.do_originals_backup()
check("원본 백업 워커 시작", bp.worker is not None)
check("원본 백업 완료", wait_until(lambda: bp.worker is None, 60))
pump(300)
backed = win.conn.execute("SELECT COUNT(*) c FROM backup_files").fetchone()["c"]
check("원본 30장 백업 기록", backed == 30, f"{backed}")
files_on_nas = sum(1 for p in nas_dir.rglob("*") if p.is_file())
check("NAS 폴더에 30개 파일", files_on_nas == 30, f"{files_on_nas}")
bp.refresh()
pump(200)
check("백업 페이지 상태 문구", "모두 백업됨" in bp.lbl_orig_state.text(), bp.lbl_orig_state.text())

# ------------------------------------------------------------------ 8) 카탈로그 복구 (UI 경로: 파일 검증까지)
from pages_backup import fmt_ts
check("복구 파일 검증 통과", backup.validate_catalog_zip(b["path"]).get("app") == "PhotoNest")
# 실제 복구는 같은 zip을 restore_catalog로 (다이얼로그 없이)
db.add_tag(win.conn, [tpid], "복구테스트")
backup.restore_catalog(win.conn, b["path"])
win.conn.commit()
tags_after = dict(db.all_tags(win.conn))
check("복구 후 백업 시점 태그로 되돌림", "복구테스트" not in tags_after and "가족여행" in tags_after, str(tags_after))
check("복구 후 사진 30장", db.photo_count(win.conn) == 30)

win.close()
pump(300)
print("UI-FLOWS OK", flush=True)
