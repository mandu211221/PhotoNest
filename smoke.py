"""PhotoNest - 빌드된 실행 파일 검증용 스모크 테스트.

`PhotoNest.exe --smoke-test <출력 폴더>` 로 실행하면
  - 읽기 전용 자원(모델·아이콘) 로드
  - (PHOTONEST_SMOKE_PHOTOS 가 있으면) 폴더 추가 → 스캔 → AI 분석
  - 모든 사진의 썸네일/미리보기 생성 (HEIC/AVIF/JXL 등 포함)
  - 페이지 이동과 뷰어 열기, 화면 캡처
를 수행하고 결과를 result.json 에 기록한다.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QEventLoop
from PySide6.QtWidgets import QApplication

import db
import version


def _pump(ms: int):
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)


def _wait_until(cond, timeout: float) -> bool:
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < timeout * 1000:
        if cond():
            return True
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        _pump(25)
    return False


def run(app, win, outdir: Path) -> bool:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    shots = outdir / "shots"
    shots.mkdir(exist_ok=True)
    started = time.time()
    errors: list[str] = []
    checks: dict[str, object] = {}

    # 슬롯에서 발생한 예외도 기록
    old_hook = sys.excepthook

    def hook(exc_type, exc, tb):
        errors.append("".join(traceback.format_exception(exc_type, exc, tb))[-2000:])
        old_hook(exc_type, exc, tb)

    sys.excepthook = hook

    def check(name: str, cond: bool, extra=None) -> bool:
        checks[name] = {"ok": bool(cond)}
        if extra is not None:
            checks[name]["extra"] = extra
        if not cond:
            errors.append(f"check failed: {name} ({extra})")
        return bool(cond)

    info = {
        "app": version.APP_NAME, "version": version.VERSION,
        "frozen": db.FROZEN, "data_mode": db.DATA_MODE,
        "data_dir": str(db.DATA_DIR), "res_dir": str(db.RES_DIR),
        "executable": sys.executable,
        "platform": app.platformName(),
    }

    try:
        import ai
        import netpaths
        import thumbs
        check("models_bundled", ai.models_present(), {"models_dir": str(ai.MODELS_DIR)})
        check("app_icon", not win.windowIcon().isNull())
        check("version_shown_in_title", f"v{version.VERSION}" in win.windowTitle(), win.windowTitle())
        check("network_path_parse",
              netpaths.parse_network_input("smb://NAS/photo/2024", "photo") == r"\\nas\photo\2024"
              and netpaths.parse_network_input("192.168.0.10", "photo") == r"\\192.168.0.10\photo"
              and netpaths.parse_network_input("Sony", "photo") is None
              and hasattr(win, "scan_banner") and hasattr(win, "btn_scan_stop"))

        photos_dir = os.environ.get("PHOTONEST_SMOKE_PHOTOS", "").strip()
        if photos_dir and os.path.isdir(photos_dir):
            roots = [r["path"] for r in db.list_roots(win.conn)]
            if os.path.normcase(photos_dir) not in [os.path.normcase(r) for r in roots]:
                win.add_library_root(photos_dir)
            elif win.scanner is None:
                win.start_scan()
            _wait_until(lambda: win.scanner is None, 180)
            _pump(600)
            total = db.photo_count(win.conn)
            expect = int(os.environ.get("PHOTONEST_SMOKE_EXPECT", "0") or 0)
            check("scan_photos", total > 0 and (expect == 0 or total == expect), {"photos": total, "expected": expect})
            states = {k: v.get("state") for k, v in win.scan_root_status.items()}
            check("scan_status_recorded", bool(states) and all(s == "ok" for s in states.values()), states)
            check("scan_banner_hidden_when_done", not win.scan_banner.isVisible())
            _pump(1500)

            win.start_ai()
            done = _wait_until(lambda: not win.ai_running, 300)
            _pump(500)
            st = db.ai_stats(win.conn)
            check("ai_done", done and st["pending"] == 0, st)
            check("ai_people", len(db.people_list(win.conn)) >= 1, len(db.people_list(win.conn)))
            check("ai_animals", len(db.animals_list(win.conn)) >= 1, len(db.animals_list(win.conn)))

            # 썸네일/미리보기: HEIC, AVIF, JXL 등 모든 확장자 디코딩 확인
            rows = win.conn.execute("SELECT id, ext FROM photos WHERE missing=0").fetchall()
            bad_thumb = [r["ext"] for r in rows if thumbs._build_thumb(r["id"]) is None]
            bad_prev = [r["ext"] for r in rows if thumbs._build_preview(r["id"], 800) is None]
            check("thumbs_all_formats", not bad_thumb, bad_thumb)
            check("previews_all_formats", not bad_prev, bad_prev)
            exts = sorted({(r["ext"] or "").lstrip(".").lower() for r in rows})
            checks["extensions"] = exts

        (outdir / "smoke.log").write_text(f"smoke start {time.strftime('%Y-%m-%d %H:%M:%S')}\n", encoding="utf-8")

        # 페이지 순회 + 캡처
        for key in ("photos", "favorites", "people", "animals", "tags", "duplicates", "map", "backup", "settings"):
            win.show_page(key)
            _pump(1200)
            if key == "duplicates":
                _wait_until(lambda: win.duplicates_page.groups is not None, 40)
                _pump(600)
            elif key == "map":
                _pump(3500)
            elif key == "photos":
                _pump(1500)
            win.grab().save(str(shots / f"{key}.png"))
        check("pages_ok", not errors, list(errors))

        # 뷰어
        win.show_page("photos")
        _pump(800)
        items = win.photos_page.timeline.items
        check("timeline_items", bool(items), len(items))
        if items:
            ids = [it[0] for it in items]
            win.open_viewer(ids, 0)
            loaded = _wait_until(lambda: win.viewer.canvas.pixmap is not None and not win.viewer.canvas.pixmap.isNull(), 10)
            _pump(500)
            check("viewer_loaded", win.viewer.isVisible() and loaded)
            win.grab().save(str(shots / "viewer.png"))
            win.viewer.close_viewer()
            _pump(300)
    except Exception:  # noqa: BLE001
        errors.append(traceback.format_exc())
    finally:
        sys.excepthook = old_hook

    ok = not errors and bool(checks) and all(v.get("ok", True) for v in checks.values() if isinstance(v, dict))
    result = {
        "ok": ok, "seconds": round(time.time() - started, 1), "info": info,
        "checks": checks, "errors": errors,
    }
    try:
        (outdir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(outdir / "smoke.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    except Exception:  # noqa: BLE001
        pass
    try:
        win.close()
    except Exception:  # noqa: BLE001
        pass
    _pump(300)
    return ok
