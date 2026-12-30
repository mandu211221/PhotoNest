"""PhotoNest - 공용 UI 위젯 (둥근 썸네일, 클릭 카드, 반응형 그리드, 토스트)"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

import icons
import theme
from thumbs import ThumbService


def confirm(parent, title: str, text: str, ok_text: str = "확인", cancel_text: str = "취소",
            danger: bool = False) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.NoIcon)
    box.setStyleSheet("QMessageBox { background: #0f1422; } QMessageBox QLabel { color: #e8ecfa; font-size: 13px; }")
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(cancel_text, QMessageBox.ButtonRole.RejectRole)
    ok.setObjectName("danger" if danger else "primary")
    cancel.setObjectName("ghost")
    ok.setCursor(Qt.CursorShape.PointingHandCursor)
    cancel.setCursor(Qt.CursorShape.PointingHandCursor)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() == ok


def rounded_pixmap(src: QPixmap, w: int, h: int, radius: float, mode: str = "cover") -> QPixmap:
    """비율 유지 크롭(cover) 또는 맞춤(contain) 후 둥근 모서리로 자른 픽스맵."""
    if src.isNull() or w <= 0 or h <= 0:
        return QPixmap()
    dpr = 2
    out = QPixmap(w * dpr, h * dpr)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, w * dpr, h * dpr), radius * dpr, radius * dpr)
    p.setClipPath(path)
    sw, sh = src.width(), src.height()
    if mode == "cover":
        scale = max((w * dpr) / sw, (h * dpr) / sh)
        dw, dh = sw * scale, sh * scale
        target = QRectF(((w * dpr) - dw) / 2, ((h * dpr) - dh) / 2, dw, dh)
    else:
        scale = min((w * dpr) / sw, (h * dpr) / sh)
        dw, dh = sw * scale, sh * scale
        target = QRectF(((w * dpr) - dw) / 2, ((h * dpr) - dh) / 2, dw, dh)
    p.drawPixmap(target, src, QRectF(0, 0, sw, sh))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class CoverWidget(QLabel):
    """photo_id 의 썸네일을 비동기로 받아 둥글게 표시. kind: 'square' | 'circle'"""
    clicked = Signal()

    def __init__(self, thumbs: ThumbService, size: int = 160, radius: float = 16, kind: str = "square",
                 placeholder_icon: str = "photos", parent=None):
        super().__init__(parent)
        self.thumbs = thumbs
        self.photo_id: int | None = None
        self.kind = kind
        self.bg_size = size
        self.radius = radius if kind == "square" else size / 2
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._placeholder(placeholder_icon)
        self.thumbs.ready.connect(self._on_thumb)

    def _placeholder(self, icon_name: str = "photos"):
        pm = QPixmap(self.bg_size, self.bg_size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.bg_size, self.bg_size), self.radius, self.radius)
        p.fillPath(path, QBrush(QColor("#141b2d")))
        p.drawPixmap(self.bg_size // 2 - 16, self.bg_size // 2 - 16, icons.pixmap(icon_name, "#33405f", 32, 1.8))
        p.end()
        pm.setDevicePixelRatio(1)
        self.setPixmap(pm)

    def set_photo(self, photo_id: int | None, placeholder_icon: str = "photos"):
        self.photo_id = photo_id
        if photo_id is None:
            self._placeholder(placeholder_icon)
            return
        self._placeholder(placeholder_icon)
        self.thumbs.request(photo_id)

    def _on_thumb(self, pid: int, data: bytes):
        if pid != self.photo_id:
            return
        src = QPixmap()
        if not src.loadFromData(data):
            return
        self.setPixmap(rounded_pixmap(src, self.bg_size, self.bg_size, self.radius, "cover"))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


def face_pixmap(face_id: int | None, size: int = 112) -> QPixmap:
    """저장된 얼굴 크롭 이미지를 원형으로."""
    src = None
    if face_id is not None:
        import db  # 데이터 폴더는 실행 형태(소스/포터블/설치형)에 따라 달라진다
        p = db.DATA_DIR / "faces" / f"{face_id}.jpg"
        if p.exists():
            src = QPixmap(str(p))
    if src is None or src.isNull():
        pm = QPixmap(size * 2, size * 2)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QBrush(QColor("#1a2238")))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(0, 0, size * 2, size * 2)
        p.drawPixmap(size - 20, size - 20, icons.pixmap("people", "#566188", 40, 1.8))
        p.end()
        pm.setDevicePixelRatio(2)
        return pm
    pm = rounded_pixmap(src, size, size, size / 2, "cover")
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(124, 108, 255, 150), 2.0))
    p.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    p.end()
    return pm


class ClickableFrame(QFrame):
    clicked = Signal()
    right_clicked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit(e.globalPosition().toPoint())
        super().mousePressEvent(e)


class FlowGrid(QWidget):
    """창 너비에 따라 열 수가 바뀌는 반응형 그리드."""
    def __init__(self, min_cell: int = 190, gap: int = 14, parent=None):
        super().__init__(parent)
        self.min_cell = min_cell
        self.gap = gap
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(gap)
        self._widgets: list[QWidget] = []
        self._cols = 0

    def set_widgets(self, widgets: list[QWidget]):
        for w in self._widgets:
            self.grid.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
        self._widgets = widgets
        self._cols = 0
        self._reflow()

    def clear(self):
        self.set_widgets([])

    def _reflow(self):
        if not self._widgets:
            self._cols = 0
            return
        cols = max(1, (self.width() + self.gap) // (self.min_cell + self.gap))
        if cols == self._cols and self.grid.count() == len(self._widgets):
            return
        self._cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 0)
        for i, w in enumerate(self._widgets):
            r, c = divmod(i, cols)
            self.grid.addWidget(w, r, c)
            w.show()
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._reflow()


class Toast(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._kind = "info"

    def show_message(self, text: str, kind: str = "info", ms: int = 3600):
        self._kind = kind
        colors = {
            "info": ("#141c30", "#2a3a5f", "#e8ecfa"),
            "success": ("#0f2a25", "#1f6b57", "#a8f5da"),
            "error": ("#2c1620", "#7a3148", "#ffc2cf"),
            "warning": ("#2b2314", "#6e5a25", "#ffe2a3"),
        }
        bg, bd, fg = colors.get(kind, colors["info"])
        self.setStyleSheet(
            f"QLabel {{ background: {bg}; border: 1px solid {bd}; border-radius: 14px; color: {fg}; "
            f"padding: 12px 22px; font-size: 13px; font-weight: 600; }}")
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def reposition(self):
        if self.parent():
            pw = self.parent().width()
            ph = self.parent().height()
            self.setMaximumWidth(max(300, min(720, pw - 80)))
            self.adjustSize()
            self.move((pw - self.width()) // 2, ph - self.height() - 34)
