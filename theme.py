"""PhotoNest - 다크 테마 (Immich 감성 + 글래스모피즘 / 바이브코딩 스타일)"""
from __future__ import annotations

C = {
    "BG": "#070a12",
    "BG_SOFT": "#0a0e18",
    "SIDEBAR": "#0b0f19",
    "SURFACE": "#0f1422",
    "SURFACE_2": "#141a2c",
    "SURFACE_3": "#1b2339",
    "BORDER": "#1a2236",
    "BORDER_STRONG": "#2a3552",
    "TEXT": "#f3f5fb",
    "TEXT_SOFT": "#b8c0d8",
    "MUTED": "#7c86a6",
    "ACCENT": "#7c6cff",
    "ACCENT_HI": "#a195ff",
    "ACCENT_2": "#22d3ee",
    "PINK": "#f472b6",
    "GREEN": "#34d399",
    "AMBER": "#fbbf24",
    "RED": "#fb7185",
    "GRAD": "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #7c6cff, stop:1 #4596ff)",
    "GRAD_SOFT": "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(124,108,255,46), stop:1 rgba(69,150,255,16))",
}

_QSS = """
* { outline: none; }
QWidget { color: @TEXT@; font-family: "Segoe UI", "Malgun Gothic"; font-size: 13px; }
QMainWindow, QDialog, QWidget#root { background: @BG@; }
QToolTip { background: #1b2338; color: #eef1fb; border: 1px solid #2c3856; padding: 6px 10px; border-radius: 8px; }

/* ---------- 사이드바 ---------- */
QFrame#sidebar { background: @SIDEBAR@; border-right: 1px solid #141b2d; }
QLabel#brand { font-size: 18px; font-weight: 800; color: #ffffff; }
QLabel#brandSub { font-size: 10px; color: @MUTED@; font-weight: 600; }
QLabel#sideLabel { color: #5c6684; font-size: 11px; font-weight: 700; padding: 16px 14px 6px 14px; }
QPushButton#nav { text-align: left; padding: 10px 14px; border-radius: 12px; background: transparent;
    color: #98a2bf; font-size: 14px; font-weight: 500; border: 1px solid transparent; }
QPushButton#nav:hover { background: #121a2b; color: #eef1fb; }
QPushButton#nav:checked { background: @GRAD_SOFT@; color: #ffffff; font-weight: 700; border: 1px solid rgba(124,108,255,60); }

/* ---------- 버튼 ---------- */
QPushButton#primary { background: @GRAD@; color: #ffffff; border: none; border-radius: 12px; padding: 10px 18px; font-weight: 700; }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8d7eff, stop:1 #5aa4ff); }
QPushButton#primary:pressed { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #6959ee, stop:1 #3783f2); }
QPushButton#primary:disabled { background: #1c2438; color: #66708f; }
QPushButton#ghost { background: #121828; border: 1px solid #232d45; border-radius: 12px; padding: 9px 16px; color: #d9def1; font-weight: 600; }
QPushButton#ghost:hover { background: #182036; border-color: #36446a; color: #ffffff; }
QPushButton#ghost:pressed { background: #0f1524; }
QPushButton#ghost:disabled { color: #5b6482; background: #0e1320; border-color: #1a2236; }
QPushButton#soft { background: rgba(124,108,255,34); border: 1px solid rgba(124,108,255,80); border-radius: 12px; padding: 9px 16px; color: #cfc6ff; font-weight: 700; }
QPushButton#soft:hover { background: rgba(124,108,255,60); color: #ffffff; }
QPushButton#soft:disabled { color: #6a6f92; background: #121828; border-color: #222a40; }
QPushButton#danger { background: rgba(251,113,133,30); border: 1px solid rgba(251,113,133,90); border-radius: 12px; padding: 9px 16px; color: #ff96a8; font-weight: 700; }
QPushButton#danger:hover { background: rgba(251,113,133,62); color: #ffffff; }
QPushButton#danger:disabled { color: #6c5560; background: #141824; border-color: #262c3e; }
QPushButton#iconBtn { background: transparent; border: none; border-radius: 10px; padding: 7px; }
QPushButton#iconBtn:hover { background: rgba(255,255,255,16); }
QPushButton#iconBtn:pressed { background: rgba(255,255,255,26); }
QPushButton#pill { background: #121828; border: 1px solid #222c44; border-radius: 15px; padding: 6px 13px; color: #c3cbe4; font-weight: 600; font-size: 12px; }
QPushButton#pill:hover { border-color: #3a4a74; color: #ffffff; background: #182036; }
QPushButton#pill:checked { background: rgba(124,108,255,52); border-color: rgba(124,108,255,120); color: #ffffff; }

/* ---------- 입력 ---------- */
QLineEdit#search { background: #0d1220; border: 1px solid #1c2540; border-radius: 15px; padding: 10px 14px; color: @TEXT@; selection-background-color: #4338ca; }
QLineEdit#search:focus { border: 1px solid #6f64ff; background: #0f1526; }
QLineEdit#input, QLineEdit#tagInput { background: #0d1220; border: 1px solid #1e2842; border-radius: 11px; padding: 9px 12px; color: @TEXT@; selection-background-color: #4338ca; }
QLineEdit#input:focus, QLineEdit#tagInput:focus { border-color: #6f64ff; }
QComboBox { background: #0d1220; border: 1px solid #1e2842; border-radius: 11px; padding: 9px 12px; color: @TEXT@; }
QComboBox:focus { border-color: #6f64ff; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView { background: #121a2c; border: 1px solid #26314e; border-radius: 10px; padding: 4px; selection-background-color: #2a2f63; color: @TEXT@; }

/* ---------- 카드 ---------- */
QFrame#card { background: @SURFACE@; border: 1px solid @BORDER@; border-radius: 20px; }
QFrame#cardClick { background: @SURFACE@; border: 1px solid @BORDER@; border-radius: 20px; }
QFrame#cardClick:hover { background: #121a2c; border-color: #35466f; }
QFrame#dupeCard { background: @SURFACE@; border: 1px solid @BORDER@; border-radius: 20px; }
QFrame#dupeItem { background: #0c1120; border: 1px solid #182036; border-radius: 16px; }
QFrame#dupeItem[selected="true"] { background: rgba(124,108,255,22); border: 1px solid #7c6cff; }
QFrame#cardSoft { background: #0c1120; border: 1px solid #182036; border-radius: 16px; }
QFrame#sideCard { background: #0f1524; border: 1px solid #1a2338; border-radius: 16px; }
QFrame#scanBanner { background: #10182b; border-top: 1px solid #1e2942; border-bottom: 1px solid #1e2942; }
QFrame#chip { background: rgba(124,108,255,34); border: 1px solid rgba(124,108,255,80); border-radius: 13px; }
QFrame#chipGray { background: #141b2d; border: 1px solid #232d45; border-radius: 13px; }
QFrame#divider { background: #1a2236; max-height: 1px; min-height: 1px; border: none; }
QLabel#h1 { font-size: 26px; font-weight: 800; color: #ffffff; }
QLabel#h2 { font-size: 18px; font-weight: 800; color: #ffffff; }
QLabel#h3 { font-size: 14px; font-weight: 700; color: #ffffff; }
QLabel#muted { color: @MUTED@; }
QLabel#soft { color: @TEXT_SOFT@; }
QLabel#accent { color: #b3a8ff; font-weight: 700; }
QLabel#badge { background: rgba(52,211,153,30); border: 1px solid rgba(52,211,153,80); border-radius: 10px; color: #7ff0c6; font-size: 11px; font-weight: 700; padding: 3px 9px; }
QLabel#badgeViolet { background: rgba(124,108,255,40); border: 1px solid rgba(124,108,255,95); border-radius: 10px; color: #cfc6ff; font-size: 11px; font-weight: 700; padding: 3px 9px; }
QLabel#badgeAmber { background: rgba(251,191,36,28); border: 1px solid rgba(251,191,36,80); border-radius: 10px; color: #fcd577; font-size: 11px; font-weight: 700; padding: 3px 9px; }

/* ---------- 스크롤 ---------- */
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px 2px 2px 0; }
QScrollBar::handle:vertical { background: rgba(255,255,255,26); border-radius: 4px; min-height: 44px; }
QScrollBar::handle:vertical:hover { background: rgba(255,255,255,64); }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0 2px 2px 2px; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,26); border-radius: 4px; min-width: 44px; }
QScrollBar::handle:horizontal:hover { background: rgba(255,255,255,64); }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------- 진행바 ---------- */
QProgressBar { background: #141b2d; border: none; border-radius: 4px; max-height: 8px; min-height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { border-radius: 4px; background: @GRAD@; }

/* ---------- 메뉴 ---------- */
QMenu { background: #111829; border: 1px solid #26314e; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 8px 22px 8px 14px; border-radius: 7px; color: #dfe4f5; }
QMenu::item:selected { background: #1d2744; color: #ffffff; }
QMenu::separator { height: 1px; background: #222c44; margin: 5px 8px; }

/* ---------- 테이블 ---------- */
QTableWidget { background: transparent; border: none; gridline-color: transparent; color: @TEXT_SOFT@; }
QTableWidget::item { padding: 10px 8px; border-bottom: 1px solid #161e31; }
QTableWidget::item:selected { background: rgba(124,108,255,40); color: #ffffff; }
QHeaderView::section { background: transparent; border: none; border-bottom: 1px solid #1e2740; color: @MUTED@; font-size: 11px; font-weight: 700; padding: 8px; }
QTableCornerButton::section { background: transparent; border: none; }
"""


def stylesheet() -> str:
    s = _QSS
    for k, v in C.items():
        s = s.replace(f"@{k}@", v)
    return s


def apply_theme(app):
    from PySide6.QtGui import QColor, QFont, QPalette
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(C["BG"]))
    pal.setColor(QPalette.ColorRole.Base, QColor(C["SURFACE"]))
    pal.setColor(QPalette.ColorRole.Text, QColor(C["TEXT"]))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(C["TEXT"]))
    pal.setColor(QPalette.ColorRole.Button, QColor(C["SURFACE_2"]))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(C["TEXT"]))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(C["ACCENT"]))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1b2338"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(C["TEXT"]))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(C["MUTED"]))
    app.setPalette(pal)
    f = QFont()
    # 주의: "Segoe UI Variable Display" 를 첫 글꼴로 두면 일부 Qt 6.12 환경에서 모든 글자가 네모(□)로 깨진다.
    f.setFamilies(["Segoe UI", "Malgun Gothic"])
    f.setPointSize(10)
    app.setFont(f)
    app.setStyleSheet(stylesheet())
