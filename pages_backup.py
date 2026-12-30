"""PhotoNest - 중복 정리 / 지도 / 백업·복구 / 설정 페이지"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

import backup
import db
import duplicates
import icons
import media
import netpaths
import theme
import version
from common import ClickableFrame, CoverWidget, FlowGrid, confirm
from pages_photos import PhotoFilter, open_in_explorer
from thumbs import ThumbService
from timeline import fmt_size


def fmt_ts(ts: int | None) -> str:
    if not ts:
        return "-"
    tm = time.localtime(ts)
    return f"{tm.tm_year}.{tm.tm_mon:02d}.{tm.tm_mday:02d} {tm.tm_hour:02d}:{tm.tm_min:02d}"


def card(title: str, desc: str = "", icon_name: str = "info") -> tuple[QFrame, QVBoxLayout, QHBoxLayout]:
    """제목/설명 헤더가 있는 카드 생성 → (frame, body_layout, header_row)"""
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(22, 20, 22, 20)
    v.setSpacing(12)
    head = QHBoxLayout()
    head.setSpacing(12)
    tile = QLabel()
    tile.setFixedSize(42, 42)
    tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tile.setStyleSheet("background: rgba(124,108,255,36); border: 1px solid rgba(124,108,255,80); border-radius: 13px;")
    tile.setPixmap(icons.pixmap(icon_name, "#b7acff", 20, 2.0))
    head.addWidget(tile)
    col = QVBoxLayout()
    col.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("h2")
    col.addWidget(t)
    if desc:
        d = QLabel(desc)
        d.setObjectName("muted")
        d.setWordWrap(True)
        col.addWidget(d)
    head.addLayout(col, 1)
    v.addLayout(head)
    return f, v, head


# ====================================================================== 중복 정리
class DupWorker(QThread):
    status = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, threshold: int, parent=None):
        super().__init__(parent)
        self.threshold = threshold

    def run(self):
        try:
            c = db.connect()
            groups = duplicates.find_duplicate_groups(c, self.threshold, lambda s: self.status.emit(s))
            c.close()
            self.done.emit(groups)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class QuarWorker(QThread):
    prog = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, ids: list[int], parent=None):
        super().__init__(parent)
        self.ids = ids

    def run(self):
        try:
            c = db.connect()
            res = duplicates.quarantine_photos(c, self.ids, lambda n, t: self.prog.emit(n, t))
            c.close()
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class DupItem(QFrame):
    toggled = Signal(int, bool)

    def __init__(self, item: dict, is_best: bool, thumbs: ThumbService, selected: bool, parent=None):
        super().__init__(parent)
        self.photo_id = item["id"]
        self.selected = selected
        self.setObjectName("dupeItem")
        self.setFixedWidth(172)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        self.cover = CoverWidget(thumbs, size=148, radius=14)
        self.cover.set_photo(item["id"])
        self.cover.clicked.connect(self._toggle)
        lay.addWidget(self.cover, 0, Qt.AlignmentFlag.AlignHCenter)

        top = QHBoxLayout()
        top.setSpacing(4)
        if is_best:
            b = QLabel("대표 추천")
            b.setObjectName("badge")
            b.setStyleSheet("QLabel { background: rgba(52,211,153,32); border: 1px solid rgba(52,211,153,90); border-radius: 9px; color: #8df3cd; font-size: 10px; font-weight: 800; padding: 2px 7px; }")
            top.addWidget(b)
        if item.get("live_kind"):
            lv = QLabel("LIVE")
            lv.setStyleSheet("QLabel { background: rgba(124,108,255,50); border-radius: 9px; color: #d3cbff; font-size: 10px; font-weight: 800; padding: 2px 7px; }")
            top.addWidget(lv)
        top.addStretch(1)
        self.lbl_check = QLabel("")
        self.lbl_check.setFixedSize(20, 20)
        self.lbl_check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.lbl_check)
        lay.addLayout(top)

        name = QLabel(item["name"])
        name.setToolTip(item["name"])
        name.setStyleSheet("color: #e3e8f7; font-size: 12px; font-weight: 600;")
        name.setText(name.fontMetrics().elidedText(item["name"], Qt.TextElideMode.ElideMiddle, 146))
        lay.addWidget(name)
        res = f"{item['width']}×{item['height']}" if item.get("width") else "-"
        meta = QLabel(f"{fmt_size(item['size'] or 0)} · {res}")
        meta.setStyleSheet("color: #7c86a6; font-size: 11px;")
        lay.addWidget(meta)
        self._apply_style()

    def _apply_style(self):
        self.setProperty("selected", "true" if self.selected else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        if self.selected:
            self.lbl_check.setStyleSheet("background: #7c6cff; border-radius: 10px; color: white; font-weight: 900; font-size: 12px;")
            self.lbl_check.setText("✓")
        else:
            self.lbl_check.setStyleSheet("background: transparent; border: 1.5px solid #3a4a70; border-radius: 10px;")
            self.lbl_check.setText("")

    def _toggle(self):
        self.selected = not self.selected
        self._apply_style()
        self.toggled.emit(self.photo_id, self.selected)


class DuplicatesPage(QWidget):
    open_viewer = Signal(list, int)

    def __init__(self, win, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.win = win
        self.thumbs = thumbs
        self.groups: list[dict] | None = None
        self.selected: set[int] = set()
        self.summary: dict = {}
        self._worker = None
        self._qworker = None
        self._dirty = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(14)

        hero = QFrame()
        hero.setObjectName("card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 16, 20, 16)
        hl.setSpacing(14)
        tile = QLabel()
        tile.setFixedSize(52, 52)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(251,191,36,190), stop:1 rgba(244,114,182,160)); border-radius: 16px;")
        tile.setPixmap(icons.pixmap("layers", "#ffffff", 24, 2.0))
        hl.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(3)
        t = QLabel("중복 사진 정리")
        t.setObjectName("h2")
        self.sub = QLabel("완전히 같은 사진과 비슷하게 찍힌 사진을 찾아 대표 사진만 남깁니다.")
        self.sub.setObjectName("muted")
        self.sub.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(self.sub)
        hl.addLayout(col, 1)
        self.btn_scan = QPushButton("중복 검사")
        self.btn_scan.setObjectName("primary")
        self.btn_scan.setIcon(icons.icon("sparkles", "#ffffff", 16))
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan.clicked.connect(lambda: self.run_scan())
        hl.addWidget(self.btn_scan)
        lay.addWidget(hero)

        # 요약 + 액션 바
        self.bar = QFrame()
        self.bar.setObjectName("cardSoft")
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(16, 10, 12, 10)
        bl.setSpacing(8)
        self.lbl_sum = QLabel("아직 검사하지 않았습니다")
        self.lbl_sum.setStyleSheet("font-weight: 700; color: #e8ecfa;")
        bl.addWidget(self.lbl_sum)
        bl.addStretch(1)
        self.btn_reco = QPushButton("추천 선택")
        self.btn_reco.setObjectName("ghost")
        self.btn_reco.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reco.clicked.connect(self.select_recommended)
        self.btn_quar = QPushButton("선택 항목 격리")
        self.btn_quar.setObjectName("danger")
        self.btn_quar.setIcon(icons.icon("trash", "#ff96a8", 15))
        self.btn_quar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quar.clicked.connect(self.quarantine_selected)
        self.btn_quar.setEnabled(False)
        self.btn_reco.setEnabled(False)
        bl.addWidget(self.btn_reco)
        bl.addWidget(self.btn_quar)
        self.bar.hide()
        lay.addWidget(self.bar)

        # 진행 바
        self.prog = QFrame()
        self.prog.setObjectName("cardSoft")
        pl = QHBoxLayout(self.prog)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.setSpacing(12)
        self.pbar = QProgressBar()
        self.pbar.setTextVisible(False)
        self.lbl_prog = QLabel("")
        self.lbl_prog.setObjectName("muted")
        pl.addWidget(self.pbar, 1)
        pl.addWidget(self.lbl_prog)
        self.prog.hide()
        lay.addWidget(self.prog)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.vbox = QVBoxLayout(self.body)
        self.vbox.setContentsMargins(0, 0, 4, 24)
        self.vbox.setSpacing(14)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)
        self._show_empty("중복 검사를 시작해 보세요", "라이브러리의 모든 사진을 해시로 비교합니다. 사진 수가 많을수록 시간이 걸리지만, 검사 중에도 다른 작업을 할 수 있습니다.")

    # ------------------------------------------------------------------ 상태 표시
    def _clear_body(self):
        while self.vbox.count():
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def _show_empty(self, title: str, desc: str):
        self._clear_body()
        box = QFrame()
        box.setStyleSheet("background: transparent;")
        v = QVBoxLayout(box)
        v.setSpacing(10)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic = QLabel()
        ic.setFixedSize(84, 84)
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ic.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(124,108,255,60), stop:1 rgba(34,211,238,36)); border: 1px solid rgba(124,108,255,80); border-radius: 42px;")
        ic.setPixmap(icons.pixmap("layers", "#c9c1ff", 36, 1.8))
        t = QLabel(title)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet("font-size: 16px; font-weight: 800; color: #eef1fb; background: transparent;")
        d = QLabel(desc)
        d.setAlignment(Qt.AlignmentFlag.AlignCenter)
        d.setWordWrap(True)
        d.setMaximumWidth(520)
        d.setStyleSheet("color: #7c86a6; font-size: 13px; background: transparent;")
        v.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
        v.addWidget(t)
        v.addWidget(d, 0, Qt.AlignmentFlag.AlignHCenter)
        self.vbox.addSpacing(50)
        self.vbox.addWidget(box)
        self.vbox.addStretch(1)

    def on_show(self):
        if self.groups is None and self._worker is None and not self._dirty:
            self._dirty = True
            QTimer.singleShot(150, self._auto_scan)

    def _auto_scan(self):
        if self.groups is None and self._worker is None and self.win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"] > 0:
            self.run_scan(silent=True)

    def _set_busy(self, busy: bool):
        self.btn_scan.setEnabled(not busy)
        self.btn_reco.setEnabled(not busy and bool(self.groups))
        self.btn_quar.setEnabled(not busy and bool(self.groups) and bool(self.selected))

    # ------------------------------------------------------------------ 검사
    def run_scan(self, silent: bool = False):
        if self._worker is not None:
            return
        self.prog.show()
        self.pbar.setRange(0, 0)
        self.lbl_prog.setText("중복 검사 준비 중...")
        self._set_busy(True)
        threshold = int(self.win.settings.get("dup_threshold", 6))
        w = DupWorker(threshold, self)
        w.status.connect(self.lbl_prog.setText)
        w.done.connect(self._scan_done)
        w.failed.connect(self._scan_failed)
        self._worker = w
        w.start()

    def _scan_done(self, groups: list):
        self._worker = None
        self.prog.hide()
        self.groups = groups
        exact = [g for g in groups if g["kind"] == "exact"]
        similar = [g for g in groups if g["kind"] == "similar"]
        save = sum(g["savings"] for g in groups)
        self.summary = {"exact": len(exact), "similar": len(similar), "savings": save,
                        "files": sum(len(g["ids"]) - 1 for g in groups)}
        self.bar.show()
        self.lbl_sum.setText(f"완전 중복 {len(exact):,}그룹 · 유사 중복 {len(similar):,}그룹 · {self.summary['files']:,}장 정리 시 {fmt_size(save)} 절약")
        self._render_groups()
        self.select_recommended()
        self._set_busy(False)

    def _scan_failed(self, msg: str):
        self._worker = None
        self.prog.hide()
        self._set_busy(False)
        self.win.toast(f"중복 검사 실패: {msg}", "error")
        self._show_empty("중복 검사에 실패했습니다", msg)

    def _render_groups(self):
        self._clear_body()
        groups = self.groups or []
        if not groups:
            self.bar.hide()
            self._show_empty("중복 사진이 없습니다", "라이브러리에 완전히 같거나 비슷한 사진이 없습니다. 깔끔하네요!")
            return
        for gi, g in enumerate(groups):
            box = QFrame()
            box.setObjectName("dupeCard")
            v = QVBoxLayout(box)
            v.setContentsMargins(16, 14, 16, 14)
            v.setSpacing(10)
            head = QHBoxLayout()
            head.setSpacing(8)
            kind = QLabel("완전 중복" if g["kind"] == "exact" else "유사 중복")
            if g["kind"] == "exact":
                kind.setObjectName("badgeViolet")
            else:
                kind.setObjectName("badgeAmber")
            cnt = QLabel(f"{len(g['ids'])}장")
            cnt.setStyleSheet("color: #e6eaf8; font-weight: 700;")
            save = QLabel(f"· {fmt_size(g['savings'])} 절약 가능")
            save.setStyleSheet("color: #7c86a6; font-size: 12px;")
            head.addWidget(kind)
            head.addWidget(cnt)
            head.addWidget(save)
            head.addStretch(1)
            v.addLayout(head)
            row = QHBoxLayout()
            row.setSpacing(10)
            for it in g["items"]:
                item = DupItem(it, it["id"] == g["best"], self.thumbs, it["id"] in self.selected)
                item.toggled.connect(self._on_item_toggle)
                row.addWidget(item)
                it["_group"] = gi
            row.addStretch(1)
            v.addLayout(row)
            self.vbox.addWidget(box)
        self.vbox.addStretch(1)

    def _on_item_toggle(self, pid: int, on: bool):
        if on:
            self.selected.add(pid)
        else:
            self.selected.discard(pid)
        self._update_quar_btn()

    def _update_quar_btn(self):
        n = len(self.selected)
        self.btn_quar.setText(f"선택 항목 격리 ({n:,}장)" if n else "선택 항목 격리")
        self._set_busy(self._worker is not None or self._qworker is not None)

    def select_recommended(self):
        if not self.groups:
            return
        self.selected = set()
        for g in self.groups:
            for it in g["items"]:
                if it["id"] != g["best"]:
                    self.selected.add(it["id"])
        self._render_groups()
        self._update_quar_btn()

    # ------------------------------------------------------------------ 격리
    def quarantine_selected(self):
        if not self.selected or self._qworker is not None:
            return
        ids = sorted(self.selected)
        total_size = 0
        for g in (self.groups or []):
            for it in g["items"]:
                if it["id"] in self.selected:
                    total_size += it["size"] or 0
        ok = confirm(self, "선택 항목 격리",
                     f"{len(ids):,}장({fmt_size(total_size)})을 격리 폴더로 이동할까요?\n\n"
                     f"• 파일은 삭제되지 않고 data\\quarantine 폴더로 이동합니다.\n"
                     f"• 이동 내역은 manifest.json 에 기록되어 되돌릴 수 있습니다.\n"
                     f"• 라이브러리 목록에서도 제외됩니다.",
                     "격리 이동", "취소", danger=True)
        if not ok:
            return
        self.prog.show()
        self.pbar.setRange(0, len(ids))
        self.pbar.setValue(0)
        self.lbl_prog.setText("격리 이동 중...")
        self._set_busy(True)
        w = QuarWorker(ids, self)
        w.prog.connect(lambda n, t: (self.pbar.setValue(n), self.lbl_prog.setText(f"격리 이동 중... {n}/{t}")))
        w.done.connect(self._quarantine_done)
        w.failed.connect(self._quarantine_failed)
        self._qworker = w
        w.start()

    def _quarantine_done(self, res: dict):
        self._qworker = None
        self.prog.hide()
        self.selected.clear()
        self.groups = None
        self._dirty = False
        self.bar.hide()
        self.win.reload_all()
        self.run_scan()
        self.win.toast(f"{res['moved']:,}장을 격리 폴더로 이동했습니다  ({res['dest']})", "success", ms=5200)

    def _quarantine_failed(self, msg: str):
        self._qworker = None
        self.prog.hide()
        self._set_busy(False)
        self.win.toast(f"격리 실패: {msg}", "error")


# ====================================================================== 지도
class MapPage(QWidget):
    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self._view = None
        self._loaded = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 0, 24, 20)
        lay.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 14, 20, 14)
        hl.setSpacing(14)
        tile = QLabel()
        tile.setFixedSize(48, 48)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(34,211,238,170), stop:1 rgba(69,150,255,160)); border-radius: 15px;")
        tile.setPixmap(icons.pixmap("map-pin", "#ffffff", 22, 2.0))
        hl.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel("추억 지도")
        t.setObjectName("h2")
        self.sub = QLabel("GPS 정보가 있는 사진을 지도에 표시합니다.")
        self.sub.setObjectName("muted")
        col.addWidget(t)
        col.addWidget(self.sub)
        hl.addLayout(col, 1)
        self.btn_reload = QPushButton("새로고침")
        self.btn_reload.setObjectName("ghost")
        self.btn_reload.setIcon(icons.icon("rotate-ccw", "#d9def1", 15))
        self.btn_reload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reload.clicked.connect(self.reload)
        hl.addWidget(self.btn_reload)
        lay.addWidget(hero)

        self.holder = QFrame()
        self.holder.setObjectName("card")
        self.holder.setStyleSheet("QFrame#card { border-radius: 20px; background: #0c111d; }")
        hl2 = QVBoxLayout(self.holder)
        hl2.setContentsMargins(2, 2, 2, 2)
        self.msg = QLabel("지도를 불러오는 중...")
        self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg.setStyleSheet("color: #7c86a6; font-size: 13px; padding: 60px;")
        hl2.addWidget(self.msg)
        lay.addWidget(self.holder, 1)

    def sizeHint(self):
        # QWebEngineView 가 붙으면서 페이지의 크기 힌트가 커지면 창 자체가 커지므로 고정한다.
        return QSize(800, 500)

    def _ensure_view(self):
        if self._view is not None:
            return True
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtWebEngineCore import QWebEngineSettings
        except Exception:
            return False
        try:
            self._view = QWebEngineView()
            # 웹뷰의 큰 기본 최소 크기가 창 크기를 밀어내지 않도록 한다
            self._view.setMinimumSize(0, 0)
            self._view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            s = self._view.settings()
            s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
            s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            # 팝업 썸네일(appthumb:// 스킴) 핸들러 설치 — 실패해도 팝업은 정상 동작 (이미지만 생략)
            try:
                import mapthumb
                mapthumb.install_handler(self._view.page().profile())
            except Exception:
                pass
            # 고배율(DPI) 화면에서 QWebEngineView가 처음 붙을 때 Qt 레이아웃이
            # 창 크기를 배율만큼 부풀리는 경우가 있어, 원래 크기로 되돌린다.
            before = self.win.size()

            def _restore():
                cur = self.win.size()
                if cur.width() > before.width() * 1.2 or cur.height() > before.height() * 1.2:
                    self.win.resize(before)

            self.holder.layout().addWidget(self._view)
            QTimer.singleShot(0, _restore)
            QTimer.singleShot(150, _restore)
            QTimer.singleShot(600, _restore)
            return True
        except Exception:
            self._view = None
            return False

    def reload(self):
        rows = self.win.conn.execute(
            "SELECT id, name, taken_at, lat, lon FROM photos WHERE missing=0 AND lat IS NOT NULL AND lon IS NOT NULL "
            "ORDER BY taken_at DESC LIMIT 30000"
        ).fetchall()
        total = self.win.conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE missing=0 AND lat IS NOT NULL AND lon IS NOT NULL"
        ).fetchone()["c"]
        self.sub.setText(f"GPS 정보가 있는 사진 {total:,}장" + (" (지도에는 최근 30,000장 표시)" if total > 30000 else ""))
        if not rows:
            self.msg.setText("GPS 정보가 있는 사진이 없습니다.\n스마트폰으로 찍은 사진은 대부분 위치 정보를 가지고 있습니다.")
            self.msg.show()
            if self._view:
                self._view.hide()
            return
        if not self._ensure_view():
            self.msg.setText("지도 보기(QtWebEngine)를 사용할 수 없습니다.")
            self.msg.show()
            return
        self.msg.hide()
        self._view.show()
        import json
        pts = [{"i": r["id"], "n": r["name"], "t": fmt_ts(r["taken_at"]), "lat": r["lat"], "lon": r["lon"]} for r in rows]
        data = json.dumps(pts, ensure_ascii=False)
        html = MAP_HTML.replace("__POINTS__", data)
        self._view.setHtml(html, QUrl("https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/"))


MAP_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css"/>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet.markercluster@1.5.3/dist/MarkerCluster.css"/>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css"/>
<style>
html,body,#map{height:100%;margin:0;background:#0a0e18;font-family:'Segoe UI','Malgun Gothic',sans-serif;}
.leaflet-container{background:#0a0e18;}
.leaflet-popup-content-wrapper{background:#111829;color:#e8ecfa;border-radius:14px;border:1px solid #2a3757;box-shadow:0 10px 30px rgba(0,0,0,.5);}
.leaflet-popup-tip{background:#111829;}
.leaflet-popup-content{margin:12px 14px;font-size:12px;line-height:1.55;}
.leaflet-popup-content b{color:#fff;font-size:13px;}
.mp-img{display:block;width:230px;height:170px;object-fit:cover;border-radius:9px;margin:0 0 9px;background:#0d1322;}
.leaflet-container a.leaflet-popup-close-button{color:#8b95b5;}
.leaflet-control-attribution{background:rgba(10,14,24,.7)!important;color:#6f7a9b!important;font-size:10px;}
.leaflet-control-attribution a{color:#8fa7ff!important;}
.marker-cluster-small,.marker-cluster-medium,.marker-cluster-large{background:rgba(124,108,255,.25)!important;}
.marker-cluster-small div,.marker-cluster-medium div,.marker-cluster-large div{background:linear-gradient(135deg,#7c6cff,#4596ff)!important;color:#fff!important;font-weight:700;box-shadow:0 4px 14px rgba(124,108,255,.5);}
.pin{width:12px;height:12px;border-radius:50%;background:#8b7dff;border:2px solid #fff;box-shadow:0 0 0 3px rgba(124,108,255,.35),0 3px 8px rgba(0,0,0,.5);}
.badge{position:absolute;z-index:1000;left:16px;top:16px;background:rgba(12,17,30,.86);border:1px solid #253254;border-radius:14px;padding:10px 14px;color:#dfe5f7;font-size:12px;backdrop-filter:blur(8px);}
.badge b{color:#fff;font-size:14px;display:block;margin-bottom:2px;}
</style></head><body>
<div class="badge"><b>사진 지도</b><span id="cnt"></span></div>
<div id="map"></div>
<script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://cdn.jsdelivr.net/npm/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
<script>
const pts = __POINTS__;
document.getElementById('cnt').textContent = pts.length.toLocaleString() + '장의 위치';
const map = L.map('map', {zoomControl:true, attributionControl:true}).setView([36.5, 127.8], 6);
// CARTO 타일은 API 키가 필요해져서, 키 없이 쓸 수 있는 Esri 다크 그레이 지도를 사용
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
  maxZoom: 19, maxNativeZoom: 16,
  attribution: 'Tiles &copy; Esri &mdash; Esri, HERE, Garmin, &copy; OpenStreetMap contributors'
}).addTo(map);
// 라벨(지명) 레이어를 위에 겹쳐 가독성 보강
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {
  maxZoom: 19, maxNativeZoom: 16, opacity: 0.9
}).addTo(map);
const cluster = L.markerClusterGroup({chunkedLoading:true, maxClusterRadius:46, showCoverageOnHover:false, spiderfyOnMaxZoom:true});
const dot = L.divIcon({className:'', html:'<div class="pin"></div>', iconSize:[12,12], iconAnchor:[6,6]});
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
pts.forEach(p => {
  const m = L.marker([p.lat, p.lon], {icon: dot});
  // 팝업 최상단에 썸네일 (appthumb://t/<id> 는 로컬 썸네일 캐시로 응답, 실패 시 이미지만 숨김)
  m.bindPopup('<img class="mp-img" src="appthumb://t/' + p.i + '" onerror="this.remove()">' +
    '<b>' + esc(p.n) + '</b><br>' + esc(p.t) + '<br><span style="color:#8b95b5">' + p.lat.toFixed(5) + ', ' + p.lon.toFixed(5) + '</span>');
  cluster.addLayer(m);
});
map.addLayer(cluster);
if (pts.length) {
  const first = pts[0];
  map.setView([first.lat, first.lon], 11);
}
</script></body></html>"""


