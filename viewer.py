"""PhotoNest - 사진 뷰어 (라이트박스): 큰 미리보기, 라이브 포토 재생, 태그/정보/사람/동물"""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QSize, QStringListModel, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPixmap)
from PySide6.QtWidgets import (QCompleter, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget)

import db
import icons
import media
import theme
from thumbs import ThumbService
from timeline import fmt_date_label, fmt_size

try:
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    HAS_MULTIMEDIA = True
except Exception:  # pragma: no cover
    HAS_MULTIMEDIA = False


def fmt_dt(ts: int | None) -> str:
    if not ts:
        return "-"
    tm = time.localtime(ts)
    hh = tm.tm_hour
    ampm = "오전" if hh < 12 else "오후"
    h12 = hh % 12 or 12
    return f"{tm.tm_year}년 {tm.tm_mon}월 {tm.tm_mday}일 ({'월화수목금토일'[tm.tm_wday]}) {ampm} {h12}:{tm.tm_min:02d}"


def _clear_layout(lay):
    while lay.count():
        item = lay.takeAt(0)
        w = item.widget()
        if w is not None:
            w.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


class ImageCanvas(QWidget):
    """이미지를 비율 유지하며 중앙에 그리는 캔버스 (둥근 모서리)"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap: QPixmap | None = None
        self.placeholder = "불러오는 중..."
        self.setMinimumSize(200, 200)

    def set_pixmap(self, pm: QPixmap | None):
        self.pixmap = pm
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        # 배경 글로우
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0.0, QColor("#0b1020"))
        g.setColorAt(0.5, QColor("#080b15"))
        g.setColorAt(1.0, QColor("#0a0e1c"))
        p.fillRect(self.rect(), g)
        if self.pixmap and not self.pixmap.isNull():
            margin = 26
            avail = QRectF(margin, margin, w - margin * 2, h - margin * 2)
            pw, ph = self.pixmap.width(), self.pixmap.height()
            if pw <= 0 or ph <= 0:
                p.end()
                return
            scale = min(avail.width() / pw, avail.height() / ph)
            dw, dh = pw * scale, ph * scale
            x = avail.x() + (avail.width() - dw) / 2
            y = avail.y() + (avail.height() - dh) / 2
            target = QRectF(x, y, dw, dh)
            path = QPainterPath()
            path.addRoundedRect(target, 16, 16)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(target, self.pixmap, QRectF(0, 0, pw, ph))
            p.restore()
            p.setPen(QColor(255, 255, 255, 20))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(target, 16, 16)
        else:
            p.setPen(QColor(theme.C["MUTED"]))
            f = QFont(self.font())
            f.setPointSize(12)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)
        p.end()


class Viewer(QWidget):
    favorite_changed = Signal(int, bool)
    tags_changed = Signal(int, list)
    closed = Signal()
    navigate_photo = Signal(int)   # 현재 보고 있는 사진 변경 알림

    def __init__(self, conn, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.conn = conn
        self.thumbs = thumbs
        self.ids: list[int] = []
        self.pos = 0
        self.photo_id: int | None = None
        self.row = None
        self.token = 0
        self._preview_pm: QPixmap | None = None
        self._all_tags: list[str] = []
        self._live_playing = False
        self._player = None
        self._audio = None
        self._video = None

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("Viewer { background: rgba(4,6,11,238); }")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- 왼쪽: 이미지 영역
        self.stage = QWidget()
        stage_lay = QStackedLayout(self.stage)
        stage_lay.setContentsMargins(0, 0, 0, 0)
        self.canvas = ImageCanvas()
        stage_lay.addWidget(self.canvas)
        self.video_holder = QWidget()
        vh_lay = QVBoxLayout(self.video_holder)
        vh_lay.setContentsMargins(26, 26, 26, 26)
        if HAS_MULTIMEDIA:
            self._video = QVideoWidget()
            self._audio = QAudioOutput()
            self._audio.setVolume(0.6)
            self._player = QMediaPlayer(self)
            self._player.setVideoOutput(self._video)
            self._player.setAudioOutput(self._audio)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            self._player.errorOccurred.connect(self._on_media_error)
            vh_lay.addWidget(self._video)
        self.stage_lay = stage_lay
        root.addWidget(self.stage, 1)

        # 떠 있는 버튼들 (stage 위에 배치)
        self.btn_close = QPushButton(self.stage)
        self.btn_close.setObjectName("iconBtn")
        self.btn_close.setIcon(icons.icon("chevron-left", "#ffffff", 22))
        self.btn_close.setIconSize(QSize(22, 22))
        self.btn_close.setFixedSize(42, 42)
        self.btn_close.setToolTip("닫기 (Esc)")
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setStyleSheet("QPushButton { background: rgba(18,24,42,210); border: 1px solid rgba(255,255,255,26); border-radius: 21px; } QPushButton:hover { background: rgba(40,52,86,235); }")
        self.btn_close.clicked.connect(self.close_viewer)

        self.btn_prev = QPushButton(self.stage)
        self.btn_prev.setObjectName("iconBtn")
        self.btn_prev.setIcon(icons.icon("chevron-left", "#ffffff", 24))
        self.btn_prev.setIconSize(QSize(24, 24))
        self.btn_prev.setFixedSize(44, 44)
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.setStyleSheet("QPushButton { background: rgba(18,24,42,180); border: 1px solid rgba(255,255,255,22); border-radius: 22px; } QPushButton:hover { background: rgba(60,74,120,230); }")
        self.btn_prev.clicked.connect(lambda: self.go(-1))

        self.btn_next = QPushButton(self.stage)
        self.btn_next.setObjectName("iconBtn")
        self.btn_next.setIcon(icons.icon("chevron-right", "#ffffff", 24))
        self.btn_next.setIconSize(QSize(24, 24))
        self.btn_next.setFixedSize(44, 44)
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.setStyleSheet(self.btn_prev.styleSheet())
        self.btn_next.clicked.connect(lambda: self.go(1))

        self.btn_live = QPushButton(self.stage)
        self.btn_live.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_live.setStyleSheet(
            "QPushButton { background: rgba(124,108,255,215); color: white; border: none; border-radius: 17px; padding: 8px 16px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(145,132,255,245); }")
        self.btn_live.clicked.connect(self._toggle_live)
        self.btn_live.hide()

        self.lbl_counter = QLabel(self.stage)
        self.lbl_counter.setStyleSheet("QLabel { background: rgba(10,14,26,170); color: #dfe4f5; border-radius: 13px; padding: 5px 12px; font-weight: 600; font-size: 12px; }")

        # ---------------- 오른쪽: 정보 패널
        self.panel = QFrame()
        self.panel.setFixedWidth(356)
        self.panel.setStyleSheet("QFrame { background: #0b101d; border-left: 1px solid #18213a; }")
        panel_lay = QVBoxLayout(self.panel)
        panel_lay.setContentsMargins(0, 0, 0, 0)
        panel_lay.setSpacing(0)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.inner = QWidget()
        self.inner.setStyleSheet("QWidget { background: transparent; }")
        self.vbox = QVBoxLayout(self.inner)
        self.vbox.setContentsMargins(22, 22, 22, 22)
        self.vbox.setSpacing(12)
        self.scroll.setWidget(self.inner)
        panel_lay.addWidget(self.scroll)
        root.addWidget(self.panel)

        self._build_info_widgets()

    # ------------------------------------------------------------------ 정보 패널 구성 (정적 위젯 + 동적 갱신)
    def _build_info_widgets(self):
        v = self.vbox
        self.lbl_title = QLabel("")
        self.lbl_title.setObjectName("h2")
        self.lbl_title.setWordWrap(True)
        v.addWidget(self.lbl_title)

        self.lbl_date = QLabel("")
        self.lbl_date.setObjectName("muted")
        v.addWidget(self.lbl_date)

        # 칩 행 (즐겨찾기/라이브/해상도)
        chip_row = QHBoxLayout()
        chip_row.setSpacing(6)
        self.lbl_chip_live = QLabel("LIVE PHOTO")
        self.lbl_chip_live.setObjectName("badgeViolet")
        self.lbl_chip_fav = QLabel("즐겨찾기")
        self.lbl_chip_fav.setStyleSheet("QLabel { background: rgba(244,114,182,32); border: 1px solid rgba(244,114,182,90); border-radius: 10px; color: #ffa6d2; font-size: 11px; font-weight: 700; padding: 3px 9px; }")
        self.lbl_chip_raw = QLabel("RAW")
        self.lbl_chip_raw.setObjectName("badgeAmber")
        chip_row.addWidget(self.lbl_chip_live)
        chip_row.addWidget(self.lbl_chip_fav)
        chip_row.addWidget(self.lbl_chip_raw)
        chip_row.addStretch(1)
        v.addLayout(chip_row)

        # 버튼 행
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_fav = QPushButton("즐겨찾기")
        self.btn_fav.setObjectName("ghost")
        self.btn_fav.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fav.clicked.connect(self._toggle_fav)
        self.btn_open = QPushButton("탐색기")
        self.btn_open.setObjectName("ghost")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.setIcon(icons.icon("external", "#cfd6ee", 16))
        self.btn_open.clicked.connect(self._open_explorer)
        btn_row.addWidget(self.btn_fav, 1)
        btn_row.addWidget(self.btn_open, 1)
        v.addLayout(btn_row)

        v.addWidget(self._divider())

        # 사람
        self.lbl_people = QLabel("사람")
        self.lbl_people.setObjectName("h3")
        v.addWidget(self.lbl_people)
        self.people_lay = QHBoxLayout()
        self.people_lay.setSpacing(6)
        self.people_lay.setAlignment(Qt.AlignmentFlag.AlignLeft)
        v.addLayout(self.people_lay)

        # 동물
        self.lbl_animals = QLabel("동물")
        self.lbl_animals.setObjectName("h3")
        v.addWidget(self.lbl_animals)
        self.animals_lay = QHBoxLayout()
        self.animals_lay.setSpacing(6)
        self.animals_lay.setAlignment(Qt.AlignmentFlag.AlignLeft)
        v.addLayout(self.animals_lay)

        v.addWidget(self._divider())

        # 태그
        self.lbl_tags = QLabel("태그")
        self.lbl_tags.setObjectName("h3")
        v.addWidget(self.lbl_tags)
        self.tags_lay = QVBoxLayout()
        self.tags_lay.setSpacing(6)
        v.addLayout(self.tags_lay)
        self.tag_input = QLineEdit()
        self.tag_input.setObjectName("tagInput")
        self.tag_input.setPlaceholderText("태그 입력 후 Enter")
        self.tag_input.returnPressed.connect(self._add_tag)
        self._tag_model = QStringListModel([])
        self.tag_completer = QCompleter(self._tag_model, self)
        self.tag_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.tag_input.setCompleter(self.tag_completer)
        v.addWidget(self.tag_input)

        v.addWidget(self._divider())

        # 정보 표
        self.lbl_info_title = QLabel("정보")
        self.lbl_info_title.setObjectName("h3")
        v.addWidget(self.lbl_info_title)
        self.info_grid = QVBoxLayout()
        self.info_grid.setSpacing(7)
        v.addLayout(self.info_grid)

        v.addStretch(1)

    def _divider(self) -> QFrame:
        f = QFrame()
        f.setObjectName("divider")
        f.setFixedHeight(1)
        f.setStyleSheet("background: #18213a; border: none;")
        return f

    def _info_row(self, key: str, value: str, selectable: bool = False) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        k = QLabel(key)
        k.setFixedWidth(64)
        k.setStyleSheet("color: #6f7a9b; font-size: 12px;")
        k.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        val = QLabel(value)
        val.setWordWrap(True)
        val.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse if selectable else Qt.TextInteractionFlag.NoTextInteraction)
        lay.addWidget(k)
        lay.addWidget(val, 1)
        return w

    # ------------------------------------------------------------------ 열기/닫기
    def open_ids(self, ids: list[int], index: int = 0):
        self.ids = list(ids)
        self.pos = max(0, min(index, len(self.ids) - 1)) if self.ids else 0
        self._stop_live()
        self._load_current()
        self.show()
        self.raise_()
        self.setFocus()

    def close_viewer(self):
        self._stop_live()
        self.token += 1
        self.hide()
        self.closed.emit()

    def go(self, delta: int):
        if not self.ids:
            return
        new = self.pos + delta
        if 0 <= new < len(self.ids):
            self.pos = new
            self._stop_live()
            self._load_current()

    # ------------------------------------------------------------------ 현재 사진 로드
    def _load_current(self):
        if not self.ids:
            return
        self.photo_id = self.ids[self.pos]
        self.row = db.get_photo(self.conn, self.photo_id)
        if not self.row:
            return
        self._preview_pm = None
        self.canvas.set_pixmap(None)
        self.canvas.placeholder = "미리보기 불러오는 중..."
        self.token += 1
        self.thumbs.request_preview(self.photo_id, self.token, 1800)
        self._refresh_panel()
        self._refresh_overlay()
        self.navigate_photo.emit(self.photo_id)

    def on_preview(self, photo_id: int, token: int, data: bytes):
        if token != self.token or photo_id != self.photo_id:
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self._preview_pm = pm
            self.canvas.set_pixmap(pm)

    def _refresh_overlay(self):
        n = len(self.ids)
        self.lbl_counter.setText(f"{self.pos + 1} / {n:,}")
        self.lbl_counter.adjustSize()
        self.btn_prev.setVisible(self.pos > 0)
        self.btn_next.setVisible(self.pos < n - 1)
        live = bool(self.row and self.row["live_kind"])
        self.btn_live.setVisible(live)
        self._position_overlay()

    def _position_overlay(self):
        w, h = self.stage.width(), self.stage.height()
        self.btn_close.move(18, 16)
        self.btn_prev.move(14, (h - 44) // 2)
        self.btn_next.move(w - 58, (h - 44) // 2)
        self.lbl_counter.adjustSize()
        self.lbl_counter.move((w - self.lbl_counter.width()) // 2, 20)
        self.btn_live.adjustSize()
        self.btn_live.move(w - self.btn_live.width() - 18, 16)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._position_overlay()

    # ------------------------------------------------------------------ 정보 패널 갱신
    def _refresh_panel(self):
        r = self.row
        if not r:
            return
        self.lbl_title.setText(r["name"])
        self.lbl_date.setText(fmt_dt(r["taken_at"]) + ("  ·  촬영 시각" if r["taken_src"] == "exif" else "  ·  파일 시각"))
        live = bool(r["live_kind"])
        self.lbl_chip_live.setVisible(live)
        self.lbl_chip_live.setText("LIVE PHOTO" if r["live_kind"] == "paired" else "MOTION PHOTO")
        self.lbl_chip_fav.setVisible(bool(r["favorite"]))
        self.lbl_chip_raw.setVisible(media.is_raw(media.ext_of(r["path"])))
        self.btn_fav.setText("즐겨찾기 해제" if r["favorite"] else "즐겨찾기")
        self.btn_fav.setIcon(icons.icon("heart", theme.C["PINK"] if r["favorite"] else "#cfd6ee", 16))
        self.btn_live.setText("■  라이브 정지" if self._live_playing else "▶  라이브 포토 재생")

        # 사람 / 동물
        ai = db.photo_ai_info(self.conn, self.photo_id)
        _clear_layout(self.people_lay)
        if ai["people"]:
            for pid, name in ai["people"]:
                self.people_lay.addWidget(self._chip(f"{name or f'인물 {pid}'}", "people", "#c9c1ff"))
        elif ai["face_count"]:
            self.people_lay.addWidget(self._chip("이름 없는 인물", "people", "#9aa5c4"))
        else:
            lbl = QLabel("인식된 사람 없음")
            lbl.setStyleSheet("color: #5f6a8a; font-size: 12px;")
            self.people_lay.addWidget(lbl)
        _clear_layout(self.animals_lay)
        if ai["animals"]:
            for label, name, conf in ai["animals"]:
                self.animals_lay.addWidget(self._chip(f"{name} {round((conf or 0) * 100)}%", "paw", "#9fe8c9"))
        else:
            lbl = QLabel("인식된 동물 없음")
            lbl.setStyleSheet("color: #5f6a8a; font-size: 12px;")
            self.animals_lay.addWidget(lbl)

        # 태그
        self._rebuild_tags()
        self._all_tags = [t for t, _c in db.all_tags(self.conn)]
        self._tag_model.setStringList(self._all_tags)

        # 정보 표
        _clear_layout(self.info_grid)
        res = f"{r['width']} × {r['height']}" if r["width"] else "-"
        rows = [
            ("해상도", res),
            ("크기", fmt_size(r["size"])),
            ("형식", (r["ext"] or "").lstrip(".").upper()),
            ("카메라", r["camera"] or "-"),
        ]
        if r["lens"]:
            rows.append(("렌즈", r["lens"]))
        exif_line = " · ".join(x for x in (r["focal"], r["fnum"], r["exposure"], r["iso"]) if x)
        if exif_line:
            rows.append(("촬영", exif_line))
        if r["lat"] is not None and r["lon"] is not None:
            rows.append(("GPS", f"{r['lat']:.6f}, {r['lon']:.6f}"))
        # 긴 경로는 구분자 뒤에 폭 0 공백을 넣어 줄바꿈이 되게 한다
        shown_path = r["path"].replace("\\", "\\\u200b").replace("/", "/\u200b")
        rows.append(("경로", shown_path))
        for k, val in rows:
            self._add_info_row(k, val, selectable=(k == "경로"))
            if k == "경로":
                # 줄바꿈된 마지막 행 위젯에 전체 경로 툴팁
                w = self.info_grid.itemAt(self.info_grid.count() - 1).widget()
                if w is not None:
                    w.setToolTip(r["path"])
                    w.setMinimumHeight(0)

    def _add_info_row(self, k: str, val: str, selectable: bool = False):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        kl = QLabel(k)
        kl.setFixedWidth(56)
        kl.setStyleSheet("color: #6f7a9b; font-size: 12px;")
        kl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        vl = QLabel(val)
        vl.setWordWrap(True)
        vl.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        vl.setMinimumWidth(0)
        vl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if selectable:
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(kl)
        lay.addWidget(vl, 1)
        self.info_grid.addWidget(w)

    def _chip(self, text: str, icon_name: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("chipGray")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(9, 5, 11, 5)
        lay.setSpacing(6)
        ic = QLabel()
        ic.setPixmap(icons.pixmap(icon_name, color, 14, 2.0))
        ic.setStyleSheet("background: transparent; border: none;")
        lbl = QLabel(text)
        lbl.setStyleSheet(f"color: {color}; font-size: 12px; font-weight: 600; background: transparent; border: none;")
        lay.addWidget(ic)
        lay.addWidget(lbl)
        return f

    def _rebuild_tags(self):
        _clear_layout(self.tags_lay)
        tags = db.tags_of(self.conn, self.photo_id)
        if not tags:
            lbl = QLabel("아직 태그가 없습니다")
            lbl.setStyleSheet("color: #5f6a8a; font-size: 12px;")
            self.tags_lay.addWidget(lbl)
            return
        row = QHBoxLayout()
        row.setSpacing(6)
        count = 0
        for t in tags:
            chip = QFrame()
            chip.setObjectName("chip")
            lay = QHBoxLayout(chip)
            lay.setContentsMargins(10, 5, 5, 5)
            lay.setSpacing(4)
            lbl = QLabel("#" + t)
            lbl.setStyleSheet("color: #d9d2ff; font-size: 12px; font-weight: 600; background: transparent; border: none;")
            x = QPushButton("✕")
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.setFixedSize(20, 20)
            x.setToolTip("태그 제거")
            x.setStyleSheet("QPushButton { background: transparent; border: none; color: #a79dff; font-size: 11px; padding: 0; } QPushButton:hover { color: white; }")
            x.clicked.connect(lambda _c=False, name=t: self._remove_tag(name))
            lay.addWidget(lbl)
            lay.addWidget(x)
            row.addWidget(chip)
            count += 1
            if count % 2 == 0:
                self.tags_lay.addLayout(row)
                row = QHBoxLayout()
                row.setSpacing(6)
        row.addStretch(1)
        self.tags_lay.addLayout(row)

    # ------------------------------------------------------------------ 동작
    def _toggle_fav(self):
        if not self.photo_id:
            return
        new = db.toggle_favorite(self.conn, self.photo_id)
        self.row = db.get_photo(self.conn, self.photo_id)
        self._refresh_panel()
        self.favorite_changed.emit(self.photo_id, new)

    def _add_tag(self):
        text = self.tag_input.text().strip()
        if not text or not self.photo_id:
            return
        db.add_tag(self.conn, [self.photo_id], text)
        self.tag_input.clear()
        self._rebuild_tags()
        self.tags_changed.emit(self.photo_id, db.tags_of(self.conn, self.photo_id))

    def _remove_tag(self, name: str):
        if not self.photo_id:
            return
        db.remove_tag(self.conn, self.photo_id, name)
        self._rebuild_tags()
        self.tags_changed.emit(self.photo_id, db.tags_of(self.conn, self.photo_id))

    def _open_explorer(self):
        if self.row and os.path.exists(self.row["path"]):
            try:
                import subprocess
                subprocess.Popen(["explorer", "/select,", os.path.normpath(self.row["path"])])
            except Exception:
                pass

    # ------------------------------------------------------------------ 라이브 포토
    def _live_video_path(self) -> str | None:
        r = self.row
        if not r or not r["live_kind"]:
            return None
        if r["live_kind"] == "paired" and r["live_path"] and os.path.exists(r["live_path"]):
            return r["live_path"]
        if r["live_kind"] == "motion" and r["live_len"]:
            out = db.DATA_DIR / "motion" / f"{self.photo_id}.mp4"
            if not out.exists() or out.stat().st_size != r["live_len"]:
                try:
                    media.extract_motion_video(r["path"], r["live_len"], str(out))
                except Exception:
                    return None
            return str(out)
        return None

    def _toggle_live(self):
        if self._live_playing:
            self._stop_live()
            return
        path = self._live_video_path()
        if not path:
            return
        if not HAS_MULTIMEDIA or self._player is None:
            try:
                os.startfile(path)
            except Exception:
                pass
            return
        self._player.setSource(QUrl.fromLocalFile(path))
        self._live_playing = True
        self.stage_lay.setCurrentWidget(self.video_holder)
        self._player.play()
        self.btn_live.setText("■  라이브 정지")

    def _stop_live(self):
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QUrl())
            except Exception:
                pass
        self._live_playing = False
        try:
            self.stage_lay.setCurrentWidget(self.canvas)
        except Exception:
            pass
        if hasattr(self, "btn_live"):
            self.btn_live.setText("▶  라이브 포토 재생")

    def _on_media_status(self, status):
        try:
            if status == QMediaPlayer.MediaStatus.EndOfMedia:
                self._stop_live()
        except Exception:
            pass

    def _on_media_error(self, *_args):
        # 코덱이 없는 경우(예: HEVC .mov) Windows 기본 플레이어로 대신 열기
        path = self._live_video_path()
        self._stop_live()
        if path:
            try:
                os.startfile(path)
            except Exception:
                pass

    # ------------------------------------------------------------------ 키보드
    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self.close_viewer()
        elif k in (Qt.Key.Key_Left, Qt.Key.Key_PageUp):
            self.go(-1)
        elif k in (Qt.Key.Key_Right, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self.go(1)
        elif k == Qt.Key.Key_F:
            self._toggle_fav()
        else:
            super().keyPressEvent(e)
