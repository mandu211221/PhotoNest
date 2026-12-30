"""UI 오프스크린 스모크 테스트 + 페이지별 스크린샷 (preview/*.png)"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
# 실제 Windows 플랫폼으로 실행해야 시스템 글꼴이 제대로 렌더링된다 (offscreen 은 글꼴이 네모로 깨짐)
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

PREVIEW = ROOT.parent / "preview"
PREVIEW.mkdir(exist_ok=True)

from PySide6.QtCore import QElapsedTimer, QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import app as app_mod  # noqa: E402
import db  # noqa: E402
import theme  # noqa: E402

only = set(sys.argv[1:])


def pump(ms: int):
    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 30)
        time.sleep(0.01)


def shot(win, name: str):
    pump(350)
    pm = win.grab()
    path = PREVIEW / f"{len(list(PREVIEW.glob('ui_*.png')))+1:02d}_{name}.png"
    pm.save(str(path))
    print("SHOT", path.name, pm.width(), pm.height(), flush=True)


def main():
    qapp = QApplication(sys.argv)
    theme.apply_theme(qapp)
    win = app_mod.MainWindow()
    win.resize(1480, 920)
    win.show()
    pump(500)
    # 대기: 시작 스캔 완료
    for _ in range(120):
        if win.scanner is None:
            break
        pump(250)
    pump(1200)
    pages = [("photos", "사진"), ("favorites", "즐겨찾기"), ("people", "사람"), ("animals", "동물"),
             ("tags", "태그"), ("duplicates", "중복정리"), ("map", "지도"), ("backup", "백업"), ("settings", "설정")]
    for key, label in pages:
        if only and key not in only:
            continue
        win.show_page(key)
        if key == "duplicates":
            pump(7000)   # 자동 중복 검사
        elif key == "map":
            pump(4500)
        elif key in ("photos", "favorites"):
            pump(2500)   # 썸네일 로딩
        else:
            pump(900)
        shot(win, label)

    # 뷰어 열기
    if not only or "viewer" in only:
        win.show_page("photos")
        pump(1500)
        ids = [it[0] for it in win.photos_page.timeline.items]
        if ids:
            # 얼굴/동물 있는 사진 우선
            target = 0
            rows = win.conn.execute("SELECT photo_id FROM animals LIMIT 1").fetchone()
            if rows and rows["photo_id"] in ids:
                target = ids.index(rows["photo_id"])
            win.open_viewer(ids, target)
            pump(3500)
            shot(win, "뷰어_사진")
            win.viewer.close_viewer()
            pump(500)
        pts = win.conn.execute("SELECT id FROM photos WHERE taken_at IS NOT NULL ORDER BY taken_at DESC").fetchall()
        if pts:
            win.open_viewer([r["id"] for r in pts], 0)
            pump(3000)
            shot(win, "뷰어_일반")
            win.viewer.close_viewer()
            pump(400)
    win.close()
    pump(400)
    print("UI-SHOTS OK", flush=True)


if __name__ == "__main__":
    main()