# ====================================================================== 백업 & 복구
class BackupPage(QWidget):
    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.worker = None
        self._catalog_busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        body = QWidget()
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(24, 0, 24, 24)
        v.setSpacing(16)

        # ---------- 히어로
        hero = QFrame()
        hero.setObjectName("card")
        hv = QHBoxLayout(hero)
        hv.setContentsMargins(24, 22, 24, 22)
        hv.setSpacing(16)
        tile = QLabel()
        tile.setFixedSize(58, 58)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #7c6cff, stop:1 #22d3ee); border-radius: 18px;")
        tile.setPixmap(icons.pixmap("shield", "#ffffff", 28, 2.0))
        hv.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(4)
        t = QLabel("백업 & 복구")
        t.setStyleSheet("font-size: 22px; font-weight: 800; color: #ffffff;")
        d = QLabel("사진 원본은 NAS로, 태그·즐겨찾기·사람 이름 같은 정리 정보는 카탈로그로 안전하게 보관하세요. 언제든 이전 시점으로 되돌릴 수 있습니다.")
        d.setObjectName("muted")
        d.setWordWrap(True)
        col.addWidget(t)
        col.addWidget(d)
        hv.addLayout(col, 1)
        v.addWidget(hero)

        cols = QHBoxLayout()
        cols.setSpacing(16)

        # ---------- 카탈로그 카드
        c1, v1, _h1 = card("카탈로그 백업", "태그 · 즐겨찾기 · 사람 이름 · AI 분석 결과 · 얼굴 크롭", "database")
        info1 = QFrame()
        info1.setObjectName("cardSoft")
        i1 = QVBoxLayout(info1)
        i1.setContentsMargins(14, 12, 14, 12)
        i1.setSpacing(6)
        self.lbl_cat_dir = QLabel("")
        self.lbl_cat_dir.setWordWrap(True)
        self.lbl_cat_dir.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        self.lbl_cat_last = QLabel("")
        self.lbl_cat_last.setStyleSheet("color: #8b95b5; font-size: 12px;")
        i1.addWidget(self.lbl_cat_dir)
        i1.addWidget(self.lbl_cat_last)
        v1.addWidget(info1)
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        self.btn_cat_backup = QPushButton("지금 백업")
        self.btn_cat_backup.setObjectName("primary")
        self.btn_cat_backup.setIcon(icons.icon("download", "#ffffff", 16))
        self.btn_cat_backup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cat_backup.clicked.connect(self.do_catalog_backup)
        self.btn_cat_restore = QPushButton("백업 파일에서 복구...")
        self.btn_cat_restore.setObjectName("ghost")
        self.btn_cat_restore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cat_restore.clicked.connect(self.pick_restore_file)
        r1.addWidget(self.btn_cat_backup)
        r1.addWidget(self.btn_cat_restore)
        r1.addStretch(1)
        v1.addLayout(r1)
        lbl_recent = QLabel("최근 백업")
        lbl_recent.setStyleSheet("color: #7c86a6; font-size: 12px; font-weight: 700; padding-top: 4px;")
        v1.addWidget(lbl_recent)
        self.cat_list = QVBoxLayout()
        self.cat_list.setSpacing(6)
        v1.addLayout(self.cat_list)
        v1.addStretch(1)

        # ---------- 원본 카드
        c2, v2, _h2 = card("원본 사진 백업 (Synology NAS)", "증분 복사 + SHA-256 검증 · 중단해도 이어서 진행", "server")
        info2 = QFrame()
        info2.setObjectName("cardSoft")
        i2 = QVBoxLayout(info2)
        i2.setContentsMargins(14, 12, 14, 12)
        i2.setSpacing(6)
        self.lbl_orig_dir = QLabel("")
        self.lbl_orig_dir.setWordWrap(True)
        self.lbl_orig_dir.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        self.lbl_orig_state = QLabel("")
        self.lbl_orig_state.setStyleSheet("color: #8b95b5; font-size: 12px;")
        i2.addWidget(self.lbl_orig_dir)
        i2.addWidget(self.lbl_orig_state)
        v2.addWidget(info2)
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        self.btn_orig_backup = QPushButton("NAS로 백업")
        self.btn_orig_backup.setObjectName("primary")
        self.btn_orig_backup.setIcon(icons.icon("upload", "#ffffff", 16))
        self.btn_orig_backup.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_orig_backup.clicked.connect(self.do_originals_backup)
        self.btn_orig_restore = QPushButton("NAS에서 복구...")
        self.btn_orig_restore.setObjectName("ghost")
        self.btn_orig_restore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_orig_restore.clicked.connect(self.do_originals_restore)
        self.btn_orig_cfg = QPushButton("경로 설정")
        self.btn_orig_cfg.setObjectName("ghost")
        self.btn_orig_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_orig_cfg.clicked.connect(lambda: self.win.show_page("settings"))
        r2.addWidget(self.btn_orig_backup)
        r2.addWidget(self.btn_orig_restore)
        r2.addWidget(self.btn_orig_cfg)
        r2.addStretch(1)
        v2.addLayout(r2)

        self.orig_prog_box = QWidget()
        op = QVBoxLayout(self.orig_prog_box)
        op.setContentsMargins(0, 4, 0, 0)
        op.setSpacing(6)
        self.orig_bar = QProgressBar()
        self.orig_bar.setTextVisible(False)
        orow = QHBoxLayout()
        orow.setSpacing(8)
        self.lbl_orig_prog = QLabel("")
        self.lbl_orig_prog.setObjectName("muted")
        self.lbl_orig_prog.setStyleSheet("font-size: 12px;")
        self.btn_orig_stop = QPushButton("중지")
        self.btn_orig_stop.setObjectName("ghost")
        self.btn_orig_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_orig_stop.clicked.connect(self.stop_originals)
        orow.addWidget(self.lbl_orig_prog, 1)
        orow.addWidget(self.btn_orig_stop)
        op.addWidget(self.orig_bar)
        op.addLayout(orow)
        self.orig_prog_box.hide()
        v2.addWidget(self.orig_prog_box)

        note = QLabel("백업 구조:  <백업 경로>\\<라이브러리 번호_이름>\\<원본 상대 경로>\n"
                      "NAS 백업 경로는 설정에서 지정합니다. 예: \\\\NAS이름\\photo\\PhotoNest")
        note.setStyleSheet("color: #69759a; font-size: 12px;")
        note.setWordWrap(True)
        v2.addWidget(note)
        v2.addStretch(1)

        cols.addWidget(c1, 1)
        cols.addWidget(c2, 1)
        v.addLayout(cols)
        v.addStretch(1)

    # ------------------------------------------------------------------ 새로고침
    def refresh(self):
        s = self.win.settings
        cdir = Path(s.get("catalog_backup_dir") or db.BACKUP_DIR)
        self.lbl_cat_dir.setText("백업 위치  " + str(cdir))
        backups = db.list_backups(self.win.conn, "catalog")
        if backups:
            self.lbl_cat_last.setText(f"마지막 백업  {fmt_ts(backups[0]['created_at'])} · {fmt_size(backups[0]['size'])} · {backups[0]['note']}")
        else:
            self.lbl_cat_last.setText("아직 카탈로그 백업이 없습니다")
        while self.cat_list.count():
            item = self.cat_list.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if not backups:
            e = QLabel("카탈로그를 백업하면 여기에 목록이 표시됩니다.")
            e.setStyleSheet("color: #69759a; font-size: 12px; padding: 6px 2px;")
            self.cat_list.addWidget(e)
        for b in backups[:6]:
            exists = os.path.exists(b["path"])
            row = QFrame()
            row.setStyleSheet("QFrame { background: #0c1120; border: 1px solid #182036; border-radius: 12px; }")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 8, 8, 8)
            rl.setSpacing(8)
            col = QVBoxLayout()
            col.setSpacing(1)
            l1 = QLabel(f"{fmt_ts(b['created_at'])}  ·  {fmt_size(b['size'])}")
            l1.setStyleSheet("color: #dfe5f7; font-size: 12px; font-weight: 600; border: none; background: transparent;")
            l2 = QLabel(b["note"] or os.path.basename(b["path"]))
            l2.setStyleSheet("color: #7c86a6; font-size: 11px; border: none; background: transparent;")
            col.addWidget(l1)
            col.addWidget(l2)
            rl.addLayout(col, 1)
            b_open = QPushButton()
            b_open.setObjectName("iconBtn")
            b_open.setIcon(icons.icon("folder", "#aeb8d6", 16))
            b_open.setToolTip("백업 폴더 열기")
            b_open.setCursor(Qt.CursorShape.PointingHandCursor)
            b_open.clicked.connect(lambda _c=False, p=b["path"]: open_in_explorer(p))
            b_res = QPushButton("복구")
            b_res.setObjectName("soft")
            b_res.setCursor(Qt.CursorShape.PointingHandCursor)
            b_res.setEnabled(exists)
            b_res.clicked.connect(lambda _c=False, p=b["path"]: self.restore_from(p))
            rl.addWidget(b_open)
            rl.addWidget(b_res)
            self.cat_list.addWidget(row)

        root = s.get("backup_root") or ""
        if root:
            self.lbl_orig_dir.setText("백업 대상  " + root)
        else:
            self.lbl_orig_dir.setText("백업 대상이 설정되지 않았습니다. [경로 설정]에서 NAS 경로를 입력하세요.")
        lib_total = self.win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"]
        backed = self.win.conn.execute("SELECT COUNT(*) c FROM backup_files b JOIN photos p ON p.id=b.photo_id AND p.missing=0").fetchone()["c"]
        self.lbl_orig_state.setText(f"백업됨 {backed:,}장 / 라이브러리 {lib_total:,}장" + (f"  ·  남은 사진 {lib_total - backed:,}장" if lib_total > backed else "  ·  모두 백업됨"))
        running = self.worker is not None
        self.btn_orig_backup.setEnabled(not running)
        self.btn_orig_restore.setEnabled(not running)
        self.btn_cat_backup.setEnabled(not self._catalog_busy)
        if not running:
            self.orig_prog_box.hide()

    # ------------------------------------------------------------------ 카탈로그 백업/복구
    def do_catalog_backup(self):
        if self._catalog_busy:
            return
        self._catalog_busy = True
        self.btn_cat_backup.setEnabled(False)
        self.btn_cat_backup.setText("백업 중...")
        QTimer.singleShot(50, self._catalog_backup_work)

    def _catalog_backup_work(self):
        try:
            dest = Path(self.win.settings.get("catalog_backup_dir") or db.BACKUP_DIR)
            res = backup.backup_catalog(self.win.conn, dest)
            self.win.toast(f"카탈로그를 백업했습니다  ({res['path']})", "success")
        except Exception as e:  # noqa: BLE001
            self.win.toast(f"카탈로그 백업 실패: {e}", "error")
        finally:
            self._catalog_busy = False
            self.btn_cat_backup.setText("지금 백업")
            self.btn_cat_backup.setEnabled(True)
            self.refresh()

    def pick_restore_file(self):
        start = self.win.settings.get("catalog_backup_dir") or str(db.BACKUP_DIR)
        path, _f = QFileDialog.getOpenFileName(self, "카탈로그 백업 파일 선택", start, "PhotoNest 카탈로그 (*.zip)")
        if path:
            self.restore_from(path)

    def restore_from(self, zip_path: str):
        try:
            manifest = backup.validate_catalog_zip(zip_path)
        except Exception as e:  # noqa: BLE001
            self.win.toast(f"복구할 수 없는 파일입니다: {e}", "error")
            return
        info = manifest or {}
        cur = self.win.conn.execute("SELECT COUNT(*) c FROM photos WHERE missing=0").fetchone()["c"]
        msg = (f"이 백업으로 카탈로그를 되돌릴까요?\n\n"
               f"• 백업 시각: {fmt_ts(info.get('created_at'))}\n"
               f"• 백업 사진 수: {info.get('photos', '?')}장 (현재 {cur:,}장)\n"
               f"• 백업에 없는 최근 추가 사진·태그·즐겨찾기·사람 이름은 되돌려집니다.\n"
               f"• 사진 원본 파일은 건드리지 않습니다.\n"
               f"• 현재 카탈로그는 자동으로 안전 백업됩니다.\n\n"
               f"복구 후에는 사진을 다시 스캔해 최신 파일을 반영할 수 있습니다.")
        if not confirm(self, "카탈로그 복구", msg, "복구", "취소", danger=True):
            return
        self.win.restore_catalog_from(zip_path)

    # ------------------------------------------------------------------ 원본 백업/복구
    def _start_worker(self, mode: str, target: str | None = None):
        if self.worker is not None:
            return
        root = (self.win.settings.get("backup_root") or "").strip()
        if not root:
            self.win.toast("먼저 설정에서 NAS 백업 경로를 지정하세요", "warning")
            self.win.show_page("settings")
            return
        if mode == "backup" and not os.path.isdir(root):
            # 대상 폴더가 없으면 만들어 본다 (NAS가 연결되어 있으면 생성 가능)
            try:
                os.makedirs(root, exist_ok=True)
            except Exception as e:  # noqa: BLE001
                self.win.toast(f"백업 경로에 접근할 수 없습니다: {e}", "error")
                return
        w = backup.OriginalsWorker(mode, root, target, self)
        w.progress.connect(self._on_orig_progress)
        w.finished_job.connect(self._on_orig_done)
        w.failed.connect(self._on_orig_failed)
        self.worker = w
        self.orig_prog_box.show()
        self.orig_bar.setRange(0, 0)
        self.lbl_orig_prog.setText("준비 중...")
        self.refresh()
        w.start()

    def do_originals_backup(self):
        self._start_worker("backup")

    def do_originals_restore(self):
        root = (self.win.settings.get("backup_root") or "").strip()
        if not root:
            self.win.toast("먼저 설정에서 NAS 백업 경로를 지정하세요", "warning")
            return
        cnt = self.win.conn.execute("SELECT COUNT(*) c FROM backup_files").fetchone()["c"]
        if cnt == 0:
            self.win.toast("NAS에 백업된 원본 기록이 없습니다", "info")
            return
        dst = QFileDialog.getExistingDirectory(self, "원본 사진을 복구할 폴더 선택 (예: D:\\사진복구)")
        if not dst:
            return
        msg = (f"NAS 백업본 {cnt:,}장을 아래 폴더로 복구할까요?\n\n{dst}\n\n"
               f"• 이미 같은 크기의 파일이 있으면 건너뜁니다.\n"
               f"• 각 파일은 SHA-256으로 검증합니다.\n"
               f"• 복구가 끝난 뒤 [폴더 추가]로 라이브러리에 연결할 수 있습니다.")
        if confirm(self, "원본 사진 복구", msg, "복구 시작", "취소"):
            self._start_worker("restore", dst)

    def stop_originals(self):
        if self.worker is not None:
            self.worker.stop()
            self.lbl_orig_prog.setText("중지하는 중...")

    def _on_orig_progress(self, done: int, total: int, name: str):
        if total > 0:
            self.orig_bar.setRange(0, total)
            self.orig_bar.setValue(done)
        pct = int(done * 100 / max(1, total))
        verb = "백업 중" if self.worker and self.worker.mode == "backup" else "복구 중"
        self.lbl_orig_prog.setText(f"{verb}  {done:,} / {total:,} ({pct}%)  {name}")

    def _on_orig_done(self, res: dict):
        self.worker = None
        self.orig_prog_box.hide()
        if res["mode"] == "backup":
            text = f"백업 완료: 새로 {res['copied']:,}장 복사 · 건너뜀 {res['skipped']:,}장 · 오류 {res['errors']:,}건 · {fmt_size(res['bytes'])}"
        else:
            text = f"복구 완료: {res['copied']:,}장 복구 · 건너뜀 {res['skipped']:,}장 · 오류 {res['errors']:,}건 · {fmt_size(res['bytes'])}"
        if res.get("stopped"):
            text = "중지됨 — " + text
        self.win.toast(text, "warning" if res["errors"] else "success", ms=6000)
        self.refresh()

    def _on_orig_failed(self, msg: str):
        self.worker = None
        self.orig_prog_box.hide()
        self.win.toast(f"작업 실패: {msg}", "error")
        self.refresh()


