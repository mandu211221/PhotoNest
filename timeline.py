"""PhotoNest - 가상화 타임라인 그리드 (10만 장 이상도 부드럽게)"""
from __future__ import annotations

import time
from collections import OrderedDict

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap)
from PySide6.QtWidgets import QAbstractScrollArea, QMenu, QToolTip

import icons
import theme
from thumbs import ThumbService

# PHOTO_COLS 순서
P_ID, P_NAME, P_TAKEN, P_FAV, P_LAT, P_LON, P_W, P_H, P_PATH, P_EXT, P_SIZE, P_CAMERA, P_LIVE = range(13)
_FIELD_IDX = {"name": P_NAME, "taken_at": P_TAKEN, "favorite": P_FAV, "lat": P_LAT, "lon": P_LON,
              "live_kind": P_LIVE, "camera": P_CAMERA}
WEEKDAYS = "월화수목금토일"


def fmt_date_label(ts: int) -> str:
    tm = time.localtime(ts)
    return f"{tm.tm_year}년 {tm.tm_mon}월 {tm.tm_mday}일 {WEEKDAYS[tm.tm_wday]}요일"


def fmt_size(n: int) -> str:
    if n is None:
        return "-"
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "-"


class TimelineView(QAbstractScrollArea):
    selection_changed = Signal(int)
    photo_activated = Signal(int)
    favorite_toggled = Signal(int)
    add_tag_requested = Signal(list)
    open_explorer_requested = Signal(list)
    info_requested = Signal(int)

    def __init__(self, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.thumbs = thumbs
        self.setFrameShape(QAbstractScrollArea.Shape.NoFrame)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.verticalScrollBar().setSingleStep(90)
        self.horizontalScrollBar().setEnabled(False)

        self.items: list[tuple] = []
        self.by_id: dict[int, tuple] = {}
        self.sections: list[tuple[str, list[tuple]]] = []
        self.lookup: dict[int, tuple[int, int]] = {}
        self.selected: set[int] = set()
        self.hovered: int | None = None
        self._pressed: tuple[int, QPoint] | None = None

        self.pad = 30
        self.gap = 8
        self.header_h = 64
        self.section_gap = 14
        self.cols = 5
        self.tile = 220
        self._offsets: list[tuple[int, int, int]] = []   # (y, height, rows)
        self.total_h = 0
        self.cache: "OrderedDict[int, QPixmap]" = OrderedDict()
        self._want: list[int] = []

        self.thumbs.ready.connect(self._on_thumb)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.viewport().update())

        self._f_header = QFont()
        self._f_header.setPixelSize(18)
        self._f_header.setWeight(QFont.Weight.Bold)
        self._f_count = QFont()
        self._f_count.setPixelSize(12)
        self._f_count.setWeight(QFont.Weight.DemiBold)
        self._f_empty = QFont()
        self._f_empty.setPixelSize(16)
        self._f_empty.setWeight(QFont.Weight.DemiBold)
        self._f_empty_sub = QFont()
        self._f_empty_sub.setPixelSize(13)

        self._empty_title = "사진이 없습니다"
        self._empty_sub = "오른쪽 위 [폴더 추가]로 사진 폴더나 NAS를 연결해 보세요."

    # ------------------------------------------------------------------ 데이터
    def set_items(self, items: list[tuple], keep_scroll: bool = False):
        old_scroll = self.verticalScrollBar().value()
        self.items = items
        self.by_id = {it[P_ID]: it for it in items}
        self.item_pos = {it[P_ID]: i for i, it in enumerate(items)}
        self.selected &= set(self.by_id)
        # 날짜별 섹션
        secs: list[tuple[str, list[tuple]]] = []
        last_label = None
        for it in items:
            label = fmt_date_label(it[P_TAKEN])
            if label != last_label:
                secs.append((label, []))
                last_label = label
            secs[-1][1].append(it)
        self.sections = secs
        self.lookup = {}
        for si, (_label, arr) in enumerate(secs):
            for ii, it in enumerate(arr):
                self.lookup[it[P_ID]] = (si, ii)
        self._relayout()
        if keep_scroll:
            self.verticalScrollBar().setValue(min(old_scroll, max(0, self.total_h - self.viewport().height())))
        else:
            self.verticalScrollBar().setValue(0)
        self.viewport().update()
        self.selection_changed.emit(len(self.selected))

    def update_photo(self, photo_id: int, **changes):
        """changes: favorite=1, name='...', taken_at=..., live_kind=... 또는 인덱스 키."""
        loc = self.lookup.get(photo_id)
        if not loc:
            return
        si, ii = loc
        label, arr = self.sections[si]
        it = list(arr[ii])
        for k, v in changes.items():
            idx = _FIELD_IDX.get(k) if isinstance(k, str) else int(k)
            if idx is not None:
                it[idx] = v
        t = tuple(it)
        arr[ii] = t
        self.by_id[photo_id] = t
        pos = self.item_pos.get(photo_id)
        if pos is not None:
            self.items[pos] = t
        rect = self._rect_for(si, ii)
        if rect:
            self.viewport().update(rect)

    def remove_ids(self, ids: list[int]):
        gone = set(ids)
        self.selected -= gone
        keep = [it for it in self.items if it[P_ID] not in gone]
        self.set_items(keep, keep_scroll=True)
        self.selection_changed.emit(len(self.selected))

    # ------------------------------------------------------------------ 레이아웃
    def _relayout(self):
        w = max(320, self.viewport().width())
        avail = w - self.pad * 2
        self.cols = max(2, int((avail + self.gap) // (225 + self.gap)))
        self.tile = max(100, (avail - self.gap * (self.cols - 1)) // self.cols)
        self.tile = min(self.tile, 340)
        y = 8
        offs = []
        for _label, arr in self.sections:
            n = len(arr)
            rows = (n + self.cols - 1) // self.cols
            h = self.header_h + rows * self.tile + (rows - 1) * self.gap
            offs.append((y, h, rows))
            y += h + self.section_gap
        self._offsets = offs
        self.total_h = y + 30
        vp = self.viewport().height()
        sb = self.verticalScrollBar()
        sb.setRange(0, max(0, self.total_h - vp))
        sb.setPageStep(max(1, vp))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()
        self.viewport().update()

    def _x_for(self, col: int) -> int:
        total_w = self.cols * self.tile + (self.cols - 1) * self.gap
        x0 = (self.viewport().width() - total_w) // 2
        return x0 + col * (self.tile + self.gap)

    def _content_rect(self, si: int, ii: int) -> QRect | None:
        if si >= len(self._offsets):
            return None
        oy, oh, rows = self._offsets[si]
        n = len(self.sections[si][1])
        row, col = divmod(ii, self.cols)
        if row >= rows:
            return None
        x = self._x_for(col)
        y = oy + self.header_h + row * (self.tile + self.gap)
        return QRect(x, y, self.tile, self.tile)

    def _rect_for(self, si: int, ii: int) -> QRect | None:
        r = self._content_rect(si, ii)
        if not r:
            return None
        r.translate(0, -self.verticalScrollBar().value())
        return r

    def _hit(self, pos: QPoint) -> tuple[int, QRect] | None:
        y = pos.y() + self.verticalScrollBar().value()
        x = pos.x()
        for si, (oy, oh, rows) in enumerate(self._offsets):
            if y < oy or y > oy + oh:
                continue
            arr = self.sections[si][1]
            rel = y - oy - self.header_h
            if rel < 0:
                return None
            row = int(rel // (self.tile + self.gap))
            in_row = rel - row * (self.tile + self.gap)
            if row >= rows or in_row > self.tile:
                return None
            total_w = self.cols * self.tile + (self.cols - 1) * self.gap
            x0 = (self.viewport().width() - total_w) // 2
            if x < x0:
                return None
            col = int((x - x0) // (self.tile + self.gap))
            in_col = (x - x0) - col * (self.tile + self.gap)
            if col >= self.cols or in_col > self.tile:
                return None
            ii = row * self.cols + col
            if ii >= len(arr):
                return None
            r = QRect(x0 + col * (self.tile + self.gap), oy + self.header_h + row * (self.tile + self.gap), self.tile, self.tile)
            r.translate(0, -self.verticalScrollBar().value())
            return arr[ii][P_ID], r
        return None

    # ------------------------------------------------------------------ 페인트
    def paintEvent(self, _e):
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self.viewport().width(), self.viewport().height()
        bg = QLinearGradient(0, 0, 0, h)
        bg.setColorAt(0.0, QColor("#0a0e1a"))
        bg.setColorAt(1.0, QColor(theme.C["BG"]))
        p.fillRect(0, 0, w, h, bg)

        if not self.sections:
            self._paint_empty(p, w, h)
            p.end()
            return

        y0 = self.verticalScrollBar().value()
        y1 = y0 + h
        pad = self.pad
        for si, (label, arr) in enumerate(self.sections):
            oy, oh, rows = self._offsets[si]
            if oy + oh < y0:
                continue
            if oy > y1:
                break
            # ---- 헤더
            hy = oy - y0
            if -40 < hy < h + 10:
                p.setFont(self._f_header)
                p.setPen(QColor("#f4f6fc"))
                fm = QFontMetrics(self._f_header)
                x0 = self._x_for(0)
                base = hy + 26
                p.drawText(x0, base, label)
                tw = fm.horizontalAdvance(label)
                p.setFont(self._f_count)
                p.setPen(QColor(theme.C["MUTED"]))
                p.drawText(x0 + tw + 12, base - 2, f"{len(arr):,}장")
                # 얇은 라인
                line_x = x0 + tw + 12 + QFontMetrics(self._f_count).horizontalAdvance(f"{len(arr):,}장") + 14
                if line_x < w - pad:
                    g = QLinearGradient(line_x, 0, w - pad, 0)
                    g.setColorAt(0.0, QColor(124, 108, 255, 70))
                    g.setColorAt(1.0, QColor(124, 108, 255, 0))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(g))
                    p.drawRoundedRect(QRectF(line_x, base - 8, w - pad - line_x, 1.5), 1, 1)
            # ---- 타일
            for row in range(rows):
                ty = oy + self.header_h + row * (self.tile + self.gap) - y0
                if ty + self.tile < 0:
                    continue
                if ty > h:
                    break
                for col in range(self.cols):
                    ii = row * self.cols + col
                    if ii >= len(arr):
                        break
                    it = arr[ii]
                    tx = self._x_for(col)
                    r = QRect(tx, ty, self.tile, self.tile)
                    self._paint_tile(p, r, it)
        p.end()

    def _paint_empty(self, p: QPainter, w: int, h: int):
        cx, cy = w // 2, int(h * 0.36)
        g = QLinearGradient(cx - 44, cy - 44, cx + 44, cy + 44)
        g.setColorAt(0, QColor(124, 108, 255, 70))
        g.setColorAt(1, QColor(34, 211, 238, 40))
        p.setPen(QPen(QColor(124, 108, 255, 90), 1.2))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPoint(cx, cy), 44, 44)
        p.drawPixmap(cx - 16, cy - 16, icons.pixmap("photos", "#d6d0ff", 32, 1.8))
        p.setFont(self._f_empty)
        p.setPen(QColor("#e8ebf7"))
        p.drawText(QRect(0, cy + 58, w, 26), Qt.AlignmentFlag.AlignHCenter, self._empty_title)
        p.setFont(self._f_empty_sub)
        p.setPen(QColor(theme.C["MUTED"]))
        p.drawText(QRect(0, cy + 88, w, 24), Qt.AlignmentFlag.AlignHCenter, self._empty_sub)

    def _paint_tile(self, p: QPainter, r: QRect, it: tuple):
        pid = it[P_ID]
        radius = 16.0 if self.tile >= 140 else 12.0
        path = QPainterPath()
        path.addRoundedRect(QRectF(r), radius, radius)

        pix = self.cache.get(pid)
        if pix is None or pix.isNull():
            # 플레이스홀더 (그라데이션) + 썸네일 요청
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, QColor("#141b2d"))
            g.setColorAt(1, QColor("#0f1525"))
            p.fillPath(path, QBrush(g))
            p.drawPixmap(r.center().x() - 14, r.center().y() - 14, icons.pixmap("photos", "#2c3856", 28, 1.8))
            self._want.append(pid)
        else:
            p.save()
            p.setClipPath(path)
            # 세로/가로 사진이 정사각형 타일에 찌부러지지 않게 비율 유지 중앙 크롭(cover)
            # 주의: PySide6 drawPixmap 은 대상/소스 타입이 일치해야 함 (QRect+QRectF mixes 불가)
            pw, ph = pix.width(), pix.height()
            if pw > 0 and ph > 0:
                scale = max(r.width() / pw, r.height() / ph)
                cw, ch = r.width() / scale, r.height() / scale
                p.drawPixmap(QRectF(r.x(), r.y(), r.width(), r.height()), pix,
                             QRectF((pw - cw) / 2, (ph - ch) / 2, cw, ch))
            p.restore()

        if self._want:
            want = self._want
            self._want = []
            for qid in dict.fromkeys(want):
                self.thumbs.request(qid)

        selected = pid in self.selected
        hovered = self.hovered == pid

        if hovered and not selected:
            p.save()
            p.setClipPath(path)
            p.fillPath(path, QColor(255, 255, 255, 18))
            p.restore()

        # 즐겨찾기 하트
        if it[P_FAV]:
            hr = QRect(r.right() - 34, r.bottom() - 34, 26, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(7, 10, 18, 150))
            p.drawEllipse(hr)
            p.drawPixmap(hr.x() + 5, hr.y() + 5, icons.pixmap("heart", theme.C["PINK"], 16, 2.2))

        # 라이브 포토 배지
        if it[P_LIVE]:
            bw = 48 if self.tile < 150 else 56
            br = QRect(r.left() + 10, r.bottom() - 30, bw, 21)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(10, 12, 22, 175))
            p.drawRoundedRect(br, 10, 10)
            p.drawPixmap(br.x() + 5, br.y() + 4, icons.pixmap("play", "#c9c1ff", 12, 2.4))
            p.setFont(self._f_count)
            p.setPen(QColor("#e4dfff"))
            p.drawText(br.adjusted(20, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "LIVE")

        # 선택 표시
        if selected:
            p.save()
            p.setClipPath(path)
            p.fillPath(path, QColor(124, 108, 255, 46))
            p.restore()
            pen = QPen(QColor("#9d90ff"), 3)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        if selected or hovered:
            cr = QRect(r.right() - 32, r.top() + 8, 24, 24)
            p.setPen(Qt.PenStyle.NoPen)
            if selected:
                p.setBrush(QColor(theme.C["ACCENT"]))
                p.drawEllipse(cr)
                p.drawPixmap(cr.x() + 5, cr.y() + 5, icons.pixmap("check", "#ffffff", 14, 3.2))
            else:
                p.setBrush(QColor(8, 11, 20, 120))
                p.setPen(QPen(QColor(255, 255, 255, 170), 1.6))
                p.drawEllipse(cr)

    # ------------------------------------------------------------------ 썸네일
    def _on_thumb(self, pid: int, data: bytes):
        pm = QPixmap()
        if not pm.loadFromData(data):
            return
        if pm.width() > 400 or pm.height() > 400:
            pm = pm.scaled(400, 400, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.cache[pid] = pm
        self.cache.move_to_end(pid)
        while len(self.cache) > 320:
            self.cache.popitem(last=False)
        loc = self.lookup.get(pid)
        if loc:
            rect = self._rect_for(*loc)
            if rect and rect.intersects(self.viewport().rect()):
                self.viewport().update(rect)

    # ------------------------------------------------------------------ 이벤트
    def mouseMoveEvent(self, e):
        hit = self._hit(e.position().toPoint())
        pid = hit[0] if hit else None
        if pid != self.hovered:
            old = self.hovered
            self.hovered = pid
            for q in (old, pid):
                loc = self.lookup.get(q) if q is not None else None
                if loc:
                    rect = self._rect_for(*loc)
                    if rect:
                        self.viewport().update(rect.adjusted(-3, -3, 3, 3))
            if pid is not None:
                it = self.by_id.get(pid)
                if it:
                    self.viewport().setToolTip(f"{it[P_NAME]}\n{fmt_date_label(it[P_TAKEN])} · {fmt_size(it[P_SIZE])}")
            else:
                self.viewport().setToolTip("")
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        if self.hovered is not None:
            old = self.hovered
            self.hovered = None
            loc = self.lookup.get(old)
            if loc:
                rect = self._rect_for(*loc)
                if rect:
                    self.viewport().update(rect.adjusted(-3, -3, 3, 3))
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            hit = self._hit(e.position().toPoint())
            if hit:
                pid, rect = hit
                if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                    self._toggle(pid)
                else:
                    self._pressed = (pid, e.position().toPoint())
            else:
                self._pressed = None
        elif e.button() == Qt.MouseButton.RightButton:
            hit = self._hit(e.position().toPoint())
            if hit:
                pid, _rect = hit
                if pid not in self.selected:
                    self.selected = {pid}
                    self.selection_changed.emit(len(self.selected))
                    self.viewport().update()
                self._show_menu(e.globalPosition().toPoint())
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._pressed:
            pid, p0 = self._pressed
            self._pressed = None
            if (e.position().toPoint() - p0).manhattanLength() < 5:
                self._toggle(pid)
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            hit = self._hit(e.position().toPoint())
            if hit:
                self._pressed = None
                self.photo_activated.emit(hit[0])

    def keyPressEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_A:
            self.selected = set(self.by_id)
            self.selection_changed.emit(len(self.selected))
            self.viewport().update()
        elif e.key() == Qt.Key.Key_Escape:
            self.clear_selection()
        else:
            super().keyPressEvent(e)

    def _toggle(self, pid: int):
        if pid in self.selected:
            self.selected.discard(pid)
        else:
            self.selected.add(pid)
        loc = self.lookup.get(pid)
        if loc:
            rect = self._rect_for(*loc)
            if rect:
                self.viewport().update(rect.adjusted(-4, -4, 4, 4))
        self.selection_changed.emit(len(self.selected))

    def _show_menu(self, gpos: QPoint):
        ids = self.selected_ids()
        if not ids:
            return
        m = QMenu(self)
        m.setStyleSheet("QMenu::item { padding: 8px 26px 8px 14px; }")
        a_open = m.addAction("크게 보기")
        a_fav = m.addAction("즐겨찾기 해제" if self.by_id[ids[0]][P_FAV] and len(ids) == 1 else "즐겨찾기 추가")
        a_tag = m.addAction("태그 지정...")
        a_exp = m.addAction("탐색기에서 보기")
        m.addSeparator()
        a_clear = m.addAction("선택 해제")
        act = m.exec(gpos)
        if act == a_open:
            self.photo_activated.emit(ids[0])
        elif act == a_fav:
            for pid in ids:
                self.favorite_toggled.emit(pid)
        elif act == a_tag:
            self.add_tag_requested.emit(ids)
        elif act == a_exp:
            self.open_explorer_requested.emit(ids)
        elif act == a_clear:
            self.clear_selection()

    # ------------------------------------------------------------------ 선택 API
    def selected_ids(self) -> list[int]:
        return [it[P_ID] for it in self.items if it[P_ID] in self.selected]

    def clear_selection(self):
        if self.selected:
            self.selected.clear()
            self.selection_changed.emit(0)
            self.viewport().update()

    def select_all(self):
        self.selected = set(self.by_id)
        self.selection_changed.emit(len(self.selected))
        self.viewport().update()

    def select_recommended(self, ids: list[int]):
        self.selected = set(i for i in ids if i in self.by_id)
        self.selection_changed.emit(len(self.selected))
        self.viewport().update()

    def scroll_to_top(self):
        self.verticalScrollBar().setValue(0)
