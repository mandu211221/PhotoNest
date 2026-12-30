"""지도 팝업 썸네일 검증: appthumb:// 스킴 등록, 핸들러 응답, 웹엔진 실로딩, 팝업 HTML 템플릿."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

DATA = ROOT / "test_lib" / "mappop_data"
shutil.rmtree(DATA, ignore_errors=True)
os.environ["PHOTONEST_DATA_DIR"] = str(DATA)

from PySide6.QtCore import QElapsedTimer, QEventLoop, QSize, QTimer, QUrl  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_mod  # noqa: E402,F401  (앱 임포트 시점에 스킴이 등록되는지 함께 확인)
import db  # noqa: E402
import mapthumb  # noqa: E402
import pages_backup  # noqa: E402
import thumbs  # noqa: E402
from scanner import Scanner  # noqa: E402

app = QApplication(sys.argv)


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


# ------------------------------------------------------------------ 0) 스킴 등록
check("scheme_register", mapthumb.register_scheme() is True)
check("scheme_register_idempotent", mapthumb.register_scheme() is True)

# ------------------------------------------------------------------ 1) 스캔 (GPS 사진 필요)
conn = db.init_db()
if not db.list_roots(conn):
    db.add_root(conn, str(ROOT / "test_lib" / "photos"))
loop = QEventLoop()
res = {}
sc = Scanner(None)
sc.progress.connect(lambda d, t, nm: None)
sc.finished_scan.connect(lambda s: (res.update(s), loop.quit()))
sc.failed.connect(lambda m: (res.update({"error": m}), loop.quit()))
QTimer.singleShot(120000, loop.quit)
sc.start()
loop.exec()
check("scan_ok", not res.get("error"), res.get("error"))

gps = conn.execute(
    "SELECT id, name, lat, lon FROM photos WHERE missing=0 AND lat IS NOT NULL AND lon IS NOT NULL"
).fetchall()
check("gps_photos", len(gps) >= 5, len(gps))
pid = gps[0]["id"]

# ------------------------------------------------------------------ 2) 썸네일 바이트
data = thumbs.thumb_bytes(pid)
check("thumb_bytes_jpeg", bool(data) and data[:2] == b"\xff\xd8",
      f"id={pid} len={len(data) if data else 0}")
check("thumb_bytes_cached", thumbs.thumb_bytes(pid)[:2] == b"\xff\xd8")
check("thumb_bytes_missing_id", thumbs.thumb_bytes(99999999) is None)

# ------------------------------------------------------------------ 3) 핸들러 단위 테스트 (가짜 job, Qt 6.10+ 시그니처)
class FakeJob:
    def __init__(self, url: QUrl):
        self._u = url
        self.replied = None
        self.failed = None

    def requestUrl(self):
        return self._u

    def reply(self, mime, device):
        self.replied = (mime, device)

    def fail(self, reason):
        self.failed = reason


h = mapthumb.ThumbSchemeHandler()

job = FakeJob(QUrl(f"appthumb://t/{pid}"))
h.requestStarted(job)
ok_mime = job.replied is not None and bytes(job.replied[0]) == b"image/jpeg"
ok_body = ok_mime and bytes(job.replied[1].data())[:2] == b"\xff\xd8"
check("handler_reply_jpeg", ok_mime and ok_body, job.replied[0] if job.replied else None)

job = FakeJob(QUrl("appthumb://t/99999999"))
h.requestStarted(job)
check("handler_missing_fail", job.replied is None and job.failed is not None, job.failed)

job = FakeJob(QUrl("appthumb://t/abc"))
h.requestStarted(job)
check("handler_bad_id_fail", job.replied is None and job.failed is not None, job.failed)

job = FakeJob(QUrl("appthumb://t"))
h.requestStarted(job)
check("handler_no_path_fail", job.replied is None and job.failed is not None, job.failed)

# ------------------------------------------------------------------ 4) MapPage 통합: 실제 웹엔진 로딩
class FakeWin:
    def __init__(self, c):
        self.conn = c

    def size(self):
        return QSize(1480, 920)

    def resize(self, _s):
        pass


mp = pages_backup.MapPage(FakeWin(conn))
mp.show()
mp.reload()
check("map_view_created", mp._view is not None)
# reload() 반환 직후·이벤트 펌핑 전에 연결하므로 loadFinished 유실 가능성 없음
loaded = {"ok": False}
mp._view.page().loadFinished.connect(lambda ok: loaded.update(ok=bool(ok)))
check("map_load_finished", wait_until(lambda: loaded["ok"], 30))

# 팝업과 동일한 스킴 URL로 Image 로딩 시도 (썸네일이 실제로 바이트까지 전달되는지 확인)
mp._view.page().runJavaScript(
    "window.__r='PENDING';"
    "const __i=new Image();"
    "__i.onload=()=>{window.__r=__i.naturalWidth+'x'+__i.naturalHeight;};"
    "__i.onerror=()=>{window.__r='ERR';};"
    f"__i.src='appthumb://t/{pid}';",
    lambda _: None)


def _probe_val() -> str:
    out = {"v": None}
    mp._view.page().runJavaScript("window.__r", lambda v: out.update(v=v))
    wait_until(lambda: out["v"] is not None, 5)
    return str(out["v"])


val = "PENDING"
_t = QElapsedTimer()
_t.start()
while val in ("PENDING", "None") and _t.elapsed() < 15000:
    pump(100)
    val = _probe_val()
print(f"[diag] result={val!r}", flush=True)
check("webengine_thumb_load", val not in ("ERR", "TIMEOUT", "None", "PENDING") and "x" in val, val)

# ------------------------------------------------------------------ 5) 팝업 HTML 템플릿
tpl = pages_backup.MAP_HTML
check("html_popup_img_tag", 'src="appthumb://t/' in tpl and 'class="mp-img"' in tpl and "onerror" in tpl)
check("html_popup_css", ".mp-img" in tpl and "object-fit:cover" in tpl)

mp.close()
print("MAP POPUP TESTS OK", flush=True)