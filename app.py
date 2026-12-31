"""PhotoNest - Windows 사진 정리 앱 (Immich 감성 UI, Synology NAS, 중복 정리, 사람/동물 AI, 백업·복구)"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

try:  # QApplication 생성 전에 import 되어야 함 (지도 페이지용)
    from PySide6 import QtWebEngineWidgets  # noqa: F401
except Exception:
    pass

try:  # 지도 팝업 썸네일 스킴: 웹 엔진 초기화 전에 등록해야 한다
    import mapthumb
    mapthumb.register_scheme()
except Exception:
    pass

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter,
                           QRadialGradient)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMainWindow, QPushButton, QProgressBar, QStackedWidget,
                               QVBoxLayout, QWidget)

import backup
import db
import icons
import netpaths
import theme
import update
import version
from ai import AIWorker
from common import Toast, confirm
from pages_backup import BackupPage, DuplicatesPage, MapPage, SettingsPage
from pages_browse import AnimalsPage, PeoplePage, TagsPage
from pages_photos import PhotoFilter, PhotosPage
from scanner import Scanner
from thumbs import ThumbService
from viewer import Viewer

NAV = [
    ("photos", "사진", "photos", "둘러보기"),
    ("favorites", "즐겨찾기", "heart", "둘러보기"),
    ("people", "사람", "people", "둘러보기"),
    ("animals", "동물", "paw", "둘러보기"),
    ("tags", "태그", "tag", "둘러보기"),
    ("duplicates", "중복 정리", "layers", "정리"),
    ("map", "지도", "map-pin", "정리"),
    ("backup", "백업 · 복구", "shield", "안전하게"),
    ("settings", "설정", "settings", "안전하게"),
]

PAGE_TITLES = {
    "people": ("사람", "얼굴을 분석해 인물별로 정리합니다"),
    "animals": ("동물", "사진 속 동물을 종류별로 모아 봅니다"),
    "tags": ("태그", "직접 붙인 태그로 사진을 모아 봅니다"),
    "duplicates": ("중복 정리", "같은 사진은 대표 한 장만 남기고 정리합니다"),
    "map": ("지도", "GPS 위치가 있는 사진을 지도에서 봅니다"),
    "backup": ("백업 & 복구", "카탈로그와 원본 사진을 안전하게 보관합니다"),
    "settings": ("설정", "Synology NAS, 백업, AI 분석을 설정합니다"),
}


def app_icon() -> QIcon:
    """photonest.png 이 있으면 그것을, 없으면 인라인 글리프를 사용한다."""
    for folder in (db.RES_DIR, Path(__file__).resolve().parent):
        p = folder / "photonest.png"
        if p.exists():
            return QIcon(str(p))
    return QIcon(icons.pixmap("camera", "#ffffff", 64, 1.8))


def nav_icon(name: str) -> QIcon:
    ic = QIcon()
    ic.addPixmap(icons.pixmap(name, "#98a2bf", 19, 1.9), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(icons.pixmap(name, "#ffffff", 19, 2.0), QIcon.Mode.Normal, QIcon.State.On)
    return ic


class Backdrop(QWidget):
    """은은한 보라·청록 글로우가 있는 배경"""
    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.C["BG"]))
        g1 = QRadialGradient(w * 0.72, -h * 0.1, w * 0.55)
        g1.setColorAt(0.0, QColor(124, 108, 255, 46))
        g1.setColorAt(0.5, QColor(124, 108, 255, 14))
        g1.setColorAt(1.0, QColor(124, 108, 255, 0))
        p.fillRect(self.rect(), QBrush(g1))
        g2 = QRadialGradient(w * 0.1, h * 1.05, w * 0.45)
        g2.setColorAt(0.0, QColor(34, 211, 238, 26))
        g2.setColorAt(1.0, QColor(34, 211, 238, 0))
        p.fillRect(self.rect(), QBrush(g2))
        g3 = QRadialGradient(w * 1.0, h * 0.9, w * 0.35)
        g3.setColorAt(0.0, QColor(244, 114, 182, 18))
        g3.setColorAt(1.0, QColor(244, 114, 182, 0))
        p.fillRect(self.rect(), QBrush(g3))
        p.end()


class FoldersDialog(QDialog):
    """라이브러리 폴더 관리 — 등록된 폴더 확인·수동 스캔·제거 (원본 파일은 유지, 카탈로그 기록만 삭제)"""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.setWindowTitle("라이브러리 폴더 관리")
        self.setMinimumSize(600, 400)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        note = QLabel("폴더를 제거해도 원본 사진 파일은 삭제되지 않습니다. 카탈로그의 사진 기록·태그·분석 결과만 지워집니다.\n"
                      "[지금 스캔]은 해당 폴더를, [모두 스캔]은 등록된 모든 폴더를 다시 스캔합니다(증분 스캔 — 새로 추가된 파일만 모음).")
        note.setWordWrap(True)
        note.setStyleSheet("color: #8b95b5; font-size: 12px;")
        v.addWidget(note)
        self.list_box = QVBoxLayout()
        self.list_box.setSpacing(8)
        v.addLayout(self.list_box, 1)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_add = QPushButton("라이브러리에 추가")
        btn_add.setObjectName("soft")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.clicked.connect(self._add_folder)
        btn_row.addWidget(btn_add)
        self.btn_scan_all = QPushButton("  모두 스캔")
        self.btn_scan_all.setObjectName("soft")
        self.btn_scan_all.setIcon(icons.icon("rotate-ccw", "#ffffff", 15))
        self.btn_scan_all.setIconSize(QSize(15, 15))
        self.btn_scan_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan_all.setToolTip("등록된 모든 폴더를 다시 스캔합니다")
        self.btn_scan_all.clicked.connect(self._scan_all)
        btn_row.addWidget(self.btn_scan_all)
        btn_row.addStretch(1)
        btn_close = QPushButton("닫기")
        btn_close.setObjectName("ghost")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        v.addLayout(btn_row)
        self.refresh()

    def _clear_list(self):
        while self.list_box.count():
            item = self.list_box.takeAt(0)
            w = item.widget()
            if w is not None:
                # deleteLater 는 이벤트 루프가 처리할 때까지 자식으로 남아 있으므로
                # 즉시 unparent 한다 (테스트의 findChildren 검증 및 메모리 회수 보장)
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def refresh(self):
        self._clear_list()
        roots = db.list_roots(self.win.conn)
        self.btn_scan_all.setEnabled(bool(roots))
        self.btn_scan_all.setToolTip("등록된 모든 폴더를 다시 스캔합니다" if roots
                                     else "스캔할 폴더가 없습니다 — 먼저 [라이브러리에 추가]로 폴더를 등록하세요")
        if not roots:
            lbl = QLabel("등록된 폴더가 없습니다. [라이브러리에 추가]로 사진 폴더를 등록하세요.")
            lbl.setObjectName("muted")
            lbl.setWordWrap(True)
            self.list_box.addWidget(lbl)
            return
        for r in roots:
            self.list_box.addWidget(self._row(r))

    def _row(self, r) -> QFrame:
        rid = r["id"]
        cnt = self.win.conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE root_id=? AND missing=0", (rid,)).fetchone()["c"]
        f = QFrame()
        f.setObjectName("cardSoft")
        h = QHBoxLayout(f)
        h.setContentsMargins(14, 10, 12, 10)
        h.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(3)
        lbl_path = QLabel(r["path"])
        lbl_path.setWordWrap(True)
        lbl_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_path.setStyleSheet("color: #e8ecfa; font-size: 12px; font-weight: 700;")
        col.addWidget(lbl_path)
        lbl_info = QLabel(f"사진 {cnt:,}장")
        lbl_info.setStyleSheet("color: #8b95b5; font-size: 11px;")
        col.addWidget(lbl_info)
        h.addLayout(col, 1)
        b_scan = QPushButton("지금 스캔")
        b_scan.setObjectName("ghost")
        b_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        b_scan.setToolTip("이 폴더를 다시 스캔합니다 (증분 스캔 — 새로 추가된 파일을 모음)")
        b_scan.clicked.connect(lambda _=False, x=rid: self._scan_now([x]))
        h.addWidget(b_scan)
        b_del = QPushButton("제거")
        b_del.setObjectName("ghost")
        b_del.setCursor(Qt.CursorShape.PointingHandCursor)
        b_del.clicked.connect(lambda _=False, x=rid, p=r["path"]: self._remove(x, p))
        h.addWidget(b_del)
        return f

    def _add_folder(self):
        self.hide()
        self.win.add_folder_dialog()
        self.show()
        self.refresh()

    def _remove(self, rid: int, path: str):
        if self.win.remove_library_root(rid, path):
            self.refresh()

    def _scan_now(self, root_ids: list[int] | None):
        """수동 스캔 — 대화상자를 닫아 메인 창의 스캔 배너와 진행 상태가 보이게 한다."""
        self.accept()
        self.win.start_scan(root_ids)

    def _scan_all(self):
        if not db.list_roots(self.win.conn):
            self.win.toast("스캔할 라이브러리 폴더가 없습니다 — 먼저 [라이브러리에 추가]로 폴더를 등록하세요", "warning")
            return
        self._scan_now(None)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PhotoNest v{version.VERSION} — 사진 관리")
        self.resize(1480, 920)
        self.setMinimumSize(1120, 720)
        self.setWindowIcon(app_icon())

        self.conn = db.init_db()
        self.settings = db.load_settings()
        self.thumbs = ThumbService(workers=int(self.settings.get("thumb_workers", 4)))
        self.scanner: Scanner | None = None
        self._scan_pending: list[int] | None = None   # 스캔 중에 추가된 폴더 → 끝나면 이어서 스캔
        self._scan_pending_all = False
        self.scan_root_status: dict[int, dict] = {}
        self._scan_started = 0.0
        self._scan_last_text = ""
        self._closing = False
        self.ai_worker: AIWorker | None = None
        self.ai_running = False
        self.scan_dirty = False
        self.ai_dirty = False
        self.current_key = "photos"
        self._smoke = False                 # 빌드 검증(--smoke-test) 중에는 업데이트 확인 건너뜀
        self._update_worker = None          # 릴리스 확인 워커
        self._update_dl_worker = None       # 업데이트 다운로드 워커

        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(2200)
        self._scan_timer.timeout.connect(self._scan_tick)
        self._scan_clock = QTimer(self)
        self._scan_clock.setInterval(500)
        self._scan_clock.timeout.connect(self._scan_clock_tick)
        self._ai_timer = QTimer(self)
        self._ai_timer.setInterval(3500)
        self._ai_timer.timeout.connect(self._ai_tick)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(320)
        self._search_timer.timeout.connect(self._apply_search)

        root = Backdrop()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ================= 사이드바 =================
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(246)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(16, 18, 16, 16)
        sb.setSpacing(2)

        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(4, 0, 4, 10)
        logo_row.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(40, 40)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #7c6cff, stop:1 #22d3ee); border-radius: 13px;")
        logo.setPixmap(icons.pixmap("camera", "#ffffff", 21, 2.0))
        logo_row.addWidget(logo)
        lcol = QVBoxLayout()
        lcol.setSpacing(0)
        brand = QLabel("PhotoNest")
        brand.setObjectName("brand")
        brand_sub = QLabel(f"v{version.VERSION}  ·  SYNOLOGY READY")
        brand_sub.setObjectName("brandSub")
        lcol.addWidget(brand)
        lcol.addWidget(brand_sub)
        logo_row.addLayout(lcol, 1)
        sb.addLayout(logo_row)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: dict[str, QPushButton] = {}
        self._nav_index: dict[int, str] = {}
        last_group = None
        idx = 0
        for key, text, icon_name, group in NAV:
            if group != last_group:
                lbl = QLabel(group)
                lbl.setObjectName("sideLabel")
                if last_group is None:
                    lbl.setStyleSheet("padding-top: 4px;")
                sb.addWidget(lbl)
                last_group = group
            btn = QPushButton("  " + text)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setFixedHeight(42)
            btn.setIcon(nav_icon(icon_name))
            btn.setIconSize(QSize(19, 19))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(btn, idx)
            self._nav_index[idx] = key
            self.nav_buttons[key] = btn
            sb.addWidget(btn)
            idx += 1
        self.nav_group.idClicked.connect(self._on_nav_clicked)
        sb.addStretch(1)

        # 라이브러리 상태 카드
        side_card = QFrame()
        side_card.setObjectName("sideCard")
        sc = QVBoxLayout(side_card)
        sc.setContentsMargins(14, 12, 14, 12)
        sc.setSpacing(5)
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        cap = QLabel("라이브러리")
        cap.setStyleSheet("color: #7c86a6; font-size: 11px; font-weight: 700; background: transparent;")
        top_row.addWidget(cap)
        top_row.addStretch(1)
        dot = QLabel("●")
        dot.setStyleSheet("color: #34d399; font-size: 9px; background: transparent;")
        top_row.addWidget(dot)
        sc.addLayout(top_row)
        self.lbl_lib_count = QLabel("사진 0장")
        self.lbl_lib_count.setStyleSheet("font-size: 17px; font-weight: 800; color: #ffffff; background: transparent;")
        sc.addWidget(self.lbl_lib_count)
        self.lbl_lib_sub = QLabel("폴더 0개 · 태그 0개")
        self.lbl_lib_sub.setStyleSheet("color: #7c86a6; font-size: 11px; background: transparent;")
        self.lbl_lib_sub.setWordWrap(True)
        sc.addWidget(self.lbl_lib_sub)
        self.scan_bar = QProgressBar()
        self.scan_bar.setTextVisible(False)
        self.scan_bar.hide()
        sc.addWidget(self.scan_bar)
        self.lbl_scan = QLabel("준비됨")
        self.lbl_scan.setStyleSheet("color: #69759a; font-size: 11px; background: transparent;")
        sc.addWidget(self.lbl_scan)
        self.btn_scan_stop_side = QPushButton("  스캔 중지")
        self.btn_scan_stop_side.setObjectName("ghost")
        self.btn_scan_stop_side.setIcon(icons.icon("stop", "#fcd577", 14))
        self.btn_scan_stop_side.setIconSize(QSize(14, 14))
        self.btn_scan_stop_side.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan_stop_side.setToolTip("진행 중인 스캔을 중지합니다")
        self.btn_scan_stop_side.setStyleSheet(
            "QPushButton#ghost { padding: 6px 12px; font-size: 12px; border-radius: 10px; }")
        self.btn_scan_stop_side.clicked.connect(self.stop_scan)
        self.btn_scan_stop_side.hide()
        sc.addWidget(self.btn_scan_stop_side)
        self.btn_folders = QPushButton("  라이브러리 폴더 관리")
        self.btn_folders.setObjectName("ghost")
        self.btn_folders.setIcon(icons.icon("folder", "#cfd6ee", 15))
        self.btn_folders.setIconSize(QSize(15, 15))
        self.btn_folders.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_folders.setToolTip("등록된 사진 폴더를 확인·스캔하거나 제거합니다 (원본 파일은 유지)")
        self.btn_folders.clicked.connect(self.open_folders_dialog)
        sc.addWidget(self.btn_folders)
        sb.addWidget(side_card)
        outer.addWidget(self.sidebar)

        # ================= 오른쪽 영역 =================
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        outer.addWidget(right, 1)

        # ---------- 상단 바 ----------
        topbar = QWidget()
        topbar.setFixedHeight(84)
        tb = QHBoxLayout(topbar)
        tb.setContentsMargins(28, 14, 24, 6)
        tb.setSpacing(16)
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        self.lbl_title = QLabel("사진")
        self.lbl_title.setStyleSheet("font-size: 23px; font-weight: 800; color: #ffffff;")
        self.lbl_subtitle = QLabel("0장의 추억")
        self.lbl_subtitle.setStyleSheet("color: #7c86a6; font-size: 12px;")
        tcol.addWidget(self.lbl_title)
        tcol.addWidget(self.lbl_subtitle)
        tb.addLayout(tcol)
        tb.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("사진 검색 · 네트워크 주소(\\\\NAS\\photo) 입력 후 Enter")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(390)
        self.search.setFixedHeight(42)
        self.search.addAction(icons.icon("search", "#7c86a6", 17), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        self.search.returnPressed.connect(self._on_search_enter)
        tb.addWidget(self.search)
        self.btn_add = QPushButton("폴더 추가")
        self.btn_add.setObjectName("primary")
        self.btn_add.setIcon(icons.icon("plus", "#ffffff", 17))
        self.btn_add.setFixedHeight(42)
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_folder_dialog)
        tb.addWidget(self.btn_add)
        rl.addWidget(topbar)

        # ---------- 스캔 진행 배너 (모든 페이지 위에 표시) ----------
        self.scan_banner = QFrame()
        self.scan_banner.setObjectName("scanBanner")
        bl = QHBoxLayout(self.scan_banner)
        bl.setContentsMargins(28, 8, 24, 8)
        bl.setSpacing(12)
        dot = QLabel("●")
        dot.setStyleSheet("color: #b7acff; font-size: 10px; background: transparent;")
        bl.addWidget(dot)
        self.lbl_scan_banner = QLabel("스캔 준비 중...")
        self.lbl_scan_banner.setStyleSheet("color: #e8ecfa; font-size: 12px; font-weight: 600; background: transparent;")
        bl.addWidget(self.lbl_scan_banner)
        self.scan_banner_bar = QProgressBar()
        self.scan_banner_bar.setTextVisible(False)
        self.scan_banner_bar.setFixedWidth(190)
        self.scan_banner_bar.setFixedHeight(8)
        bl.addWidget(self.scan_banner_bar)
        self.lbl_scan_elapsed = QLabel("0:00")
        self.lbl_scan_elapsed.setStyleSheet("color: #8b95b5; font-size: 11px; background: transparent;")
        self.lbl_scan_elapsed.setMinimumWidth(42)
        bl.addWidget(self.lbl_scan_elapsed)
        self.btn_scan_stop = QPushButton("중지")
        self.btn_scan_stop.setObjectName("ghost")
        self.btn_scan_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan_stop.setFixedHeight(28)
        self.btn_scan_stop.setStyleSheet("QPushButton#ghost { padding: 3px 12px; font-size: 12px; border-radius: 10px; }")
        self.btn_scan_stop.clicked.connect(self.stop_scan)
        bl.addWidget(self.btn_scan_stop)
        self.btn_scan_close = QPushButton()
        self.btn_scan_close.setObjectName("ghost")
        self.btn_scan_close.setIcon(icons.icon("x", "#aab3cf", 13))
        self.btn_scan_close.setIconSize(QSize(13, 13))
        self.btn_scan_close.setFixedSize(28, 28)
        self.btn_scan_close.setToolTip("이 배너만 숨깁니다 — 스캔은 계속 진행되며 상태는 왼쪽 사이드바에서 확인할 수 있습니다")
        self.btn_scan_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan_close.setStyleSheet("QPushButton#ghost { padding: 0px; border-radius: 10px; }")
        self.btn_scan_close.clicked.connect(self._hide_scan_banner)
        bl.addWidget(self.btn_scan_close)
        bl.addStretch(1)
        self.scan_banner.hide()
        rl.addWidget(self.scan_banner)

        # ---------- 페이지 스택 ----------
        self.stack = QStackedWidget()
        rl.addWidget(self.stack, 1)

        self.photos_page = PhotosPage(self, self.thumbs)
        self.people_page = PeoplePage(self, self.thumbs)
        self.animals_page = AnimalsPage(self, self.thumbs)
        self.tags_page = TagsPage(self)
        self.duplicates_page = DuplicatesPage(self, self.thumbs)
        self.map_page = MapPage(self)
        self.backup_page = BackupPage(self)
        self.settings_page = SettingsPage(self)

        for w in (self.photos_page, self.people_page, self.animals_page, self.tags_page,
                  self.duplicates_page, self.map_page, self.backup_page, self.settings_page):
            self.stack.addWidget(w)

        # 페이지 신호 연결
        self.photos_page.open_viewer.connect(self.open_viewer)
        self.photos_page.count_changed.connect(self._on_photo_count)
        self.photos_page.data_changed.connect(self._on_data_changed)
        for p in (self.people_page, self.animals_page):
            p.open_photos.connect(self.open_photos_filtered)
            p.start_ai.connect(self.start_ai)
            p.stop_ai.connect(self.stop_ai)
        self.tags_page.open_photos.connect(self.open_photos_filtered)

        # 뷰어 오버레이
        self.viewer = Viewer(self.conn, self.thumbs, self)
        self.viewer.hide()
        self.viewer.favorite_changed.connect(self.photos_page.on_viewer_favorite)
        self.viewer.tags_changed.connect(self.photos_page.on_viewer_tags)
        self.viewer.closed.connect(self._on_viewer_closed)
        self.thumbs.preview_ready.connect(self.viewer.on_preview)

        self.toast_widget = Toast(self)
        self.refresh_sidebar()
        self.show_page("photos")
        self._startup_scan()
        QTimer.singleShot(1500, self._maybe_auto_update)

    # ================================================================== 내비게이션 / 상단바
    def _set_nav(self, key: str):
        btn = self.nav_buttons.get(key)
        if btn and not btn.isChecked():
            btn.setChecked(True)

    def _on_nav_clicked(self, idx: int):
        key = self._nav_index.get(idx)
        if key:
            self.show_page(key)

    def _clear_search_silent(self):
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)

    def show_page(self, key: str):
        if key in ("photos", "favorites"):
            self._clear_search_silent()
            self.current_key = key
            self._set_nav(key)
            self.stack.setCurrentWidget(self.photos_page)
            self.lbl_title.setText("사진" if key == "photos" else "즐겨찾기")
            self.photos_page.apply_filter(PhotoFilter(fav_only=(key == "favorites")))
            self.refresh_sidebar()
            return
        self._clear_search_silent()
        self.current_key = key
        self._set_nav(key)
        pages = {
            "people": self.people_page, "animals": self.animals_page, "tags": self.tags_page,
            "duplicates": self.duplicates_page, "map": self.map_page,
            "backup": self.backup_page, "settings": self.settings_page,
        }
        page = pages[key]
        title, sub = PAGE_TITLES[key]
        self.lbl_title.setText(title)
        self.lbl_subtitle.setText(sub)
        self.stack.setCurrentWidget(page)
        if key == "people":
            self.people_page.refresh()
        elif key == "animals":
            self.animals_page.refresh()
        elif key == "tags":
            self.tags_page.refresh()
        elif key == "duplicates":
            self.duplicates_page.on_show()
        elif key == "map":
            self.map_page.reload()
        elif key == "backup":
            self.backup_page.refresh()
        elif key == "settings":
            self.settings_page.refresh()

    def open_photos_filtered(self, f: PhotoFilter):
        """사람/동물/태그 페이지에서 필터된 사진 목록으로 이동."""
        self._clear_search_silent()
        self.current_key = "photos"
        self._set_nav("photos")
        self.stack.setCurrentWidget(self.photos_page)
        # 페이지 이름은 필터에 맞게 표시
        title = "사진"
        if f.person_id is not None:
            row = self.conn.execute("SELECT name FROM people WHERE id=?", (f.person_id,)).fetchone()
            title = (row["name"] if row and row["name"] else "인물 " + str(f.person_id))
        elif f.animal:
            title = db.ANIMAL_LABELS.get(f.animal, f.animal)
        elif f.tag:
            title = "#" + f.tag
        self.lbl_title.setText(title)
        self.photos_page.apply_filter(f)

    def _on_photo_count(self, subtitle: str, _count: int):
        if self.current_key in ("photos", "favorites", "photos-filtered"):
            self.lbl_subtitle.setText(subtitle)

    # ================================================================== 검색 / 네트워크 주소 연결
    def _network_context(self) -> tuple[str, list[str]]:
        share = str(self.settings.get("nas_share") or "photo")
        host = str(self.settings.get("nas_host") or "").strip()
        return share, ([host] if host else [])

    def _on_search_enter(self):
        self._apply_search(True)

    def _restore_subtitle(self):
        if self.current_key in ("photos", "favorites"):
            return
        if self.current_key in PAGE_TITLES:
            self.lbl_subtitle.setText(PAGE_TITLES[self.current_key][1])

    def _apply_search(self, from_enter: bool = False):
        text = self.search.text().strip()
        if text:
            share, hosts = self._network_context()
            if from_enter:
                unc = netpaths.parse_network_input(text, share, hosts)
            else:
                unc = netpaths.looks_like_network_input(text, share, hosts)
            if unc:
                if from_enter:
                    self._connect_network_from_search(unc)
                else:
                    # 입력 중에는 검색을 실행하지 않고 Enter 로 연결하도록 안내만 표시한다.
                    self.lbl_subtitle.setText(f"Enter 키를 누르면 네트워크 폴더에 연결합니다 — {unc}")
                return

        if self.current_key in ("photos", "favorites"):
            f = self.photos_page.filter
            if self.current_key == "favorites" and text:
                # 즐겨찾기에서 검색하면 전체 사진 검색으로 전환
                self.current_key = "photos"
                self._set_nav("photos")
                self.lbl_title.setText("사진")
                f = PhotoFilter(query=text)
                self.photos_page.apply_filter(f)
                return
            if f.query == text:
                return
            f.query = text
            self.photos_page.reload(keep_scroll=False)
        elif text:
            self.current_key = "photos"
            self._set_nav("photos")
            self.stack.setCurrentWidget(self.photos_page)
            self.lbl_title.setText("사진")
            self.photos_page.apply_filter(PhotoFilter(query=text))
        else:
            self._restore_subtitle()

    def _connect_network_from_search(self, unc: str):
        """검색창에 입력한 네트워크 주소로 NAS/공유 폴더를 라이브러리에 연결한다."""
        self._search_timer.stop()
        self._clear_search_silent()
        host, share, sub = netpaths.split_unc(unc)
        if host:
            # 다음부터는 짧은 주소(nas/photo)나 설정 화면에서도 바로 쓸 수 있게 저장한다.
            self.settings["nas_host"] = host
            self.settings["nas_share"] = share or (self.settings.get("nas_share") or "photo")
            self.settings["nas_sub"] = sub
            db.save_settings(self.settings)
        self.show_page("photos")
        self.add_library_root(unc)

    # ================================================================== 폴더 / 스캔
    def add_folder_dialog(self):
        d = QFileDialog.getExistingDirectory(self, "사진 폴더 선택 (네트워크 주소는 검색창에 \\\\NAS\\photo 입력 후 Enter)")
        if d:
            self.add_library_root(d)

    def add_library_root(self, path: str, label: str | None = None):
        norm = netpaths.normalize_path(path)
        if not norm:
            self.toast("폴더 경로가 비어 있습니다", "error")
            return None
        prev = self.conn.execute("SELECT id FROM roots WHERE path=? COLLATE NOCASE", (norm,)).fetchone()
        rid = db.add_root(self.conn, norm, label)
        if rid is None:
            self.toast("폴더를 추가하지 못했습니다", "error")
            return None
        self.refresh_sidebar()
        if self.current_key not in ("photos", "favorites"):
            self.show_page("photos")
        head = "등록된 폴더를 다시 스캔합니다" if prev else "라이브러리에 추가했습니다"
        if self.scanner is not None:
            self._queue_scan([rid])
            self.toast(f"{head}: {norm}\n스캔이 진행 중이라 끝나는 대로 이어서 스캔합니다.", "info", ms=4800)
        else:
            self.toast(f"{head}: {norm}\n사진을 스캔합니다...", "info")
            self.start_scan([rid])
        return rid

    def open_folders_dialog(self):
        dlg = FoldersDialog(self, self)
        dlg.exec()

    def remove_library_root(self, rid: int, path: str) -> bool:
        """라이브러리 폴더 제거 — 카탈로그 기록만 삭제하고 원본 파일은 유지한다. 제거되었으면 True."""
        if self.scanner is not None:
            self.toast("스캔이 끝난 뒤에 라이브러리 폴더를 제거할 수 있습니다", "warning")
            return False
        if self.ai_running:
            self.toast("AI 분석이 끝난 뒤에 라이브러리 폴더를 제거할 수 있습니다", "warning")
            return False
        if not confirm(self, "라이브러리 폴더 제거",
                       f"이 폴더를 라이브러리에서 제거할까요?\n\n{path}\n\n원본 사진 파일은 삭제되지 않습니다. 카탈로그의 사진 기록·태그 연결·얼굴/동물 분석 결과만 지워집니다.",
                       "제거", "취소", danger=True):
            return False
        n = db.remove_root(self.conn, rid)
        self.scan_root_status.pop(rid, None)
        self.reload_all()
        self.toast(f"라이브러리에서 제거했습니다 — 사진 기록 {n:,}장 (원본 파일은 유지)", "success", ms=4600)
        return True

    def _startup_scan(self):
        if db.list_roots(self.conn):
            self.start_scan()

    def _has_pending_scan(self) -> bool:
        return bool(self._scan_pending_all or self._scan_pending)

    def _queue_scan(self, root_ids: list[int] | None):
        if root_ids is None:
            self._scan_pending_all = True
            self._scan_pending = None
            return
        if self._scan_pending_all:
            return
        cur = self._scan_pending or []
        for rid in root_ids:
            if rid not in cur:
                cur.append(rid)
        self._scan_pending = cur

    def _drain_scan_queue(self):
        """스캔 중에 추가된 폴더가 있으면 이어서 스캔한다."""
        if self._closing:
            return
        if self._scan_pending_all:
            self._scan_pending_all = False
            self._scan_pending = None
            QTimer.singleShot(0, self.start_scan)
        elif self._scan_pending:
            ids = list(self._scan_pending)
            self._scan_pending = None
            QTimer.singleShot(0, lambda ids=ids: self.start_scan(ids))

    def start_scan(self, root_ids: list[int] | None = None):
        if self._closing:
            return False
        if self.scanner is not None:
            self._queue_scan(root_ids)
            self.toast("스캔이 이미 진행 중입니다 — 끝나면 이어서 스캔합니다", "info")
            return False
        self.scan_dirty = False
        self.scanner = Scanner(root_ids, self)
        self.scanner.progress.connect(self._on_scan_progress)
        self.scanner.scan_changed.connect(self._on_scan_changed)
        self.scanner.finished_scan.connect(self._on_scan_finished)
        self.scanner.failed.connect(self._on_scan_failed)
        self._scan_started = time.time()
        self.btn_scan_stop.setEnabled(True)
        self.btn_scan_stop_side.setEnabled(True)
        self.btn_scan_stop_side.show()
        self.lbl_scan_elapsed.setText("0:00")
        self.lbl_scan.setStyleSheet("color: #b7acff; font-size: 11px; background: transparent;")
        self._update_scan_labels("스캔 준비 중...", "스캔 준비 중...")
        self.scan_bar.setRange(0, 0)
        self.scan_bar.show()
        self.scan_banner_bar.setRange(0, 0)
        self.scan_banner.show()
        self._scan_clock.start()
        self._scan_timer.start()
        self.scanner.start()
        return True

    def stop_scan(self):
        if self.scanner is None:
            return
        self._scan_pending = None
        self._scan_pending_all = False
        self.scanner.stop()
        self.btn_scan_stop.setEnabled(False)
        self.btn_scan_stop_side.setEnabled(False)
        self._update_scan_labels("스캔을 중지하는 중...", "중지하는 중...")

    def _hide_scan_banner(self):
        """상단 스캔 배너만 숨긴다. 스캔은 계속 진행되고 상태는 사이드바에 남는다."""
        self.scan_banner.hide()

    def _update_scan_labels(self, text: str, short: str | None = None):
        self._scan_last_text = text
        fm = QFontMetrics(self.lbl_scan_banner.font())
        self.lbl_scan_banner.setText(fm.elidedText(text, Qt.TextElideMode.ElideMiddle, 420))
        self.lbl_scan_banner.setToolTip(text)
        fm2 = QFontMetrics(self.lbl_scan.font())
        self.lbl_scan.setText(fm2.elidedText(short or text, Qt.TextElideMode.ElideRight, 180))
        self.lbl_scan.setToolTip(text)

    def _scan_clock_tick(self):
        if self.scanner is None:
            self._scan_clock.stop()
            return
        elapsed = max(0, int(time.time() - self._scan_started))
        self.lbl_scan_elapsed.setText(f"{elapsed // 60}:{elapsed % 60:02d}")

    def _on_scan_progress(self, done: int, total: int, current: str):
        if total > 0:
            self.scan_bar.setRange(0, total)
            self.scan_bar.setValue(done)
            self.scan_banner_bar.setRange(0, total)
            self.scan_banner_bar.setValue(done)
            text = f"스캔 중 {done:,}/{total:,} · {current}"
            short = f"스캔 {done:,}/{total:,}"
        else:
            self.scan_bar.setRange(0, 0)
            self.scan_banner_bar.setRange(0, 0)
            text = current
            short = current
        self._update_scan_labels(text, short)

    def _on_scan_changed(self):
        self.scan_dirty = True

    def _scan_tick(self):
        if not self.scan_dirty:
            return
        self.scan_dirty = False
        self.refresh_sidebar()
        if self.current_key in ("photos", "favorites"):
            self.photos_page.reload(keep_scroll=True)
        elif self.current_key == "duplicates":
            pass

    def _on_scan_finished(self, s: dict):
        self._scan_timer.stop()
        self._scan_clock.stop()
        self.scan_dirty = False
        self.scanner = None
        self.scan_bar.hide()
        self.scan_banner.hide()
        self.btn_scan_stop_side.hide()
        errors = list(s.get("errors") or [])
        for info in s.get("roots", []):
            self.scan_root_status[info["id"]] = info

        parts = [f"새 사진 {s.get('added', 0):,}장"]
        if s.get("updated"):
            parts.append(f"변경 {s['updated']:,}장")
        if s.get("missing"):
            parts.append(f"누락 {s['missing']:,}장")
        parts.append(f"{s.get('seconds', 0)}초")
        summary = " · ".join(parts)

        if s.get("stopped"):
            self.lbl_scan.setText("스캔 중지됨")
            self.lbl_scan.setStyleSheet("color: #fcd577; font-size: 11px; background: transparent;")
            self.lbl_scan.setToolTip(self._scan_last_text)
        elif errors:
            self.lbl_scan.setText(f"스캔 오류 · 경로 {len(errors)}개 확인 필요")
            self.lbl_scan.setStyleSheet("color: #ffb86b; font-size: 11px; font-weight: 700; background: transparent;")
            self.lbl_scan.setToolTip("\n".join(errors))
        else:
            self.lbl_scan.setText(f"스캔 완료 · 새 사진 {s.get('added', 0):,}장")
            self.lbl_scan.setStyleSheet("color: #7ff0c6; font-size: 11px; background: transparent;")
            self.lbl_scan.setToolTip(f"마지막 스캔: {summary}")

        self.reload_all()

        if s.get("stopped"):
            self.toast("스캔 중지됨 — " + summary, "warning", ms=4800)
        elif errors:
            all_failed = s.get("total", 0) == 0 and not s.get("added") and not s.get("updated") and not s.get("unchanged")
            extra = "\n" + errors[0] + (f" 외 {len(errors) - 1}건" if len(errors) > 1 else "")
            if all_failed:
                self.toast("스캔 실패 — " + extra.lstrip("\n"), "error", ms=9000)
            else:
                self.toast("스캔 완료(일부 폴더 제외) — " + summary + extra, "warning", ms=8000)
        else:
            self.toast("스캔 완료 — " + summary, "success", ms=4600)
        self._drain_scan_queue()

    def _on_scan_failed(self, msg: str):
        self._scan_timer.stop()
        self._scan_clock.stop()
        self.scanner = None
        self.scan_bar.hide()
        self.scan_banner.hide()
        self.btn_scan_stop_side.hide()
        self.lbl_scan.setText("스캔 실패")
        self.lbl_scan.setStyleSheet("color: #ff9ab0; font-size: 11px; background: transparent;")
        self.lbl_scan.setToolTip(msg)
        self.toast(f"스캔 실패: {msg}", "error", ms=7000)
        self.reload_all()
        self._drain_scan_queue()

    # ================================================================== 새로고침
    def refresh_sidebar(self):
        c = self.conn
        n = c.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"]
        roots = c.execute("SELECT COUNT(*) c FROM roots").fetchone()["c"]
        tags = c.execute("SELECT COUNT(*) c FROM tags").fetchone()["c"]
        favs = c.execute("SELECT COUNT(*) c FROM photos WHERE missing=0 AND favorite=1").fetchone()["c"]
        self.lbl_lib_count.setText(f"사진 {n:,}장")
        self.lbl_lib_sub.setText(f"폴더 {roots}개 · 태그 {tags:,}개 · 즐겨찾기 {favs:,}장")

    def _on_data_changed(self):
        self.refresh_sidebar()

    def reload_all(self):
        """스캔 완료·격리·복구 후 현재 화면과 사이드바를 새로고침."""
        self.refresh_sidebar()
        if self.current_key in ("photos", "favorites"):
            self.photos_page.reload(keep_scroll=True)
        elif self.current_key == "people":
            self.people_page.refresh()
        elif self.current_key == "animals":
            self.animals_page.refresh()
        elif self.current_key == "tags":
            self.tags_page.refresh()
        elif self.current_key == "duplicates":
            self.duplicates_page.groups = None
            self.duplicates_page._dirty = False
            self.duplicates_page.on_show()
        elif self.current_key == "map":
            self.map_page.reload()
        elif self.current_key == "backup":
            self.backup_page.refresh()
        elif self.current_key == "settings":
            self.settings_page.refresh()
        # 다른 페이지들은 다음 방문 시 refresh 됨

    def settings_saved(self):
        if self.current_key == "backup":
            self.backup_page.refresh()

    # ================================================================== 업데이트
    def _maybe_auto_update(self):
        """시작 시 자동 업데이트 확인. 설치형·포터블이고 설정에서 켠 경우에만 수행한다."""
        if self._closing or self._smoke:
            return
        if db.DATA_MODE not in ("installed", "portable"):
            return  # 소스 실행·테스트 환경에서는 네트워크 확인을 건너뛴다
        if not self.settings.get("auto_update_check", True):
            return
        self.check_for_update(manual=False)

    def check_for_update(self, manual: bool = True):
        """GitHub Releases에서 최신 버전을 확인한다. 수동이면 결과 토스트, 새 버전이면 업데이트 제안."""
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        if manual:
            self.settings_page.set_update_status("새 버전을 확인하는 중...")
        w = update.UpdateCheckWorker(self)
        self._update_worker = w
        w.result.connect(lambda info: self._on_update_checked(info, manual))
        w.failed.connect(lambda msg: self._on_update_check_failed(msg, manual))
        w.start()

    def _on_update_checked(self, info, manual: bool):
        self._update_worker = None
        if manual:
            self.settings_page.set_update_status("")
        if info is None:
            if manual:
                self.toast("아직 등록된 릴리스가 없습니다 — 다음 버전부터 알림을 받을 수 있습니다", "info", ms=5000)
            return
        latest = info.get("version", "")
        if not update.is_newer(latest, version.VERSION):
            if manual:
                self.toast(f"현재 최신 버전입니다 (v{version.VERSION})", "success")
            return
        self._offer_update(info, manual)

    def _on_update_check_failed(self, msg: str, manual: bool):
        self._update_worker = None
        if manual:
            self.settings_page.set_update_status("")
            self.toast(f"업데이트 확인에 실패했습니다: {msg}", "error", ms=6500)

    def _offer_update(self, info: dict, manual: bool):
        ver = info.get("version", "?")
        text = f"PhotoNest v{ver} 버전이 있습니다.  (현재 v{version.VERSION})"
        body = (info.get("body") or "").strip()
        if body:
            text += "\n\n" + (body[:400] + "…" if len(body) > 400 else body)
        if not confirm(self, "새 버전", text, "업데이트", "나중"):
            if manual:
                self.toast("업데이트를 나중으로 미뤘습니다", "info")
            return
        self._download_update(info)

    def _download_update(self, info: dict):
        """실행 형태에 맞는 파일을 내려받고 교체를 시작한다."""
        mode = db.DATA_MODE
        asset = update.pick_asset(info, mode)
        if asset is None:
            import webbrowser
            webbrowser.open(update.RELEASES_PAGE)
            self.toast("이 환경에서는 자동 교체가 지원되지 않아 다운로드 페이지를 엽니다", "info", ms=6500)
            return
        ver = info.get("version", "?")
        dest = db.DATA_DIR / "updates" / asset["name"]
        dlg = QDialog(self)
        dlg.setWindowTitle("업데이트 다운로드")
        dlg.setModal(True)
        v = QVBoxLayout(dlg)
        v.setContentsMargins(22, 18, 22, 16)
        v.setSpacing(10)
        lbl = QLabel(f"v{ver} 다운로드 중...")
        lbl.setStyleSheet("color: #e8ecfa; font-size: 13px; font-weight: 700;")
        v.addWidget(lbl)
        bar = QProgressBar()
        bar.setRange(0, 0)  # 전체 크기를 모르면 흐르는 표시로 대신한다
        v.addWidget(bar)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_cancel = QPushButton("취소")
        btn_cancel.setObjectName("ghost")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(btn_cancel)
        v.addLayout(row)

        state = {"ok": None, "err": ""}
        worker = update.UpdateDownloadWorker(asset["url"], dest, dlg)
        self._update_dl_worker = worker

        def on_progress(done: int, total: int):
            if total > 0:
                if bar.maximum() != total:
                    bar.setRange(0, total)
                bar.setValue(done)
                lbl.setText(f"v{ver} 다운로드 중...  {done / 1048576:,.1f} / {total / 1048576:,.1f} MB")
            else:
                lbl.setText(f"v{ver} 다운로드 중...  {done / 1048576:,.1f} MB")

        def on_ok(path: str):
            state["ok"] = path
            dlg.accept()

        def on_fail(msg: str):
            state["err"] = msg
            dlg.accept()

        def cancel():
            worker.cancel()
            btn_cancel.setEnabled(False)
            lbl.setText("다운로드를 취소하는 중...")

        worker.progress.connect(on_progress)
        worker.finished_ok.connect(on_ok)
        worker.failed.connect(on_fail)
        btn_cancel.clicked.connect(cancel)
        dlg.finished.connect(lambda _r=None: worker.wait(3000) if worker.isRunning() else None)
        worker.start()
        dlg.exec()
        self._update_dl_worker = None

        path = state["ok"]
        if not path:
            err = state["err"]
            if err and err != "다운로드를 취소했습니다":
                self.toast(f"업데이트 다운로드 실패: {err}", "error", ms=7000)
            return
        p = Path(path)
        if mode == "installed":
            update.run_installed_update(p)
            self.toast("설치 프로그램을 실행합니다 — 설치가 끝나면 PhotoNest가 다시 켜집니다", "info", ms=5000)
        else:
            update.run_portable_update(p, Path(sys.executable).resolve().parent, os.getpid())
            self.toast("포터블 업데이트를 준비했습니다 — PhotoNest가 다시 켜집니다", "info", ms=5000)
        QTimer.singleShot(800, QApplication.instance().quit)

    # ================================================================== 뷰어
    def open_viewer(self, ids: list[int], index: int):
        self.viewer.setGeometry(self.rect())
        self.viewer.open_ids(ids, index)

    def _on_viewer_closed(self):
        self.refresh_sidebar()
        if self.current_key == "tags" and self.viewer is not None:
            self.tags_page.refresh()

    # ================================================================== AI 분석
    def start_ai(self, reanalyze: bool = False):
        if self.ai_running:
            self.toast("AI 분석이 이미 진행 중입니다", "info")
            return
        if db.photo_count(self.conn) == 0:
            self.toast("먼저 사진 폴더를 추가해 주세요", "warning")
            return
        self.ai_running = True
        self.ai_dirty = False
        self.ai_worker = AIWorker(reanalyze, self)
        self.ai_worker.progress.connect(self._on_ai_progress)
        self.ai_worker.batch_changed.connect(self._on_ai_changed)
        self.ai_worker.status.connect(
            lambda s: self.lbl_scan.setText(s[:40]) if self.scanner is None else None)
        self.ai_worker.finished_ai.connect(self._on_ai_finished)
        self.ai_worker.failed.connect(self._on_ai_failed)
        for p in (self.people_page, self.animals_page):
            p.header.set_running(True)
            p.header.set_progress(0, 1, "모델 준비 중...")
        self._ai_timer.start()
        self.ai_worker.start()
        self.toast("AI 분석을 시작했습니다 — 백그라운드에서 계속 진행됩니다", "info", ms=4200)
        self.settings_page.refresh_ai() if self.current_key == "settings" else None

    def _on_ai_progress(self, done: int, total: int, current: str):
        for p in (self.people_page, self.animals_page):
            p.header.set_running(True)
            p.header.set_progress(done, total, current)
        if self.scanner is None:
            self.lbl_scan.setText(f"AI 분석 {done:,}/{total:,} · {current[:16]}")

    def _on_ai_changed(self):
        self.ai_dirty = True

    def _ai_tick(self):
        if not self.ai_dirty:
            return
        self.ai_dirty = False
        if self.current_key == "people":
            self.people_page.refresh()
        elif self.current_key == "animals":
            self.animals_page.refresh()

    def _on_ai_finished(self, s: dict):
        self._ai_timer.stop()
        self.ai_dirty = False
        self.ai_worker = None
        self.ai_running = False
        for p in (self.people_page, self.animals_page):
            p.header.set_running(False)
        if self.scanner is None:
            self.lbl_scan.setText("AI 분석 완료")
        if self.current_key in ("people", "animals"):
            (self.people_page if self.current_key == "people" else self.animals_page).refresh()
        elif self.current_key == "settings":
            self.settings_page.refresh_ai()
        suffix = " (중지됨)" if s.get("stopped") else ""
        self.toast(f"AI 분석 완료{suffix} — 사진 {s.get('processed', 0):,}장 · 얼굴 {s.get('faces', 0):,}개 · 동물 {s.get('animals', 0):,}개 · {s.get('seconds', 0)}초",
                   "warning" if s.get("stopped") or s.get("errors") else "success", ms=5200)

    def _on_ai_failed(self, msg: str):
        self._ai_timer.stop()
        self.ai_worker = None
        self.ai_running = False
        for p in (self.people_page, self.animals_page):
            p.header.set_running(False)
        if self.scanner is None:
            self.lbl_scan.setText("AI 분석 실패")
        self.toast(f"AI 분석 실패: {msg}", "error", ms=5200)
        if self.current_key == "settings":
            self.settings_page.refresh_ai()

    def stop_ai(self):
        if self.ai_worker is not None:
            self.ai_worker.stop()
            self.toast("AI 분석을 중지하는 중...", "info")

    # ================================================================== 카탈로그 복구
    def restore_catalog_from(self, zip_path: str):
        if self.scanner is not None or self.ai_running:
            self.toast("스캔이나 AI 분석이 끝난 뒤에 복구해 주세요", "warning")
            return
        if self.viewer.isVisible():
            self.viewer.close_viewer()
        try:
            self.conn.commit()
            manifest = backup.restore_catalog(self.conn, zip_path)
            # 복구된 스키마에 누락된 컬럼이 있으면 보정 (구버전 백업 대비)
            cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(photos)")}
            for col, typ in db.MIGRATIONS.items():
                if col not in cols:
                    self.conn.execute(f"ALTER TABLE photos ADD COLUMN {col} {typ}")
            self.conn.commit()
        except Exception as e:  # noqa: BLE001
            self.toast(f"카탈로그 복구 실패: {e}", "error", ms=5200)
            return
        self.settings = db.load_settings()
        self.duplicates_page.groups = None
        self.duplicates_page._dirty = False
        self.duplicates_page.selected.clear()
        self.show_page("photos")
        self.toast(f"카탈로그를 복구했습니다 — 사진 {manifest.get('photos', '?')}장 · 인물 {manifest.get('people', '?')}명. 최신 파일은 [폴더 추가] 후 다시 스캔하세요.",
                   "success", ms=6200)

    # ================================================================== 토스트 / 창 이벤트
    def toast(self, text: str, kind: str = "info", ms: int = 3600):
        self.toast_widget.show_message(text, kind, ms)
        self.toast_widget.reposition()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "viewer") and self.viewer.isVisible():
            self.viewer.setGeometry(self.rect())
        if hasattr(self, "toast_widget"):
            self.toast_widget.reposition()

    def closeEvent(self, e):
        self._closing = True
        self._scan_pending = None
        self._scan_pending_all = False
        try:
            if self.scanner is not None:
                self.scanner.stop()
                self.scanner.wait(2500)
            if self.ai_worker is not None:
                self.ai_worker.stop()
                self.ai_worker.wait(3000)
            w = self.backup_page.worker
            if w is not None:
                w.stop()
                w.wait(2000)
            if self.duplicates_page._worker is not None:
                self.duplicates_page._worker.wait(1500)
            self.viewer._stop_live()
            self.conn.commit()
            self.conn.close()
        except Exception:
            pass
        self.thumbs.shutdown()
        super().closeEvent(e)


def main():
    args = sys.argv[1:]
    if "--version" in args:
        try:
            print(f"{version.APP_NAME} {version.VERSION}")
        except Exception:
            pass
        return

    app = QApplication(sys.argv)
    app.setApplicationName(version.APP_NAME)
    app.setApplicationVersion(version.VERSION)
    app.setOrganizationName("PhotoNest")
    theme.apply_theme(app)
    app.setWindowIcon(app_icon())
    win = MainWindow()
    win._smoke = "--smoke-test" in args   # 스모크 검증 중에는 업데이트 확인을 하지 않는다
    # 레이아웃이 완성된 뒤 한 번 더 크기를 지정해야 지도(WebEngine) 페이지를 열 때
    # 창이 콘텐츠 크기 힌트에 맞춰 임의로 커지는 것을 막을 수 있다.
    win.resize(1480, 920)
    win.show()

    # 빌드 검증용: PhotoNest.exe --smoke-test <출력 폴더>
    if "--smoke-test" in args:
        i = args.index("--smoke-test")
        outdir = Path(args[i + 1]) if len(args) > i + 1 else Path("smoke-out")
        import smoke
        ok = smoke.run(app, win, outdir)
        sys.exit(0 if ok else 1)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
