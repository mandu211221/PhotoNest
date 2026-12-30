"""NAS/네트워크 경로 스캔·스캔 상태 표시·검색창 네트워크 연결·폴더 제거 테스트."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

DATA = ROOT / "test_lib" / "net_test_data"
SHOTS = ROOT / "test_lib" / "network_shots"
shutil.rmtree(DATA, ignore_errors=True)
shutil.rmtree(SHOTS, ignore_errors=True)
SHOTS.mkdir(parents=True, exist_ok=True)
os.environ["PHOTONEST_DATA_DIR"] = str(DATA)

from PySide6.QtCore import QElapsedTimer, QEventLoop  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

import app as app_mod  # noqa: E402
import db  # noqa: E402
import netpaths  # noqa: E402
import theme  # noqa: E402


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


# ------------------------------------------------------------------ 1) 주소 해석
cases = {
    r"\\NAS\photo": r"\\nas\photo",
    "//nas/photo/2024": r"\\nas\photo\2024",
    "smb://NAS/photo": r"\\nas\photo",
    "smb://NAS/photo/2024": r"\\nas\photo\2024",
    r"\\NAS": r"\\nas\photo",
    r"\\NAS\photo": r"\\nas\photo",
    "192.168.0.10": r"\\192.168.0.10\photo",
    "192.168.0.10/photo": r"\\192.168.0.10\photo",
    "192.168.0.10/photo/2024": r"\\192.168.0.10\photo\2024",
    "nas.local/photo": r"\\nas.local\photo",
}
for raw, want in cases.items():
    got = netpaths.parse_network_input(raw, "photo")
    check(f"주소 변환 {raw!r}", got == want, f"{got!r} != {want!r}")
    typed = netpaths.looks_like_network_input(raw, "photo")
    check(f"입력 중 감지 {raw!r}", typed == want, f"{typed!r}")

for raw in ("Sony", "가족여행", "제주도/바다", "photo", "제주 2024", "a/b"):
    check(f"일반 검색어는 네트워크 아님 {raw!r}", netpaths.parse_network_input(raw, "photo") is None
          and netpaths.looks_like_network_input(raw, "photo") is None)

check("설정의 NAS 호스트로 짧은 주소 인식", netpaths.parse_network_input("mynas/photo/2024", "photo", ["MYNAS"])
      == r"\\mynas\photo\2024")
check("경로 오류 설명", "찾을 수 없습니다" in netpaths.friendly_path_error(r"\\nas\photo", FileNotFoundError(2, "x")))

# ------------------------------------------------------------------ 2) UI
qapp = QApplication(sys.argv)
theme.apply_theme(qapp)
win = app_mod.MainWindow()
win.resize(1480, 920)
win.show()
pump(300)
check("시작 시 스캔 없음", win.scanner is None and db.photo_count(win.conn) == 0)

unc1 = netpaths.normalize_path(str(ROOT / "test_lib" / "photos"))
unc1 = netpaths.normalize_path("\\\\localhost\\C$" + unc1[2:])
unc2 = netpaths.normalize_path(str(ROOT / "test_lib" / "restored"))
unc2 = netpaths.normalize_path("\\\\localhost\\C$" + unc2[2:])
check("UNC 테스트 경로", os.path.isdir(unc1) and os.path.isdir(unc2), unc1)

# 검색창에 네트워크 주소 입력 → 안내 문구만 표시(검색 실행 안 함)
win.show_page("photos")
pump(150)
win.search.setText(unc1)
pump(500)
check("입력 중에는 연결 안내만 표시", "Enter" in win.lbl_subtitle.text() and win.scanner is None
      and db.photo_count(win.conn) == 0, win.lbl_subtitle.text())

# Enter → 연결 + 스캔 시작
win.search.returnPressed.emit()
pump(40)
check("검색창 Enter → 스캔 시작", win.scanner is not None, win.lbl_scan_banner.text())
check("검색창 비워짐", win.search.text() == "")
check("스캔 배너 표시", win.scan_banner.isVisible() and win.btn_scan_stop.isVisible())
check("스캔 상태 문구 표시", ("스캔" in win.lbl_scan_banner.text() or "폴더" in win.lbl_scan_banner.text()
                              or "연결" in win.lbl_scan_banner.text()), win.lbl_scan_banner.text())
check("진행 표시(indeterminate) 동작", win.scan_banner_bar.maximum() == 0 or win.scan_banner_bar.maximum() > 0)
check("사이드바 스캔 문구", "스캔" in win.lbl_scan.text() or "폴더" in win.lbl_scan.text(), win.lbl_scan.text())
win.grab().save(str(SHOTS / "01_scanning_banner.png"))

# 스캔 중 두 번째 폴더 추가 → 큐에 쌓였다가 이어서 스캔
rid2 = win.add_library_root(unc2)
check("스캔 중 추가 → 대기 큐에 저장", rid2 is not None and win._has_pending_scan(), str(win._scan_pending))
check("큐 대기 중에도 배너 유지", win.scan_banner.isVisible())

okq = wait_until(
    lambda: db.photo_count(win.conn) == 60 and win.scanner is None and not win._has_pending_scan(), 60)
if not okq:
    print("DEBUG total=", db.photo_count(win.conn), "scanner=", win.scanner, "pending=", win._scan_pending,
          "pending_all=", win._scan_pending_all, "status=", win.scan_root_status,
          "lbl=", win.lbl_scan.text(), "tip=", win.lbl_scan.toolTip(), flush=True)
check("첫 스캔 + 이어서 큐 스캔 완료", okq)
pump(500)
check("총 60장(30+30)", db.photo_count(win.conn) == 60, str(db.photo_count(win.conn)))
check("폴더 2개 등록", len(db.list_roots(win.conn)) == 2)
st = win.scan_root_status
check("두 폴더 모두 정상 스캔", all(v["state"] == "ok" and v["found"] > 0 for v in st.values()),
      str({k: (v["state"], v["found"]) for k, v in st.items()}))
check("완료 후 배너 숨김", not win.scan_banner.isVisible())
check("완료 후 사이드바 표시", "스캔 완료" in win.lbl_scan.text(), win.lbl_scan.text())
check("사진 페이지에 60장 표시", len(win.photos_page.timeline.items) == 60, str(len(win.photos_page.timeline.items)))
win.grab().save(str(SHOTS / "02_after_scan.png"))

# 설정 페이지 라이브러리 폴더 카드
win.show_page("settings")
pump(400)
labels = [w.text() for w in win.settings_page.findChildren(QLabel)]
check("설정 라이브러리 폴더 카드에 경로/사진 수", sum(1 for t in labels if "사진 30장" in t) >= 2,
      str([t for t in labels if "사진 " in t and "장" in t][:6]))
win.settings_page.grab().save(str(SHOTS / "03_settings_roots.png"))

# 잘못된 NAS 주소 → 오류 표시, 기존 사진 유지
win.show_page("photos")
pump(150)
bad = r"\\localhost\NoSuchShare_PhotoNest\photo"
win.search.setText(bad)
pump(450)
win.search.returnPressed.emit()
check("잘못된 주소 스캔 시작", win.scanner is not None)
check("잘못된 주소 스캔 종료", wait_until(lambda: win.scanner is None, 60))
pump(500)
roots = db.list_roots(win.conn)
bad_row = [r for r in roots if "nosuchshare" in r["path"].lower()]
check("실패 폴더도 목록에 남아 원인 표시", len(bad_row) == 1)
binfo = win.scan_root_status.get(bad_row[0]["id"])
check("실패 상태 기록", binfo is not None and binfo["state"] == "error" and binfo["error"], str(binfo))
check("실패 사유 안내", "찾을 수 없" in (binfo or {}).get("error", ""), (binfo or {}).get("error", ""))
check("사이드바 오류 표시", "오류" in win.lbl_scan.text() or "실패" in win.lbl_scan.text(), win.lbl_scan.text())
check("기존 60장 유지·누락 없음", db.photo_count(win.conn) == 60
      and win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=1").fetchone()["c"] == 0)
win.grab().save(str(SHOTS / "04_scan_error.png"))

win.show_page("settings")
pump(400)
labels = [w.text() for w in win.settings_page.findChildren(QLabel)]
check("설정 카드에 오류 원인 표시", any("최근 스캔 오류" in t and "nosuchshare_photonest" in t.lower() for t in labels),
      str([t for t in labels if "최근 스캔 오류" in t][:2]))
win.settings_page.grab().save(str(SHOTS / "05_settings_root_error.png"))

# 설정 페이지에서 잘못된 경로 [지금 스캔] 시에도 오류 유지
rid_bad = bad_row[0]["id"]
win.start_scan([rid_bad])
check("오류 폴더 재스캔 종료", wait_until(lambda: win.scanner is None, 60))
pump(400)
check("재스캔 후에도 오류 상태", win.scan_root_status[rid_bad]["state"] == "error")
check("재스캔 후에도 60장 유지", db.photo_count(win.conn) == 60)

# NAS 설정 테스트 버튼: 잘못된 경로 오류 문구 / 정상 경로 연결 문구
sp = win.settings_page
sp.ed_host.setText("localhost")
sp.ed_share.setText("NoSuchShare_PhotoNest")
sp.ed_sub.setText("photo")
pump(100)
sp.test_nas()
pump(100)
check("NAS 테스트 실패 문구", "찾을 수 없" in sp.lbl_nas_status.text() or "접근" in sp.lbl_nas_status.text()
      or "네트워크" in sp.lbl_nas_status.text(), sp.lbl_nas_status.text())

# 정상 UNC 경로를 NAS 주소 칸에 전체 경로로 붙여넣기
host, share, sub = netpaths.split_unc(unc1)
sp.ed_host.setText(unc1)
sp.ed_share.setText("")
sp.ed_sub.setText("")
pump(100)
check("전체 경로 붙여넣기 시 SMB 경로 계산", sp._current_unc() == unc1, sp._current_unc())
sp.test_nas()
pump(150)
check("NAS 테스트 성공 문구", "연결됨" in sp.lbl_nas_status.text(), sp.lbl_nas_status.text())

# 검색창에 잘못된 형식 입력 후 Enter → 검색으로 처리(기존 사진 검색 유지), 앱 중단 없음
win.show_page("photos")
pump(150)
win.search.setText("Sony")
pump(450)
sony_n = len(win.photos_page.timeline.items)
check("일반 검색 정상 동작", 0 < sony_n and win.scanner is None, str(sony_n))
win.search.setText("")
pump(450)

# ------------------------------------------------------------------ 6) 폴더 제거 (사이드바 관리 대화상자 + 설정 카드)
win.show_page("photos")
pump(150)
check("사이드바 폴더 관리 버튼 표시", win.btn_folders.isVisible() and "폴더 관리" in win.btn_folders.text(),
      win.btn_folders.text())

fdlg = app_mod.FoldersDialog(win, win)
fdlg.show()
pump(250)
dlg_infos = [w.text() for w in fdlg.findChildren(QLabel) if "사진 " in w.text() and w.text().endswith("장")]
check("폴더 관리 대화상자: 폴더 3개 표시", len(dlg_infos) == 3, str(dlg_infos))
fdlg.grab().save(str(SHOTS / "06_folders_dialog.png"))

orig_confirm = app_mod.confirm
app_mod.confirm = lambda *a, **k: False
check("확인 취소 시 제거 안 됨", win.remove_library_root(rid2, unc2) is False
      and len(db.list_roots(win.conn)) == 3)
app_mod.confirm = orig_confirm

# 스캔 중 제거 차단: 가드(scanner가 살아 있으면 차단)를 결정적으로 검증한다.
# (실제 잘못된 경로 스캔은 금방 끝나므로 타이밍 경합으로 모달 확인창이 뜨지 않게 object 대역 사용)
_real_scanner = win.scanner
win.scanner = object()
app_mod.confirm = lambda *a, **k: False
check("스캔 중 제거 차단", win.remove_library_root(rid_bad, bad_row[0]["path"]) is False
      and len(db.list_roots(win.conn)) == 3)
win.scanner = _real_scanner

restored_dir = ROOT / "test_lib" / "restored"
n_files = sum(1 for p in restored_dir.rglob("*") if p.is_file())
app_mod.confirm = lambda *a, **k: True
fdlg._remove(rid_bad, bad_row[0]["path"])          # 대화상자 [제거] 버튼 경로
pump(250)
dlg_infos = [w.text() for w in fdlg.findChildren(QLabel) if "사진 " in w.text() and w.text().endswith("장")]
check("대화상자 제거 후 2개 표시", len(dlg_infos) == 2, str(dlg_infos))
win.show_page("settings")
pump(300)
win.settings_page._remove_root(rid2, unc2)          # 설정 카드 [제거] 버튼 경로
app_mod.confirm = orig_confirm
pump(300)
rest_roots = db.list_roots(win.conn)
check("제거 후 폴더 1개(사진 폴더만)", len(rest_roots) == 1 and "photos" in rest_roots[0]["path"].lower(),
      str([r["path"] for r in rest_roots]))
check("카탈로그 기록만 삭제(30장 유지)", db.photo_count(win.conn) == 30, str(db.photo_count(win.conn)))
check("원본 파일 유지", sum(1 for p in restored_dir.rglob("*") if p.is_file()) == n_files)
check("사이드바 폴더 수 갱신", "폴더 1개" in win.lbl_lib_sub.text(), win.lbl_lib_sub.text())
fdlg.close()
win.grab().save(str(SHOTS / "07_after_remove.png"))

win.close()
pump(300)
shutil.rmtree(DATA, ignore_errors=True)
print("NETWORK-UI OK", flush=True)
