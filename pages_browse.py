"""PhotoNest - 사람 / 동물 / 태그 브라우즈 페이지"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu, QPushButton,
                               QProgressBar, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

import db
import icons
import theme
from common import ClickableFrame, CoverWidget, FlowGrid, confirm, face_pixmap, rounded_pixmap
from pages_photos import PhotoFilter
from thumbs import ThumbService


class BannerCover(QLabel):
    """가로로 늘어나는 둥근 커버 이미지 (비율 유지 크롭)"""
    def __init__(self, thumbs: ThumbService, height: int = 136, radius: int = 14, parent=None):
        super().__init__(parent)
        self.thumbs = thumbs
        self.h_fixed = height
        self.radius = radius
        self.photo_id: int | None = None
        self.src: QPixmap | None = None
        self.setFixedHeight(height)
        self.setMinimumWidth(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.thumbs.ready.connect(self._on_thumb)
        self._render()

    def set_photo(self, photo_id: int | None):
        self.photo_id = photo_id
        self.src = None
        self._render()
        if photo_id is not None:
            self.thumbs.request(photo_id)

    def _on_thumb(self, pid: int, data: bytes):
        if pid != self.photo_id:
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self.src = pm
            self._render()

    def _render(self):
        w = max(60, self.width())
        if self.src is not None:
            self.setPixmap(rounded_pixmap(self.src, w, self.h_fixed, self.radius, "cover"))
            return
        dpr = 2
        pm = QPixmap(w * dpr, self.h_fixed * dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w * dpr, self.h_fixed * dpr), self.radius * dpr, self.radius * dpr)
        g = QLinearGradient(0, 0, w * dpr, self.h_fixed * dpr)
        g.setColorAt(0, QColor("#18213a"))
        g.setColorAt(1, QColor("#101728"))
        p.fillPath(path, QBrush(g))
        p.drawPixmap(int((w - 30) * dpr / 2), int((self.h_fixed - 30) * dpr / 2), icons.pixmap("photos", "#36446a", 30, 1.8))
        p.end()
        pm.setDevicePixelRatio(dpr)
        self.setPixmap(pm)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._render()


class AIHeader(QFrame):
    start_requested = Signal()
    stop_requested = Signal()

    def __init__(self, icon_name: str, title: str, desc: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(14)
        tile = QLabel()
        tile.setFixedSize(52, 52)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(124,108,255,190), stop:1 rgba(34,211,238,110)); border-radius: 16px;")
        tile.setPixmap(icons.pixmap(icon_name, "#ffffff", 26, 2.0))
        row.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(3)
        t = QLabel(title)
        t.setObjectName("h2")
        self.sub = QLabel(desc)
        self.sub.setObjectName("muted")
        col.addWidget(t)
        col.addWidget(self.sub)
        row.addLayout(col, 1)
        self.btn_start = QPushButton("분석 시작")
        self.btn_start.setObjectName("primary")
        self.btn_start.setIcon(icons.icon("sparkles", "#ffffff", 16))
        self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.clicked.connect(self.start_requested.emit)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setObjectName("ghost")
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.clicked.connect(self.stop_requested.emit)
        self.btn_stop.hide()
        row.addWidget(self.btn_stop)
        row.addWidget(self.btn_start)
        lay.addLayout(row)

        self.prog_row = QWidget()
        pr = QHBoxLayout(self.prog_row)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(10)
        self.pbar = QProgressBar()
        self.pbar.setTextVisible(False)
        self.lbl_prog = QLabel("")
        self.lbl_prog.setObjectName("muted")
        self.lbl_prog.setStyleSheet("font-size: 12px;")
        pr.addWidget(self.pbar, 1)
        pr.addWidget(self.lbl_prog)
        self.prog_row.hide()
        lay.addWidget(self.prog_row)

    def set_desc(self, text: str):
        self.sub.setText(text)

    def set_start_text(self, text: str):
        self.btn_start.setText(text)

    def set_running(self, running: bool):
        self.btn_start.setEnabled(not running)
        self.btn_stop.setVisible(running)
        self.prog_row.setVisible(running)

    def set_progress(self, done: int, total: int, current: str = ""):
        self.prog_row.show()
        self.pbar.setRange(0, max(1, total))
        self.pbar.setValue(min(done, total))
        pct = int(done * 100 / max(1, total))
        self.lbl_prog.setText(f"{done:,} / {total:,}장 ({pct}%)  {current[:28]}")


# ====================================================================== 사람
class PersonCard(ClickableFrame):
    clicked_signal = Signal(int)
    menu_requested = Signal(int, object)

    def __init__(self, person, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.person_id = person["id"]
        self.setObjectName("cardClick")
        self.setFixedHeight(226)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 16, 14, 14)
        lay.setSpacing(8)

        # 우상단 메뉴 버튼
        self.btn_more = QPushButton(self)
        self.btn_more.setObjectName("iconBtn")
        self.btn_more.setIcon(icons.icon("more", "#8e99bb", 18))
        self.btn_more.setIconSize(QSize(18, 18))
        self.btn_more.setFixedSize(30, 30)
        self.btn_more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_more.setStyleSheet("QPushButton { background: transparent; border: none; border-radius: 15px; } QPushButton:hover { background: rgba(255,255,255,22); }")
        self.btn_more.move(196, 10)
        self.btn_more.clicked.connect(lambda: self.menu_requested.emit(self.person_id, self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft())))
        self.btn_more.raise_()

        avatar = QLabel()
        avatar.setFixedSize(112, 112)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setPixmap(face_pixmap(person["cover_face_id"], 112))
        avatar.setStyleSheet("background: transparent; border: none;")
        lay.addWidget(avatar, 0, Qt.AlignmentFlag.AlignHCenter)

        name = person["name"] or f"인물 {person['id']}"
        lbl = QLabel(name)
        lbl.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl.setStyleSheet("font-size: 15px; font-weight: 700; color: #f2f4fc; background: transparent;")
        lay.addWidget(lbl)
        cnt = QLabel(f"{person['cnt']:,}장")
        cnt.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        cnt.setObjectName("muted")
        cnt.setStyleSheet("font-size: 12px; color: #7c86a6; background: transparent;")
        lay.addWidget(cnt)
        lay.addStretch(1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.btn_more.move(self.width() - 38, 10)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.btn_more.geometry().contains(e.position().toPoint()):
            self.clicked_signal.emit(self.person_id)
        super().mouseReleaseEvent(e)


class PeoplePage(QWidget):
    open_photos = Signal(object)        # PhotoFilter
    start_ai = Signal()
    stop_ai = Signal()

    def __init__(self, win, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.win = win
        self.thumbs = thumbs
        self._people: dict[int, object] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(16)

        self.header = AIHeader("people", "사람 찾기", "사진 속 얼굴을 분석해 인물별로 정리합니다.")
        self.header.start_requested.connect(self.start_ai.emit)
        self.header.stop_requested.connect(self.stop_ai.emit)
        lay.addWidget(self.header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 4, 24)
        self.body_lay.setSpacing(12)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)

        self.grid = FlowGrid(min_cell=205, gap=14)
        self.body_lay.addWidget(self.grid)
        self.empty = QLabel("아직 인물 분석 결과가 없습니다.\n[분석 시작]을 누르면 이 PC에서 얼굴을 감지하고 같은 사람끼리 묶어 줍니다.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: #6d7797; font-size: 13px; padding: 60px 10px;")
        self.empty.hide()
        self.body_lay.addWidget(self.empty)
        self.hidden_row = QHBoxLayout()
        self.btn_hidden = QPushButton("")
        self.btn_hidden.setObjectName("pill")
        self.btn_hidden.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_hidden.clicked.connect(self._restore_hidden)
        self.btn_hidden.hide()
        self.hidden_row.addWidget(self.btn_hidden)
        self.hidden_row.addStretch(1)
        self.body_lay.addLayout(self.hidden_row)
        self.body_lay.addStretch(1)

    def refresh(self):
        self.win.conn.commit()
        stats = db.ai_stats(self.win.conn)
        people = db.people_list(self.win.conn)
        hidden = db.people_list(self.win.conn, hidden=True)
        self._people = {p["id"]: p for p in people}
        desc = f"인물 {stats['people']:,}명 · 분석 {stats['done']:,} / {stats['total']:,}장"
        if stats["pending"]:
            desc += f" · 대기 {stats['pending']:,}장"
        elif stats["total"]:
            desc += " · 모두 분석됨"
        self.header.set_desc(desc)
        self.header.set_start_text("계속 분석" if stats["done"] else "분석 시작")
        if not self.win.ai_running:
            self.header.set_running(False)

        cards = []
        for p in people:
            c = PersonCard(p, self.thumbs)
            c.clicked_signal.connect(self._open_person)
            c.menu_requested.connect(self._person_menu)
            cards.append(c)
        self.grid.set_widgets(cards)
        self.grid.setVisible(bool(cards))
        if cards:
            self.empty.hide()
        else:
            if stats["total"] == 0:
                txt = "라이브러리에 사진이 없습니다.\n먼저 오른쪽 위 [폴더 추가]로 사진 폴더를 연결해 주세요."
            elif stats["done"] == 0 and not self.win.ai_running:
                txt = "아직 얼굴 분석을 하지 않았습니다.\n[분석 시작]을 누르면 이 PC에서 얼굴을 감지하고 같은 사람끼리 묶어 줍니다."
            elif self.win.ai_running:
                txt = "얼굴을 분석하고 있습니다. 결과는 분석이 진행되는 동안 자동으로 표시됩니다."
            else:
                txt = "사진에서 뚜렷한 얼굴을 찾지 못했습니다.\n사람이 크게 나온 사진이 있으면 다시 분석해 보세요."
            self.empty.setText(txt)
            self.empty.show()
        self.btn_hidden.setVisible(bool(hidden))
        if hidden:
            self.btn_hidden.setText(f"숨긴 인물 {len(hidden)}명 복원")

    def _open_person(self, pid: int):
        self.open_photos.emit(PhotoFilter(person_id=pid))

    def _person_menu(self, pid: int, gpos):
        p = self._people.get(pid)
        if not p:
            return
        m = QMenu(self)
        a_rename = m.addAction("이름 변경")
        a_merge = m.addAction("다른 인물과 합치기")
        a_hide = m.addAction("숨기기")
        act = m.exec(gpos)
        if act == a_rename:
            self._rename(pid, p["name"])
        elif act == a_merge:
            self._merge(pid, p["name"])
        elif act == a_hide:
            db.hide_person(self.win.conn, pid)
            self.refresh()
            self.win.toast("인물을 숨겼습니다", "info")

    def _rename(self, pid: int, cur: str | None):
        name, ok = QInputDialog.getText(self, "인물 이름 변경", "이름을 입력하세요:", text=cur or "")
        if ok and name.strip():
            db.rename_person(self.win.conn, pid, name.strip())
            self.refresh()

    @staticmethod
    def _plabel(p) -> str:
        return f"{p['name'] or ('인물 ' + str(p['id']))} · {p['cnt']:,}장"

    def _merge(self, pid: int, cur_name: str | None):
        others = [p for p in db.people_list(self.win.conn) if p["id"] != pid]
        if not others:
            self.win.toast("합칠 다른 인물이 없습니다", "info")
            return
        labels = [self._plabel(p) for p in others]
        cur = cur_name or ("인물 " + str(pid))
        label, ok = QInputDialog.getItem(self, "인물 합치기",
                                         f"'{cur}'을(를) 어느 인물에 합칠까요?", labels, 0, False)
        if not ok:
            return
        target = others[labels.index(label)]
        db.merge_people(self.win.conn, pid, target["id"])
        self.refresh()
        tgt = target["name"] or ("인물 " + str(target["id"]))
        self.win.toast(f"'{cur}'을(를) '{tgt}'에 합쳤습니다", "success")

    def _restore_hidden(self):
        hidden = db.people_list(self.win.conn, hidden=True)
        if not hidden:
            return
        labels = [self._plabel(p) for p in hidden]
        label, ok = QInputDialog.getItem(self, "숨긴 인물 복원", "다시 표시할 인물을 선택하세요:", labels, 0, False)
        if ok:
            db.unhide_person(self.win.conn, hidden[labels.index(label)]["id"])
            self.refresh()


# ====================================================================== 동물
class AnimalCard(ClickableFrame):
    clicked_signal = Signal(str)

    def __init__(self, info: dict, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.label = info["label"]
        self.setObjectName("cardClick")
        self.setFixedHeight(232)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        cover = BannerCover(thumbs, height=138, radius=14)
        cover.set_photo(info["cover"])
        lay.addWidget(cover)
        row = QHBoxLayout()
        row.setContentsMargins(4, 2, 4, 2)
        name = QLabel(info["name"])
        name.setStyleSheet("font-size: 16px; font-weight: 800; color: #f3f5fb; background: transparent;")
        cnt = QLabel(f"{info['count']:,}장")
        cnt.setStyleSheet("font-size: 12px; color: #8b95b5; background: transparent;")
        row.addWidget(name)
        row.addStretch(1)
        row.addWidget(cnt)
        lay.addLayout(row)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked_signal.emit(self.label)
        super().mouseReleaseEvent(e)


class AnimalsPage(QWidget):
    open_photos = Signal(object)
    start_ai = Signal()
    stop_ai = Signal()

    def __init__(self, win, thumbs: ThumbService, parent=None):
        super().__init__(parent)
        self.win = win
        self.thumbs = thumbs
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 0, 24, 0)
        lay.setSpacing(16)
        self.header = AIHeader("paw", "동물 찾기", "사진 속 개, 고양이, 새 같은 동물을 찾아 종류별로 모아 줍니다.")
        self.header.start_requested.connect(self.start_ai.emit)
        self.header.stop_requested.connect(self.stop_ai.emit)
        lay.addWidget(self.header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 4, 24)
        self.body_lay.setSpacing(12)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)
        self.grid = FlowGrid(min_cell=215, gap=14)
        self.body_lay.addWidget(self.grid)
        self.empty = QLabel("아직 동물 인식 결과가 없습니다.\n[분석 시작]을 누르면 사진 속 동물을 찾습니다.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setStyleSheet("color: #6d7797; font-size: 13px; padding: 60px 10px;")
        self.empty.hide()
        self.body_lay.addWidget(self.empty)
        self.body_lay.addStretch(1)

    def refresh(self):
        self.win.conn.commit()
        stats = db.ai_stats(self.win.conn)
        animals = db.animals_list(self.win.conn)
        desc = f"동물 사진 {stats['animal_photos']:,}장 · {len(animals)}종 · 분석 {stats['done']:,} / {stats['total']:,}장"
        if stats["pending"]:
            desc += f" · 대기 {stats['pending']:,}장"
        self.header.set_desc(desc)
        self.header.set_start_text("계속 분석" if stats["done"] else "분석 시작")
        if not self.win.ai_running:
            self.header.set_running(False)
        cards = []
        for a in animals:
            c = AnimalCard(a, self.thumbs)
            c.clicked_signal.connect(lambda lbl: self.open_photos.emit(PhotoFilter(animal=lbl)))
            cards.append(c)
        self.grid.set_widgets(cards)
        self.grid.setVisible(bool(cards))
        if cards:
            self.empty.hide()
        else:
            if stats["total"] == 0:
                txt = "라이브러리에 사진이 없습니다.\n먼저 오른쪽 위 [폴더 추가]로 사진 폴더를 연결해 주세요."
            elif stats["done"] == 0 and not self.win.ai_running:
                txt = "아직 동물 분석을 하지 않았습니다.\n[분석 시작]을 누르면 개, 고양이, 새 같은 동물을 찾아 종류별로 모아 줍니다."
            elif self.win.ai_running:
                txt = "동물을 찾고 있습니다. 결과는 분석이 진행되는 동안 자동으로 표시됩니다."
            else:
                txt = "사진에서 동물(개, 고양이, 새, 말, 양, 소, 코끼리, 곰, 얼룩말, 기린)을 찾지 못했습니다."
            self.empty.setText(txt)
            self.empty.show()


# ====================================================================== 태그
class TagsPage(QWidget):
    open_photos = Signal(object)

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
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
        tile.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 rgba(244,114,182,170), stop:1 rgba(124,108,255,150)); border-radius: 16px;")
        tile.setPixmap(icons.pixmap("tag", "#ffffff", 24, 2.0))
        hl.addWidget(tile)
        col = QVBoxLayout()
        col.setSpacing(3)
        t = QLabel("태그")
        t.setObjectName("h2")
        self.sub = QLabel("사진에 직접 붙인 태그를 모아 봅니다.")
        self.sub.setObjectName("muted")
        col.addWidget(t)
        col.addWidget(self.sub)
        hl.addLayout(col, 1)
        lay.addWidget(hero)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.vbox = QVBoxLayout(self.body)
        self.vbox.setContentsMargins(0, 0, 4, 24)
        self.vbox.setSpacing(10)
        self.scroll.setWidget(self.body)
        lay.addWidget(self.scroll, 1)

    def refresh(self):
        while self.vbox.count():
            item = self.vbox.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        tags = db.all_tags(self.win.conn)
        total = sum(c for _t, c in tags)
        self.sub.setText(f"{len(tags)}개 태그 · 총 {total:,}장에 태그 지정됨" if tags else "사진을 선택하고 [태그 지정]으로 첫 태그를 붙여 보세요.")
        if not tags:
            empty = QLabel("아직 태그가 없습니다.\n사진 페이지에서 사진을 선택한 뒤 [태그 지정]을 눌러 보세요.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #6d7797; font-size: 13px; padding: 60px 10px;")
            self.vbox.addWidget(empty)
            self.vbox.addStretch(1)
            return
        for name, cnt in tags:
            row = QFrame()
            row.setObjectName("cardSoft")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(18, 12, 12, 12)
            rl.setSpacing(10)
            hash_lbl = QLabel("#")
            hash_lbl.setStyleSheet("color: #a79dff; font-size: 18px; font-weight: 800; background: transparent;")
            lbl = QLabel(name)
            lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #eef1fb; background: transparent;")
            c = QLabel(f"{cnt:,}장")
            c.setStyleSheet("color: #7c86a6; font-size: 12px; background: transparent;")
            rl.addWidget(hash_lbl)
            rl.addWidget(lbl)
            rl.addWidget(c)
            rl.addStretch(1)
            b_view = QPushButton("사진 보기")
            b_view.setObjectName("soft")
            b_view.setCursor(Qt.CursorShape.PointingHandCursor)
            b_view.clicked.connect(lambda _c=False, n=name: self.open_photos.emit(PhotoFilter(tag=n)))
            b_rename = QPushButton("이름 변경")
            b_rename.setObjectName("ghost")
            b_rename.setCursor(Qt.CursorShape.PointingHandCursor)
            b_rename.clicked.connect(lambda _c=False, n=name: self._rename(n))
            b_del = QPushButton()
            b_del.setObjectName("iconBtn")
            b_del.setIcon(icons.icon("trash", "#ff96a8", 17))
            b_del.setToolTip("태그 삭제")
            b_del.setCursor(Qt.CursorShape.PointingHandCursor)
            b_del.clicked.connect(lambda _c=False, n=name, k=cnt: self._delete(n, k))
            rl.addWidget(b_view)
            rl.addWidget(b_rename)
            rl.addWidget(b_del)
            self.vbox.addWidget(row)
        self.vbox.addStretch(1)

    def _rename(self, old: str):
        new, ok = QInputDialog.getText(self, "태그 이름 변경", f"'{old}'의 새 이름:", text=old)
        if ok and new.strip() and new.strip().lstrip("#") != old:
            db.rename_tag(self.win.conn, old, new.strip())
            self.refresh()
            self.win.toast("태그 이름을 변경했습니다", "success")

    def _delete(self, name: str, cnt: int):
        if confirm(self, "태그 삭제", f"'{name}' 태그를 {cnt:,}장의 사진에서 모두 제거할까요?\n사진 파일은 삭제되지 않습니다.", "삭제", danger=True):
            db.delete_tag(self.win.conn, name)
            self.refresh()
            self.win.toast("태그를 삭제했습니다", "info")
