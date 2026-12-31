"""PhotoNest - 사진 타임라인 페이지 + 태그 지정 대화상자"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass

from PySide6.QtCore import QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCompleter, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QInputDialog, QPushButton, QVBoxLayout, QWidget)

import db
import icons
import theme
from timeline import TimelineView, P_ID, P_FAV
from thumbs import ThumbService


@dataclass
class PhotoFilter:
    fav_only: bool = False
    tag: str | None = None
    person_id: int | None = None
    animal: str | None = None
    live_only: bool = False
    gps_only: bool = False
    query: str = ""

    def is_base(self) -> bool:
        return not (self.fav_only or self.tag or self.person_id is not None or self.animal
                    or self.live_only or self.gps_only or self.query)


def open_in_explorer(path: str):
    try:
        if os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.Popen(["explorer", os.path.dirname(path)])
    except Exception:
        pass


def ask_tag(parent, conn, count: int) -> str | None:
    """태그 입력 대화상자. 선택한 태그 문자열 또는 None."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("태그 지정")
    dlg.setModal(True)
    dlg.setFixedWidth(420)
    dlg.setStyleSheet("QDialog { background: #0d1220; }")
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(24, 22, 24, 20)
    lay.setSpacing(12)

    title = QLabel("태그 지정")
    title.setObjectName("h2")
    lay.addWidget(title)
    sub = QLabel(f"선택한 {count:,}장의 사진에 태그를 추가합니다.")
    sub.setObjectName("muted")
    lay.addWidget(sub)

    edit = QLineEdit()
    edit.setObjectName("input")
    edit.setPlaceholderText("태그 이름 (예: 가족여행)")
    model = QStringListModel([t for t, _c in db.all_tags(conn)])
    comp = QCompleter(model, dlg)
    comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
    edit.setCompleter(comp)
    lay.addWidget(edit)

    tags = db.all_tags(conn)[:14]
    if tags:
        lbl = QLabel("자주 쓰는 태그")
        lbl.setObjectName("muted")
        lbl.setStyleSheet("font-size: 12px; color: #6f7a9b;")
        lay.addWidget(lbl)
        rows = QVBoxLayout()
        rows.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(6)
        for i, (name, _c) in enumerate(tags):
            b = QPushButton("#" + name)
            b.setObjectName("pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("QPushButton { background: #141c30; border: 1px solid #263252; border-radius: 13px; padding: 6px 12px; color: #cbd3ee; font-size: 12px; font-weight: 600; } QPushButton:hover { border-color: #6f64ff; color: white; }")
            b.clicked.connect(lambda _c=False, n=name: (edit.setText(n), dlg.accept()))
            line.addWidget(b)
            if line.count() == 4:
                rows.addLayout(line)
                line = QHBoxLayout()
                line.setSpacing(6)
        if line.count():
            rows.addLayout(line)
        lay.addLayout(rows)

    btns = QHBoxLayout()
    btns.addStretch(1)
    cancel = QPushButton("취소")
    cancel.setObjectName("ghost")
    cancel.clicked.connect(dlg.reject)
    ok = QPushButton("추가")
    ok.setObjectName("primary")
    ok.setDefault(True)
    ok.clicked.connect(dlg.accept)
    btns.addWidget(cancel)
    btns.addWidget(ok)
    lay.addSpacing(4)
    lay.addLayout(btns)
    edit.setFocus()
    if dlg.exec() == QDialog.DialogCode.Accepted:
        name = edit.text().strip().lstrip("#")
        return name or None
    return None


class PhotosPage(QWidget):
    open_viewer = Signal(list, int)
    count_changed = Signal(str, int)     # subtitle, count
    data_changed = Signal()

    def __init__(self, win, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.win = win
        self.thumbs = thumbs
        self.filter = PhotoFilter()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # 선택 바
        self.selbar = QFrame()
        self.selbar.setObjectName("cardSoft")
        self.selbar.setFixedHeight(54)
        sb = QHBoxLayout(self.selbar)
        sb.setContentsMargins(16, 6, 12, 6)
        sb.setSpacing(8)
        self.lbl_sel = QLabel("0장 선택됨")
        self.lbl_sel.setStyleSheet("font-weight: 700; color: #e9ecf9;")
        sb.addWidget(self.lbl_sel)
        sb.addStretch(1)
        b_tag = QPushButton("태그 지정")
        b_tag.setObjectName("soft")
        b_tag.setIcon(icons.icon("tag", "#cfc6ff", 15))
        b_tag.clicked.connect(self._on_tag_selected)
        b_fav = QPushButton("즐겨찾기")
        b_fav.setObjectName("ghost")
        b_fav.setIcon(icons.icon("heart", "#ff9cc8", 15))
        b_fav.clicked.connect(self._on_fav_selected)
        b_clear = QPushButton("선택 해제")
        b_clear.setObjectName("ghost")
        b_clear.clicked.connect(lambda: self.timeline.clear_selection())
        self.edit_animal = QPushButton("동물 종류 수정")
        self.edit_animal.setObjectName("soft")
        self.edit_animal.clicked.connect(self._correct_animal)
        for b in (self.edit_animal, b_tag, b_fav, b_clear):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            sb.addWidget(b)
        self.selbar.hide()

        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(24, 0, 24, 0)
        wl.setSpacing(8)
        wl.addWidget(self.selbar)

        self.timeline = TimelineView(thumbs)
        wl.addWidget(self.timeline, 1)
        lay.addWidget(wrap, 1)

        self.timeline.selection_changed.connect(self._on_selection)
        self.timeline.photo_activated.connect(self._on_activate)
        self.timeline.favorite_toggled.connect(self._on_fav_toggle)
        self.timeline.add_tag_requested.connect(self._on_tag_selected_for)
        self.timeline.open_explorer_requested.connect(self._on_open_explorer)
        self.timeline._empty_title = "사진이 없습니다"
        self.timeline._empty_sub = "오른쪽 위 [폴더 추가]로 사진 폴더나 NAS를 연결해 보세요."

    # ------------------------------------------------------------------ 필터/로드
    def apply_filter(self, f: PhotoFilter, keep_scroll: bool = False):
        self.filter = f
        self.reload(keep_scroll=keep_scroll)

    def reload(self, keep_scroll: bool = False):
        f = self.filter
        items = db.load_photos(
            self.win.conn, fav_only=f.fav_only, tag=f.tag, person_id=f.person_id,
            animal=f.animal, live_only=f.live_only, gps_only=f.gps_only, query=f.query)
        # 필터별 빈 상태 문구
        if f.query:
            self.timeline._empty_title = "검색 결과가 없습니다"
            self.timeline._empty_sub = "다른 검색어로 찾아보거나 검색어를 지워 보세요."
        elif f.fav_only:
            self.timeline._empty_title = "즐겨찾기한 사진이 없습니다"
            self.timeline._empty_sub = "사진을 크게 열고 하트를 눌러 즐겨찾기에 추가하세요."
        elif f.tag:
            self.timeline._empty_title = f"#{f.tag} 태그가 붙은 사진이 없습니다"
            self.timeline._empty_sub = "사진을 선택해 태그를 지정해 보세요."
        elif f.person_id is not None:
            self.timeline._empty_title = "이 인물의 사진이 없습니다"
            self.timeline._empty_sub = "다른 인물을 선택하거나 다시 분석해 보세요."
        elif f.animal:
            self.timeline._empty_title = "이 동물이 담긴 사진이 없습니다"
            self.timeline._empty_sub = "다른 동물을 선택해 보세요."
        else:
            self.timeline._empty_title = "사진이 없습니다"
            self.timeline._empty_sub = "오른쪽 위 [폴더 추가]로 사진 폴더나 NAS를 연결해 보세요."
        self.timeline.set_items(items, keep_scroll=keep_scroll)
        self._on_selection(len(self.timeline.selected))
        self.count_changed.emit(self._subtitle(len(items)), len(items))

    def _subtitle(self, n: int) -> str:
        f = self.filter
        if f.query:
            return f"'{f.query}' 검색 결과 {n:,}장"
        if f.fav_only:
            return f"소중한 순간 {n:,}장"
        if f.tag:
            return f"#{f.tag} · {n:,}장"
        if f.person_id is not None:
            return f"인물 사진 {n:,}장"
        if f.animal:
            return f"동물 사진 {n:,}장"
        return f"{n:,}장의 추억"

    # ------------------------------------------------------------------ 선택/동작
    def _on_selection(self, count: int):
        self.edit_animal.setVisible(bool(self.filter.animal))
        self.lbl_sel.setText(f"{count:,}장 선택됨")
        self.selbar.setVisible(count > 0)

    def _correct_animal(self):
        old = self.filter.animal
        ids = self.timeline.selected_ids()
        if not ids or not old:
            return
        labels = {name: key for key, name in db.ANIMAL_LABELS.items() if key != old}
        labels["이 분류만 제거"] = None
        name, ok = QInputDialog.getItem(
            self, "동물 종류 수정",
            f"선택한 {len(ids)}장의 ‘{db.ANIMAL_LABELS[old]}’ 분류를 변경합니다.\n"
            "원본과 다른 종류의 동물 분류는 유지됩니다.", list(labels), 0, False)
        if ok:
            db.correct_animal(self.win.conn, ids, old, labels[name])
            self.timeline.clear_selection()
            self.reload(keep_scroll=True)
            self.data_changed.emit()
            self.win.toast("동물 분류를 수정했습니다", "success")

    def _on_activate(self, photo_id: int):
        ids = [it[P_ID] for it in self.timeline.items]
        try:
            idx = ids.index(photo_id)
        except ValueError:
            return
        self.open_viewer.emit(ids, idx)

    def _on_fav_toggle(self, photo_id: int):
        new = db.toggle_favorite(self.win.conn, photo_id)
        self._after_fav(photo_id, new)

    def _after_fav(self, photo_id: int, new: bool):
        if self.filter.fav_only and not new:
            self.timeline.remove_ids([photo_id])
            self._on_selection(len(self.timeline.selected))
            self.count_changed.emit(self._subtitle(len(self.timeline.items)), len(self.timeline.items))
        else:
            self.timeline.update_photo(photo_id, favorite=1 if new else 0)
        self.data_changed.emit()

    def on_viewer_favorite(self, photo_id: int, new: bool):
        if photo_id in self.timeline.by_id:
            self._after_fav(photo_id, new)

    def _on_fav_selected(self):
        ids = self.timeline.selected_ids()
        if not ids:
            return
        db.set_favorite(self.win.conn, ids, True)
        for pid in ids:
            if pid in self.timeline.by_id:
                self.timeline.update_photo(pid, favorite=1)
        self.timeline.clear_selection()
        self.data_changed.emit()
        self.win.toast(f"{len(ids):,}장을 즐겨찾기에 추가했습니다", "success")

    def _on_tag_selected(self):
        self._on_tag_selected_for(self.timeline.selected_ids())

    def _on_tag_selected_for(self, ids: list[int]):
        if not ids:
            return
        name = ask_tag(self.win, self.win.conn, len(ids))
        if not name:
            return
        db.add_tag(self.win.conn, ids, name)
        self.timeline.clear_selection()
        self.win.toast(f"{len(ids):,}장에 #{name} 태그를 추가했습니다", "success")
        self.data_changed.emit()
        if self.filter.tag:
            self.reload(keep_scroll=True)

    def _on_open_explorer(self, ids: list[int]):
        if ids:
            row = db.get_photo(self.win.conn, ids[0])
            if row:
                open_in_explorer(row["path"])

    def on_viewer_tags(self, photo_id: int, tags: list[str]):
        if self.filter.tag and self.filter.tag not in tags and photo_id in self.timeline.by_id:
            self.timeline.remove_ids([photo_id])
            self._on_selection(len(self.timeline.selected))
            self.count_changed.emit(self._subtitle(len(self.timeline.items)), len(self.timeline.items))
        self.data_changed.emit()
