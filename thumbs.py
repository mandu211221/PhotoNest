"""PhotoNest - 비동기 썸네일/미리보기 로더"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QObject, Signal

import db
import media


def thumb_file(photo_id: int) -> Path:
    return db.THUMB_DIR / f"{photo_id // 1000:03d}" / f"{photo_id}.jpg"


def thumb_bytes(photo_id: int) -> bytes | None:
    """공개 썸네일 바이트: 캐시 적중 시 즉시 반환, 없으면 원본에서 생성.

    지도 팝업(appthumb:// 스킴 핸들러) 등 웹뷰 서빙에서 사용한다.
    """
    return _build_thumb(photo_id)


def _build_thumb(photo_id: int) -> bytes | None:
    tf = thumb_file(photo_id)
    try:
        if tf.exists() and tf.stat().st_size > 0:
            return tf.read_bytes()
    except OSError:
        pass
    conn = db.connect()
    try:
        row = conn.execute("SELECT path FROM photos WHERE id=?", (photo_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    if not media.make_thumb(row["path"], str(tf)):
        return None
    try:
        return tf.read_bytes()
    except OSError:
        return None


def _build_preview(photo_id: int, max_side: int) -> bytes | None:
    conn = db.connect()
    try:
        row = conn.execute("SELECT path FROM photos WHERE id=?", (photo_id,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    return media.load_preview_jpeg(row["path"], max_side)


class ThumbService(QObject):
    ready = Signal(int, bytes)          # photo_id, jpeg bytes
    preview_ready = Signal(int, int, bytes)  # photo_id, token, jpeg bytes

    def __init__(self, workers: int = 4, parent=None):
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="thumb")
        self._inflight: set[int] = set()
        self._preview_inflight: set[tuple[int, int]] = set()

    def request(self, photo_id: int):
        if photo_id in self._inflight:
            return
        self._inflight.add(photo_id)

        def work():
            try:
                data = _build_thumb(photo_id)
            except Exception:
                data = None
            self._inflight.discard(photo_id)
            if data:
                self.ready.emit(photo_id, data)

        self._pool.submit(work)

    def request_preview(self, photo_id: int, token: int, max_side: int = 1800):
        key = (photo_id, token)
        if key in self._preview_inflight:
            return
        self._preview_inflight.add(key)

        def work():
            try:
                data = _build_preview(photo_id, max_side)
            except Exception:
                data = None
            self._preview_inflight.discard(key)
            if data:
                self.preview_ready.emit(photo_id, token, data)

        self._pool.submit(work)

    def shutdown(self):
        self._pool.shutdown(wait=False, cancel_futures=True)