# ====================================================================== 설정
class SettingsPage(QWidget):
    # 내보내기·불러오기 대상 설정 키 (기본 설정 + NAS 하위 폴더)
    SETTINGS_KEYS = tuple(db.DEFAULT_SETTINGS.keys()) + ("nas_sub",)

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        body = QWidget()
        scroll.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(24, 0, 24, 24)
        v.setSpacing(16)

        # ---------- Synology NAS
        c, cv, _ = card("Synology NAS", "SMB 공유 폴더를 라이브러리로 연결합니다. Windows에 저장된 NAS 계정(자격 증명)을 사용합니다. NAS 주소 칸에 \\\\NAS\\photo\\2024 같은 전체 경로를 붙여넣어도 됩니다.", "server")
        row = QHBoxLayout()
        row.setSpacing(10)
        self.ed_host = QLineEdit()
        self.ed_host.setObjectName("input")
        self.ed_host.setPlaceholderText("NAS 주소  예: 192.168.0.10, nas.local, \\\\NAS\\photo")
        self.ed_share = QLineEdit()
        self.ed_share.setObjectName("input")
        self.ed_share.setPlaceholderText("공유 폴더  예: photo")
        self.ed_sub = QLineEdit()
        self.ed_sub.setObjectName("input")
        self.ed_sub.setPlaceholderText("하위 폴더 (선택)  예: Photos")
        row.addWidget(self.ed_host, 3)
        row.addWidget(self.ed_share, 2)
        row.addWidget(self.ed_sub, 2)
        cv.addLayout(row)
        self.lbl_unc = QLabel("")
        self.lbl_unc.setStyleSheet("color: #b7acff; font-size: 12px; font-weight: 600;")
        cv.addWidget(self.lbl_unc)
        nr = QHBoxLayout()
        nr.setSpacing(8)
        self.btn_nas_test = QPushButton("연결 테스트")
        self.btn_nas_test.setObjectName("ghost")
        self.btn_nas_test.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nas_test.clicked.connect(self.test_nas)
        self.btn_nas_add = QPushButton("라이브러리에 추가")
        self.btn_nas_add.setObjectName("soft")
        self.btn_nas_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nas_add.clicked.connect(self.add_nas_root)
        nr.addWidget(self.btn_nas_test)
        nr.addWidget(self.btn_nas_add)
        nr.addStretch(1)
        cv.addLayout(nr)
        self.lbl_nas_status = QLabel("")
        self.lbl_nas_status.setWordWrap(True)
        self.lbl_nas_status.setStyleSheet("color: #8b95b5; font-size: 12px;")
        cv.addWidget(self.lbl_nas_status)
        v.addWidget(c)

        # ---------- 라이브러리 폴더(스캔 상태)
        c_roots, cv_roots, _ = card("라이브러리 폴더", "등록된 사진 폴더와 마지막 스캔 결과입니다. NAS 폴더에 접근하지 못하면 여기에 원인과 함께 표시되며, [지금 스캔]으로 다시 확인할 수 있습니다.", "photos")
        self.roots_box = QVBoxLayout()
        self.roots_box.setSpacing(8)
        cv_roots.addLayout(self.roots_box)
        v.addWidget(c_roots)

        # ---------- 백업 경로
        c2, cv2, _ = card("백업 경로", "카탈로그(zip)와 원본 사진 백업 위치입니다. NAS 경로는 \\\\NAS이름\\공유폴더\\하위폴더 형식으로 입력하세요.", "archive")
        g = QHBoxLayout()
        g.setSpacing(8)
        lbl1 = QLabel("카탈로그 백업 위치")
        lbl1.setFixedWidth(150)
        lbl1.setStyleSheet("color: #aab3cf;")
        self.ed_cat_dir = QLineEdit()
        self.ed_cat_dir.setObjectName("input")
        self.ed_cat_dir.setPlaceholderText(str(db.BACKUP_DIR) + "  (비우면 기본값)")
        b1 = QPushButton("찾아보기")
        b1.setObjectName("ghost")
        b1.setCursor(Qt.CursorShape.PointingHandCursor)
        b1.clicked.connect(self._browse_cat_dir)
        g.addWidget(lbl1)
        g.addWidget(self.ed_cat_dir, 1)
        g.addWidget(b1)
        cv2.addLayout(g)
        g2 = QHBoxLayout()
        g2.setSpacing(8)
        lbl2 = QLabel("NAS 원본 백업 경로")
        lbl2.setFixedWidth(150)
        lbl2.setStyleSheet("color: #aab3cf;")
        self.ed_backup_root = QLineEdit()
        self.ed_backup_root.setObjectName("input")
        self.ed_backup_root.setPlaceholderText("\\\\NAS이름\\photo\\PhotoNest")
        b2 = QPushButton("찾아보기")
        b2.setObjectName("ghost")
        b2.setCursor(Qt.CursorShape.PointingHandCursor)
        b2.clicked.connect(self._browse_backup_root)
        g2.addWidget(lbl2)
        g2.addWidget(self.ed_backup_root, 1)
        g2.addWidget(b2)
        cv2.addLayout(g2)
        v.addWidget(c2)

        # ---------- 중복 검사
        c3, cv3, _ = card("중복 검사 민감도", "비슷한 사진을 어느 정도까지 중복으로 볼지 정합니다. 너무 넓게 설정하면 다른 사진이 섞일 수 있습니다.", "layers")
        r3 = QHBoxLayout()
        self.cmb_dup = QComboBox()
        self.cmb_dup.addItem("엄격 — 거의 동일한 구도만 (해밍 3)", 3)
        self.cmb_dup.addItem("보통 — 연사·보정본 포함 (해밍 6, 권장)", 6)
        self.cmb_dup.addItem("넓게 — 비슷한 구도까지 (해밍 10)", 10)
        self.cmb_dup.addItem("해시만 비교 안 함 (해밍 0)", 0)
        r3.addWidget(self.cmb_dup, 1)
        cv3.addLayout(r3)
        v.addWidget(c3)

        # ---------- AI
        c4, cv4, _ = card("AI 분석 (사람 · 동물)", "얼굴 검출·인물 묶기와 동물 인식은 모두 이 PC에서 처리되며 사진이 외부로 전송되지 않습니다.", "sparkles")
        self.lbl_ai = QLabel("")
        self.lbl_ai.setStyleSheet("color: #cfd6ee; font-size: 13px;")
        self.lbl_ai.setWordWrap(True)
        cv4.addWidget(self.lbl_ai)
        r4 = QHBoxLayout()
        r4.setSpacing(8)
        self.btn_ai_start = QPushButton("분석 시작 / 계속")
        self.btn_ai_start.setObjectName("soft")
        self.btn_ai_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_start.clicked.connect(self.win.start_ai)
        self.btn_ai_reset = QPushButton("분석 결과 초기화")
        self.btn_ai_reset.setObjectName("ghost")
        self.btn_ai_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_reset.clicked.connect(self._reset_ai)
        r4.addWidget(self.btn_ai_start)
        r4.addWidget(self.btn_ai_reset)
        r4.addStretch(1)
        cv4.addLayout(r4)
        v.addWidget(c4)

        # ---------- 업데이트
        c_up, cv_up, _ = card("업데이트", "GitHub에서 새 버전을 확인합니다. 설치형·포터블 모두 새 버전을 내려받아 자동으로 교체할 수 있습니다.", "download")
        self.chk_auto_update = QCheckBox("프로그램 시작 시 자동으로 새 버전 확인")
        self.chk_auto_update.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        self.chk_auto_update.setCursor(Qt.CursorShape.PointingHandCursor)
        cv_up.addWidget(self.chk_auto_update)
        r_up = QHBoxLayout()
        r_up.setSpacing(8)
        self.btn_update_check = QPushButton("지금 확인")
        self.btn_update_check.setObjectName("ghost")
        self.btn_update_check.setIcon(icons.icon("rotate-ccw", "#c8d0ea", 15))
        self.btn_update_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update_check.clicked.connect(lambda: self.win.check_for_update(manual=True))
        r_up.addWidget(self.btn_update_check)
        self.lbl_update_status = QLabel("")
        self.lbl_update_status.setStyleSheet("color: #8b95b5; font-size: 12px;")
        r_up.addWidget(self.lbl_update_status, 1)
        cv_up.addLayout(r_up)
        v.addWidget(c_up)

        # ---------- 설정 백업 · 복원
        c_st, cv_st, _ = card("설정 백업 · 복원", "NAS·백업 경로 등 프로그램 설정을 파일로 내보내거나 불러옵니다. 사진·카탈로그·태그 등 데이터는 영향을 받지 않습니다.", "database")
        r_st = QHBoxLayout()
        r_st.setSpacing(8)
        self.btn_settings_export = QPushButton("설정 내보내기")
        self.btn_settings_export.setObjectName("ghost")
        self.btn_settings_export.setIcon(icons.icon("upload", "#c8d0ea", 15))
        self.btn_settings_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings_export.setToolTip("현재 설정을 JSON 파일로 저장합니다")
        self.btn_settings_export.clicked.connect(self._export_settings)
        self.btn_settings_import = QPushButton("설정 불러오기")
        self.btn_settings_import.setObjectName("ghost")
        self.btn_settings_import.setIcon(icons.icon("download", "#c8d0ea", 15))
        self.btn_settings_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings_import.setToolTip("저장해 둔 설정 파일의 내용으로 현재 설정을 바꿉니다")
        self.btn_settings_import.clicked.connect(self._import_settings)
        r_st.addWidget(self.btn_settings_export)
        r_st.addWidget(self.btn_settings_import)
        r_st.addStretch(1)
        cv_st.addLayout(r_st)
        v.addWidget(c_st)

        # ---------- 정보(버전 · 데이터 위치)
        c5, cv5, _ = card("정보", "PhotoNest 버전과 데이터(카탈로그·썸네일·백업) 보관 위치입니다.", "info")
        mode_label = {"dev": "소스 실행", "portable": "포터블", "installed": "설치형", "custom": "사용자 지정"}.get(db.DATA_MODE, db.DATA_MODE)
        self.lbl_ver = QLabel(f"PhotoNest  v{version.VERSION}   ·   {mode_label}")
        self.lbl_ver.setStyleSheet("font-size: 15px; font-weight: 800; color: #ffffff;")
        cv5.addWidget(self.lbl_ver)
        self.lbl_data_dir = QLabel(f"데이터 폴더:  {db.DATA_DIR}")
        self.lbl_data_dir.setStyleSheet("color: #cfd6ee; font-size: 12px;")
        self.lbl_data_dir.setWordWrap(True)
        self.lbl_data_dir.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cv5.addWidget(self.lbl_data_dir)
        r5 = QHBoxLayout()
        r5.setSpacing(8)
        btn_data = QPushButton("데이터 폴더 열기")
        btn_data.setObjectName("ghost")
        btn_data.setIcon(icons.icon("folder", "#c8d0ea", 16))
        btn_data.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_data.clicked.connect(self._open_data_dir)
        r5.addWidget(btn_data)
        r5.addStretch(1)
        cv5.addLayout(r5)
        v.addWidget(c5)

        # ---------- 저장
        save_row = QHBoxLayout()
        save_row.addStretch(1)
        btn_save = QPushButton("설정 저장")
        btn_save.setObjectName("primary")
        btn_save.setIcon(icons.icon("check", "#ffffff", 16))
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self.save)
        save_row.addWidget(btn_save)
        v.addLayout(save_row)
        v.addStretch(1)

        for e in (self.ed_host, self.ed_share, self.ed_sub):
            e.textChanged.connect(self._update_unc)

    # ------------------------------------------------------------------ 표시
    def _current_unc(self) -> str:
        raw_host = self.ed_host.text().strip().strip('"')
        share = self.ed_share.text().strip().strip("\\/")
        sub = self.ed_sub.text().strip().strip("\\/")
        if not raw_host:
            return ""
        # NAS 주소 칸에 전체 경로를 붙여넣은 경우와 호스트만 입력한 경우를 모두 처리한다.
        if raw_host.startswith(("\\\\", "//", "smb://", "smb:\\")) or "\\" in raw_host or "/" in raw_host:
            base = netpaths.parse_network_input(raw_host, share or "photo")
        else:
            base = netpaths.parse_network_input(f"\\\\{raw_host}\\{share}" if share else f"\\\\{raw_host}", share or "photo")
        if not base:
            return ""
        if sub:
            _h, _sh, ex = netpaths.split_unc(base)
            sub_norm = sub.replace("/", "\\")
            if not ex or not (ex.lower() == sub_norm.lower() or ex.lower().endswith("\\" + sub_norm.lower())):
                base = base + "\\" + sub_norm
        return netpaths.normalize_path(base)

    def _clear_roots_box(self):
        while self.roots_box.count():
            item = self.roots_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

    def refresh_roots(self):
        self._clear_roots_box()
        roots = db.list_roots(self.win.conn)
        if not roots:
            lbl = QLabel("등록된 폴더가 없습니다. 위의 [라이브러리에 추가] 또는 오른쪽 위 [폴더 추가]·검색창(\\\\NAS\\photo 입력 후 Enter)으로 추가하세요.")
            lbl.setObjectName("muted")
            lbl.setWordWrap(True)
            self.roots_box.addWidget(lbl)
            return
        for r in roots:
            self.roots_box.addWidget(self._make_root_row(r))

    def _make_root_row(self, r) -> QFrame:
        rid = r["id"]
        cnt = self.win.conn.execute(
            "SELECT COUNT(*) c FROM photos WHERE root_id=? AND missing=0", (rid,)).fetchone()["c"]
        row_f = QFrame()
        row_f.setObjectName("cardSoft")
        rl = QHBoxLayout(row_f)
        rl.setContentsMargins(14, 10, 12, 10)
        rl.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(3)
        lbl_path = QLabel(r["path"])
        lbl_path.setWordWrap(True)
        lbl_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_path.setStyleSheet("color: #e8ecfa; font-size: 12px; font-weight: 700;")
        col.addWidget(lbl_path)
        last = r["last_scan"]
        last_txt = time.strftime("%Y.%m.%d %H:%M", time.localtime(last)) if last else "스캔 기록 없음"
        base_txt = f"사진 {cnt:,}장  ·  마지막 스캔 {last_txt}"
        info = self.win.scan_root_status.get(rid)
        color = "#8b95b5"
        status = base_txt
        sc = self.win.scanner
        scanning = sc is not None and (not sc.root_ids or rid in sc.root_ids)
        if scanning:
            status = f"스캔 중…  ·  {base_txt}"
            color = "#b7acff"
        elif info:
            state = info.get("state")
            if state == "error":
                status = f"최근 스캔 오류: {info.get('error') or '폴더에 접근할 수 없습니다'}"
                color = "#ff9ab0"
            elif state == "partial":
                status = f"최근 스캔 일부 오류: {info.get('error') or ''}  ·  {base_txt}"
                color = "#fcd577"
            elif state == "empty":
                status = f"최근 스캔: 폴더는 접근되지만 사진이 없습니다  ·  {base_txt}"
                color = "#fcd577"
            elif state == "stopped":
                status = f"최근 스캔이 중지되었습니다  ·  {base_txt}"
                color = "#fcd577"
        lbl_info = QLabel(status)
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet(f"color: {color}; font-size: 11px;")
        col.addWidget(lbl_info)
        rl.addLayout(col, 1)
        b_scan = QPushButton("지금 스캔")
        b_scan.setObjectName("ghost")
        b_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        b_scan.clicked.connect(lambda _=False, x=rid: self.win.start_scan([x]))
        b_del = QPushButton("제거")
        b_del.setObjectName("ghost")
        b_del.setCursor(Qt.CursorShape.PointingHandCursor)
        b_del.clicked.connect(lambda _=False, x=rid, p=r["path"]: self._remove_root(x, p))
        rl.addWidget(b_scan)
        rl.addWidget(b_del)
        return row_f

    def _remove_root(self, rid: int, path: str):
        # 제거 로직은 MainWindow.remove_library_root 가 공유한다 (사이드바 폴더 관리 대화상자에서도 사용)
        self.win.remove_library_root(rid, path)

    def _update_unc(self):
        unc = self._current_unc()
        self.lbl_unc.setText(("SMB 경로:  " + unc) if unc else "NAS 주소와 공유 폴더 이름을 입력하세요.")

    def refresh(self):
        s = self.win.settings
        self.ed_host.setText(s.get("nas_host", ""))
        self.ed_share.setText(s.get("nas_share", "photo") or "photo")
        sub = s.get("nas_sub", "")
        self.ed_sub.setText(sub)
        self.ed_cat_dir.setText(s.get("catalog_backup_dir", ""))
        self.ed_backup_root.setText(s.get("backup_root", ""))
        self._update_unc()
        idx = self.cmb_dup.findData(int(s.get("dup_threshold", 6)))
        self.cmb_dup.setCurrentIndex(idx if idx >= 0 else 1)
        self.chk_auto_update.setChecked(bool(s.get("auto_update_check", True)))
        self.refresh_ai()
        self.refresh_roots()
        self._update_unc()

    def refresh_ai(self):
        st = db.ai_stats(self.win.conn)
        model_ok = "준비됨" if media_models_ok() else "모델 없음 (분석 시작 시 자동 다운로드)"
        running = "분석 진행 중" if self.win.ai_running else "대기 중"
        self.lbl_ai.setText(
            f"분석 완료 {st['done']:,} / {st['total']:,}장  ·  대기 {st['pending']:,}장  ·  인식된 인물 {st['people']:,}명  ·  동물 사진 {st['animal_photos']:,}장\n"
            f"상태: {running}  ·  모델: {model_ok}")

    # ------------------------------------------------------------------ 동작
    def _open_data_dir(self):
        try:
            db.DATA_DIR.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(db.DATA_DIR)))
        except Exception as e:  # noqa: BLE001
            self.win.toast(f"데이터 폴더를 열지 못했습니다: {e}", "error")

    def test_nas(self):
        unc = self._current_unc()
        if not unc:
            self.lbl_nas_status.setStyleSheet("color: #ffb86b; font-size: 12px;")
            self.lbl_nas_status.setText("NAS 주소와 공유 폴더 이름을 먼저 입력하세요.")
            return
        host, share, sub = netpaths.split_unc(unc)
        base = f"\\\\{host}\\{share}" if host and share else unc
        err = None
        try:
            with os.scandir(unc):
                pass
        except OSError as e:
            err = e
        if err is None:
            self.lbl_nas_status.setStyleSheet("color: #7ff0c6; font-size: 12px;")
            self.lbl_nas_status.setText(f"연결됨: {unc}")
            return
        # 하위 폴더만 없는 경우와 NAS 자체에 접속하지 못한 경우를 구분한다.
        base_ok = False
        try:
            with os.scandir(base):
                base_ok = True
        except OSError:
            base_ok = False
        if sub and base_ok:
            self.lbl_nas_status.setStyleSheet("color: #fcd577; font-size: 12px;")
            self.lbl_nas_status.setText(f"공유 폴더({base})는 접근되지만 하위 폴더 '{sub}'가 없습니다.")
        else:
            self.lbl_nas_status.setStyleSheet("color: #ff9ab0; font-size: 12px;")
            self.lbl_nas_status.setText(netpaths.friendly_path_error(base if not sub else unc, err))

    def add_nas_root(self):
        unc = self._current_unc()
        if not unc:
            self.win.toast("NAS 주소와 공유 폴더를 입력하세요", "warning")
            return
        try:
            with os.scandir(unc):
                pass
        except OSError as e:
            msg = netpaths.friendly_path_error(unc, e)
            self.lbl_nas_status.setStyleSheet("color: #ff9ab0; font-size: 12px;")
            self.lbl_nas_status.setText(msg)
            self.win.toast(msg, "error", ms=7000)
            return
        self.save(silent=True)
        self.win.add_library_root(unc)

    def _browse_cat_dir(self):
        d = QFileDialog.getExistingDirectory(self, "카탈로그 백업 폴더 선택", self.ed_cat_dir.text() or str(db.BACKUP_DIR))
        if d:
            self.ed_cat_dir.setText(d)

    def _browse_backup_root(self):
        start = self.ed_backup_root.text() or (str(db.BACKUP_DIR.parent))
        d = QFileDialog.getExistingDirectory(self, "NAS 원본 백업 폴더 선택", start)
        if d:
            self.ed_backup_root.setText(d)

    def save(self, silent: bool = False):
        s = self.win.settings
        s["nas_host"] = self.ed_host.text().strip()
        s["nas_share"] = self.ed_share.text().strip()
        s["nas_sub"] = self.ed_sub.text().strip()
        s["catalog_backup_dir"] = self.ed_cat_dir.text().strip()
        s["backup_root"] = self.ed_backup_root.text().strip()
        s["dup_threshold"] = int(self.cmb_dup.currentData())
        s["auto_update_check"] = self.chk_auto_update.isChecked()
        db.save_settings(s)
        self.win.settings_saved()
        if not silent:
            self.win.toast("설정을 저장했습니다", "success")

    # ------------------------------------------------------------------ 업데이트 · 설정 백업
    def set_update_status(self, text: str):
        self.lbl_update_status.setText(text)

    def _export_settings(self):
        default = str(Path.home() / "Downloads" / "PhotoNest-settings.json")
        path, _flt = QFileDialog.getSaveFileName(self, "설정 내보내기", default, "JSON 파일 (*.json)")
        if not path:
            return
        try:
            self._write_settings_file(path)
        except OSError as e:
            self.win.toast(f"설정을 내보내지 못했습니다: {e}", "error", ms=5500)
            return
        self.win.toast(f"설정을 내보냈습니다: {path}", "success", ms=5200)

    def _write_settings_file(self, path):
        data = {
            "app": "PhotoNest",
            "version": version.VERSION,
            "settings": {k: v for k, v in self.win.settings.items() if k in self.SETTINGS_KEYS},
        }
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _import_settings(self):
        path, _flt = QFileDialog.getOpenFileName(self, "설정 불러오기", str(Path.home() / "Downloads"), "JSON 파일 (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            self.win.toast(f"파일을 읽을 수 없습니다: {e}", "error", ms=5500)
            return
        self._apply_settings_data(data)

    def _apply_settings_data(self, data, ask: bool = True) -> bool:
        """백업 JSON 의 설정을 적용한다. ask=False 면 확인 대화상자 없이 즉시 적용(테스트용)."""
        incoming = data.get("settings") if isinstance(data, dict) else None
        if not isinstance(incoming, dict):
            self.win.toast("설정 백업 파일 형식이 올바르지 않습니다", "error", ms=5500)
            return False
        clean = {k: v for k, v in incoming.items() if k in self.SETTINGS_KEYS}
        if not clean:
            self.win.toast("백업 파일에 적용할 설정이 없습니다", "warning", ms=5000)
            return False
        if ask and not confirm(self, "설정 불러오기",
                               f"선택한 파일의 설정 {len(clean)}개를 적용합니다.\n현재 설정이 파일 내용으로 바뀝니다. 계속할까요?",
                               "적용", "취소"):
            return False
        s = self.win.settings
        s.update(clean)
        db.save_settings(s)
        self.refresh()
        self.win.settings_saved()
        self.win.toast("설정을 불러왔습니다", "success")
        return True

    def _reset_ai(self):
        if self.win.ai_running:
            self.win.toast("분석을 먼저 중지하세요", "warning")
            return
        if not confirm(self, "AI 분석 결과 초기화",
                       "인물 묶기, 이름, 동물 인식 결과가 모두 삭제됩니다.\n사진과 태그·즐겨찾기는 그대로 유지됩니다.\n계속할까요?",
                       "초기화", "취소", danger=True):
            return
        db.reset_ai(self.win.conn)
        import shutil
        shutil.rmtree(db.DATA_DIR / "faces", ignore_errors=True)
        self.win.reload_all()
        self.win.toast("AI 분석 결과를 초기화했습니다", "success")


def media_models_ok() -> bool:
    try:
        import ai
        return ai.models_present()
    except Exception:
        return False
