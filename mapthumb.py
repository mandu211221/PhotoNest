"""PhotoNest - 지도 팝업 썸네일 서빙 (appthumb:// 커스텀 URL 스킴)

Leaflet 팝업의 <img src="appthumb://t/<사진id>"> 요청을 로컬 썸네일 캐시에서
즉시 응답한다. 캐시에 썸네일이 없으면 원본에서 생성한다.

사용 순서:
  1) register_scheme()        - 웹 엔진 초기화(QApplication/첫 QWebEngineView 생성) 전에 1회
  2) install_handler(profile) - QWebEngineView 생성 후 프로필에 설치
"""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWebEngineCore import (QWebEngineUrlRequestJob, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)

SCHEME = b"appthumb"

_registered = False
_handler = None
# 요청이 진행되는 동안 QBuffer 수명을 보장한다(응답 완료 후 회수분은 잘라낸다).
_keepalive: list = []
_KEEP_MAX = 512


def register_scheme() -> bool:
    """커스텀 스킴 등록. 웹 엔진 초기화 전에 호출해야 하며, 중복 호출은 무해하다."""
    global _registered
    if _registered:
        return True
    try:
        s = QWebEngineUrlScheme(SCHEME)
        # SecureScheme: https(origin) 페이지에서도 mixed content 차단 없이 이미지를 불러오게 한다
        s.setFlags(QWebEngineUrlScheme.SecureScheme)
        QWebEngineUrlScheme.registerScheme(s)
        _registered = True
    except Exception:
        _registered = False
    return _registered


class ThumbSchemeHandler(QWebEngineUrlSchemeHandler):
    """appthumb://t/<photo_id> 요청을 썸네일 JPEG 바이트로 응답한다.

    Qt 6.10+ 시그니처: requestStarted(QWebEngineUrlRequestJob *job) 1개 인자.
    """

    def requestStarted(self, job):
        try:
            pid = int(job.requestUrl().path().strip("/"))
        except Exception:
            job.fail(QWebEngineUrlRequestJob.Error.UrlInvalid)
            return
        import thumbs  # 순환 임포트 방지를 위해 지연 로드
        try:
            data = thumbs.thumb_bytes(pid)
        except Exception:
            data = None
        if not data:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        buf = QBuffer()
        buf.setData(data)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        _keepalive.append(buf)
        if len(_keepalive) > _KEEP_MAX:
            del _keepalive[: len(_keepalive) - _KEEP_MAX]
        job.reply(b"image/jpeg", buf)


def install_handler(profile) -> bool:
    """QWebEngineProfile 에 스킴 핸들러를 설치한다. 스킴 미등록이면 False."""
    global _handler
    if not _registered:
        return False
    try:
        if _handler is None:
            _handler = ThumbSchemeHandler()
        profile.installUrlSchemeHandler(SCHEME, _handler)
        return True
    except Exception:
        return False