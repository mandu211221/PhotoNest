"""PhotoNest 앱 아이콘 생성: photonest.png / photonest.ico (그라데이션 + 카메라 글리프)"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

import icons  # noqa: E402


def render(size: int = 256) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    m = size * 0.04
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    path = QPainterPath()
    path.addRoundedRect(r, size * 0.24, size * 0.24)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0.0, QColor("#7c6cff"))
    g.setColorAt(0.55, QColor("#5a8dff"))
    g.setColorAt(1.0, QColor("#22d3ee"))
    p.fillPath(path, g)
    # 은은한 하이라이트
    hl = QLinearGradient(r.topLeft(), r.topLeft() + (r.bottomRight() - r.topLeft()) * 0.5)
    hl.setColorAt(0.0, QColor(255, 255, 255, 46))
    hl.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(path, hl)
    # 카메라 글리프
    svg = icons._svg("camera", "#ffffff", 2.1)
    renderer = QSvgRenderer(QByteArray(svg))
    gs = size * 0.56
    grect = QRectF((size - gs) / 2, (size - gs) / 2, gs, gs)
    renderer.render(p, grect)
    p.end()
    return img


def main():
    img = render(256)
    png = ROOT / "photonest.png"
    img.save(str(png))
    ico = ROOT / "photonest.ico"
    try:
        from PIL import Image
        im = Image.open(png).convert("RGBA")
        im.save(ico, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        print("icon:", png, ico)
    except Exception as e:  # noqa: BLE001
        print("ico skip:", e)


if __name__ == "__main__":
    main()
