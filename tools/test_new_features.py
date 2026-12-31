"""신규 기능 검증: 스캔 배너 닫기(X) 버튼, 사이드바 스캔 중지 버튼, 라이브러리 폴더 관리 대화상자 수동 스캔,
자동 업데이트 확인 가드, 설정 백업·복원, 업데이트 토글 저장, 스캔 병렬화 결과 무결성."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

DATA = ROOT / "test_lib" / "newfeat_data"
SHOTS = ROOT / "test_lib" / "newfeat_shots"
PHOTOS = ROOT / "test_lib" / "newfeat_photos"
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(SHOTS, ignore_errors=True)
shutil.rmtree(PHOTOS, ignore_errors=True)
SHOTS.mkdir(parents=True, exist_ok=True)
os.environ["PHOTONEST_DATA_DIR"] = str(DATA)

# 픽스처: 합성 사진 N장 (스캔이 충분히 길어지도록 stat/메타 읽기에 지연을 주입한다)
N = 200
from PIL import Image  # noqa: E402

t_fix = time.time()
for i in range(N):
    sub = PHOTOS / f"d{i % 4}"
    sub.mkdir(parents=True, exist_ok=True)
    w, h = 360, 280
    im = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
    im.save(sub / f"IMG_{i:05d}.jpg", quality=80)
print(f"픽스처 생성: {N}장 ({time.time() - t_fix:.1f}초)", flush=True)

from PySide6.QtCore import QElapsedTimer, QEventLoop  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

import app as app_mod  # noqa: E402
import db  # noqa: E402
import scanner as scanner_mod  # noqa: E402
import theme  # noqa: E402
import update  # noqa: E402
import version  # noqa: E402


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


# 스캔을 느리게 만드는 워커 래퍼 (정지/배너 테스트의 타이밍을 결정적으로 만든다)
_orig_stat = scanner_mod._stat_file
_orig_meta = scanner_mod._read_meta


def slow_stat(*a, **k):
    time.sleep(0.025)
    return _orig_stat(*a, **k)


def slow_meta(*a, **k):
    time.sleep(0.025)
    return _orig_meta(*a, **k)


# ------------------------------------------------------------------ 0) 버전
_vparts = version.VERSION.split(".")
check("버전 형식(x.y.z)", len(_vparts) == 3 and all(p.isdigit() for p in _vparts), version.VERSION)

# ------------------------------------------------------------------ 1) UI
qapp = QApplication(sys.argv)
theme.apply_theme(qapp)
win = app_mod.MainWindow()
win.resize(1480, 920)
win.show()
pump(300)
check("시작 시 스캔 없음", win.scanner is None and db.photo_count(win.conn) == 0)
check("배너 닫기 버튼 존재", win.btn_scan_close is not None)
check("배너 숨김 상태에서는 X 버튼도 안 보임", not win.scan_banner.isVisible() and not win.btn_scan_close.isVisible())
check("사이드바 중지 버튼 초기 숨김", not win.btn_scan_stop_side.isVisible())
check("업데이트 토글 기본값 켜짐", bool(win.settings.get("auto_update_check", True)) is True)

# ------------------------------------------------------------------ 2) 자동 업데이트 확인 가드
class _BombWorker:
    def __init__(self, *a, **k):
        raise AssertionError("업데이트 워커가 생성되어서는 안 됩니다")


_orig_worker_cls = update.UpdateCheckWorker
update.UpdateCheckWorker = _BombWorker
try:
    # (가) 소스/커스텀 모드: 네트워크 확인을 하지 않는다
    win._update_worker = None
    win._maybe_auto_update()
    check("커스텀 모드에서는 업데이트 확인 안 함", win._update_worker is None)

    # (나) 설치/포터블 모드지만 설정에서 끈 경우
    db.DATA_MODE = "installed"
    win.settings["auto_update_check"] = False
    win._maybe_auto_update()
    check("토글 꺼짐 → 업데이트 확인 안 함", win._update_worker is None)

    # (다) 토글 켜짐 + 스모크 검증 중
    win.settings["auto_update_check"] = True
    win._smoke = True
    win._maybe_auto_update()
    check("스모크 검증 중에는 업데이트 확인 안 함", win._update_worker is None)

    # (라) 정상 조건(설치 모드·토글 켬·스모크 아님)이면 확인을 시도한다 (양성 대조)
    win._smoke = False
    try:
        win._maybe_auto_update()
        raised = False
    except AssertionError:
        raised = True
    check("설치 모드+토글 켬 → 업데이트 확인 시도", raised)
finally:
    update.UpdateCheckWorker = _orig_worker_cls
    db.DATA_MODE = "custom"
    win._smoke = False
    win._update_worker = None
    win.settings["auto_update_check"] = True
    db.save_settings(win.settings)

# ------------------------------------------------------------------ 3) 스캔 배너 닫기(X) 버튼
scanner_mod._stat_file = slow_stat
scanner_mod._read_meta = slow_meta
try:
    rid = win.add_library_root(str(PHOTOS))
    check("폴더 등록 + 스캔 시작", rid is not None and win.scanner is not None)
    pump(250)
    check("스캔 중 배너 표시", win.scan_banner.isVisible())
    check("스캔 중 X 버튼 표시·활성", win.btn_scan_close.isVisible() and win.btn_scan_close.isEnabled())
    check("스캔 중 사이드바 중지 버튼 표시·활성",
          win.btn_scan_stop_side.isVisible() and win.btn_scan_stop_side.isEnabled())
    win.grab().save(str(SHOTS / "01_scanning_with_close_btn.png"))

    # X 클릭 → 배너만 사라지고 스캔은 계속, 사이드바 상태 유지
    win.btn_scan_close.click()
    pump(60)
    check("X 클릭 → 배너 숨김", not win.scan_banner.isVisible())
    check("X 클릭 후에도 스캔 진행", win.scanner is not None)
    check("X 클릭 후 사이드바는 스캔 상태 유지",
          any(k in win.lbl_scan.text() for k in ("스캔", "폴더", "연결")), win.lbl_scan.text())
    check("X 클릭 후에도 사이드바 중지 버튼 유지", win.btn_scan_stop_side.isVisible())
    pump(400)
    check("배너는 스캔 중 다시 나타나지 않음", not win.scan_banner.isVisible())
    win.grab().save(str(SHOTS / "02_banner_closed_scan_continues.png"))

    check("전체 스캔 완료", wait_until(lambda: win.scanner is None and db.photo_count(win.conn) == N, 90))
    pump(400)
    check("완료 후 배너 숨김", not win.scan_banner.isVisible())
    check("완료 후 사이드바 중지 버튼 숨김", not win.btn_scan_stop_side.isVisible())
    check("완료 후 사이드바 '스캔 완료'", "스캔 완료" in win.lbl_scan.text(), win.lbl_scan.text())
    st = win.scan_root_status.get(rid)
    check("병렬 스캔 결과 무결성(폴더 상태 ok)", st is not None and st["state"] == "ok" and st["found"] == N, str(st))
    row = win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0 AND size>0 AND mtime_ns>0").fetchone()
    check("병렬 스캔 메타데이터(크기·수정일) 모두 기록", row["c"] == N, str(row["c"]))

    # 새 스캔 시작 → 배너 다시 표시
    win.start_scan()
    check("새 스캔 → 배너 다시 표시", win.scan_banner.isVisible() and win.btn_scan_close.isVisible())
    check("새 스캔 → 사이드바 중지 버튼 다시 표시", win.btn_scan_stop_side.isVisible())
    check("증분 스캔 종료", wait_until(lambda: win.scanner is None, 90))
    pump(300)
finally:
    scanner_mod._stat_file = _orig_stat
    scanner_mod._read_meta = _orig_meta

# ------------------------------------------------------------------ 4) 사이드바 스캔 중지 버튼
scanner_mod._stat_file = slow_stat
scanner_mod._read_meta = slow_meta
try:
    win.start_scan()
    pump(200)
    check("재스캔 중 중지 버튼 표시·활성",
          win.btn_scan_stop_side.isVisible() and win.btn_scan_stop_side.isEnabled())
    win.grab().save(str(SHOTS / "03_sidebar_stop_btn.png"))

    win.btn_scan_stop_side.click()          # → stop_scan
    pump(30)
    check("중지 클릭 → 배너/사이드바 중지 버튼 비활성",
          (not win.btn_scan_stop.isEnabled()) and (not win.btn_scan_stop_side.isEnabled()))
    check("중지 중 상태 문구", "중지" in win.lbl_scan.text(), win.lbl_scan.text())
    check("중지 후 스캔 종료", wait_until(lambda: win.scanner is None, 90))
    pump(400)
    check("중지 후 사이드바 '스캔 중지됨'", win.lbl_scan.text() == "스캔 중지됨", win.lbl_scan.text())
    check("중지 후 배너 숨김", not win.scan_banner.isVisible())
    check("중지 후 중지 버튼 숨김", not win.btn_scan_stop_side.isVisible())
    n_partial = db.photo_count(win.conn)
    check("중지 시점까지 추가된 사진은 카탈로그에 남음", 0 < n_partial <= N, str(n_partial))
    win.grab().save(str(SHOTS / "04_after_stop.png"))

    # 중지 후에도 다음 스캔에서 중지 버튼(배너·사이드바)이 다시 활성되는지 확인
    win.start_scan()
    pump(60)
    check("중지 후 새 스캔 → 중지 버튼 다시 활성", win.btn_scan_stop.isEnabled() and win.btn_scan_stop_side.isEnabled())
    win.stop_scan()
    check("두 번째 중지 종료", wait_until(lambda: win.scanner is None, 90))
    pump(300)
finally:
    scanner_mod._stat_file = _orig_stat
    scanner_mod._read_meta = _orig_meta

# ------------------------------------------------------------------ 5) 라이브러리 폴더 관리 대화상자: 수동 스캔
scanner_mod._stat_file = slow_stat
scanner_mod._read_meta = slow_meta
try:
    fdlg = app_mod.FoldersDialog(win, win)
    fdlg.show()
    pump(250)
    row_scan_btns = [b for b in fdlg.findChildren(QPushButton) if b.text() == "지금 스캔"]
    check("대화상자: 폴더별 [지금 스캔] 버튼", len(row_scan_btns) == 1, str(len(row_scan_btns)))
    check("대화상자: [모두 스캔] 버튼 표시·활성",
          fdlg.btn_scan_all.isVisible() and fdlg.btn_scan_all.isEnabled())
    fdlg.grab().save(str(SHOTS / "05_folders_dialog_scan_btns.png"))

    # [모두 스캔] 클릭 → 대화상자 종료, 메인 창에서 전체 스캔 시작(배너 표시)
    fdlg.btn_scan_all.click()
    pump(200)
    check("모두 스캔 클릭 → 대화상자 닫힘", not fdlg.isVisible())
    check("모두 스캔 클릭 → 전체 스캔 시작", win.scanner is not None and win.scanner.root_ids is None)
    check("모두 스캔 클릭 → 배너 표시", win.scan_banner.isVisible())
    check("전체 스캔 완료(200장)", wait_until(lambda: win.scanner is None and db.photo_count(win.conn) == N, 90))
    pump(300)

    # 폴더별 [지금 스캔] 클릭 → 해당 폴더만 스캔
    rid0 = db.list_roots(win.conn)[0]["id"]
    fdlg2 = app_mod.FoldersDialog(win, win)
    fdlg2.show()
    pump(200)
    [b for b in fdlg2.findChildren(QPushButton) if b.text() == "지금 스캔"][0].click()
    pump(150)
    check("지금 스캔 클릭 → 대화상자 닫힘 + 단일 폴더 스캔",
          (not fdlg2.isVisible()) and win.scanner is not None and win.scanner.root_ids == [rid0],
          str(getattr(win.scanner, "root_ids", None)))
    check("단일 폴더 스캔 완료", wait_until(lambda: win.scanner is None, 90))
    pump(200)
finally:
    scanner_mod._stat_file = _orig_stat
    scanner_mod._read_meta = _orig_meta

# ------------------------------------------------------------------ 6) 설정 백업 · 복원
sp = win.settings_page
win.show_page("settings")
pump(300)
check("설정 카드 위젯 존재",
      sp.chk_auto_update is not None and sp.btn_update_check is not None
      and sp.btn_settings_export is not None and sp.btn_settings_import is not None)
check("설정 카드에 토글 표시·켜짐", sp.chk_auto_update.isVisible() and sp.chk_auto_update.isChecked())

# 현재 설정 변경 → 내보내기 → 변경 → 불러오기 → 복원 확인
win.settings["dup_threshold"] = 3
db.save_settings(win.settings)
export_path = SHOTS / "settings_export.json"
sp._write_settings_file(str(export_path))
data = json.loads(export_path.read_text(encoding="utf-8"))
check("내보내기 파일 형식", data.get("app") == "PhotoNest" and data.get("version") == version.VERSION,
      str(data.get("version")))
check("내보내기 키는 허용 키만", set(data["settings"].keys()) <= set(sp.SETTINGS_KEYS),
      str(sorted(set(data["settings"].keys()) - set(sp.SETTINGS_KEYS))))
check("내보내기 내용 반영", data["settings"].get("dup_threshold") == 3, str(data["settings"].get("dup_threshold")))

win.settings["dup_threshold"] = 12
db.save_settings(win.settings)
ok = sp._apply_settings_data(data, ask=False)
pump(200)
check("불러오기 적용 성공", ok is True)
check("불러오기 후 설정 복원", db.load_settings().get("dup_threshold") == 3,
      str(db.load_settings().get("dup_threshold")))
check("불러오기 후 UI 갱신", sp.cmb_dup.currentData() == 3, str(sp.cmb_dup.currentData()))

# 잘못된 파일 / 적용할 키 없는 파일
check("형식 잘못된 데이터 거부", sp._apply_settings_data({"settings": "x"}, ask=False) is False)
check("허용 키 없는 데이터 거부", sp._apply_settings_data({"settings": {"알수없는키": 1}}, ask=False) is False)
check("거부 후 설정 유지", db.load_settings().get("dup_threshold") == 3)

# ------------------------------------------------------------------ 7) 업데이트 토글 저장 / 수동 확인 버튼
sp.chk_auto_update.setChecked(False)
sp.save(silent=True)
check("토글 끄기 저장", db.load_settings().get("auto_update_check") is False)
sp.refresh()
check("새로고침 후 토글 상태 유지(꺼짐)", sp.chk_auto_update.isChecked() is False)

calls = []
_orig_check = win.check_for_update
win.check_for_update = lambda manual=True: calls.append(manual)
sp.btn_update_check.click()
pump(60)
win.check_for_update = _orig_check
check("'지금 확인' 버튼 → 수동 확인 호출", calls == [True], str(calls))

sp.chk_auto_update.setChecked(True)
sp.save(silent=True)
check("토글 켜기 저장 복원", db.load_settings().get("auto_update_check") is True)

win.close()
pump(300)
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(PHOTOS, ignore_errors=True)
print("NEW-FEATURES OK", flush=True)
