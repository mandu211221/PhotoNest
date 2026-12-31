"""PhotoNest - 자동 업데이트 확인(GitHub Releases)과 설치

- GitHub Releases API 로 새 버전을 확인한다 (로그인·토큰 불필요).
- 릴리스가 아직 없는 경우(404)는 "업데이트 없음"으로 처리한다.
- 설치형: Setup exe 를 내려받아 실행한다. Inno Setup(CloseApplications=yes)이
  실행 중인 앱을 정리한 뒤 설치한다.
- 포터블: zip 을 내려받아 staging 폴더에 풀고, 앱이 끝난 뒤 파일을 교체하고
  다시 실행하는 배치 스크립트를 실행한다.
- 소스 실행/사용자 지정 데이터 폴더: 자기 교체가 불가능하므로 다운로드
  페이지(브라우저)만 연다.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

GITHUB_REPO = "mandu211221/PhotoNest"
RELEASES_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
USER_AGENT = "PhotoNest-Updater"
CHECK_TIMEOUT = 6          # 릴리스 확인(작은 JSON) 시간 제한(초)
DOWNLOAD_TIMEOUT = 30      # 파일 다운로드 소켓 시간 제한(초)

SETUP_ASSET_RE = re.compile(r"^PhotoNest-Setup-([0-9.]+)\.exe$", re.I)
PORTABLE_ASSET_RE = re.compile(r"^PhotoNest-Portable-([0-9.]+)-win64\.zip$", re.I)


# ------------------------------------------------------------------ 버전 비교
def parse_version(text: str) -> tuple:
    """'v1.2.3' · '1.2' → (1, 2, 3). 해석할 수 없으면 ()."""
    m = re.search(r"([0-9]+(?:\.[0-9]+)*)", text or "")
    if not m:
        return ()
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    """latest 가 current 보다 새 버전이면 True. 버전 형식이 이상하면 False."""
    a, b = parse_version(latest), parse_version(current)
    if not a or not b:
        return False
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b


# ------------------------------------------------------------------ 릴리스 조회
def fetch_latest_release(timeout: int = CHECK_TIMEOUT) -> dict | None:
    """최신 릴리스 정보를 반환한다.

    - 릴리스가 하나도 없으면(404) None — "업데이트 없음"으로 간주한다.
    - 네트워크/HTTP 오류는 예외를 던진다 (호출측에서 사용자에게 알릴지 정한다).
    """
    import urllib.error
    import urllib.request
    req = urllib.request.Request(RELEASES_API, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    assets = []
    for a in data.get("assets") or []:
        name = str(a.get("name") or "")
        url = str(a.get("browser_download_url") or "")
        if name and url:
            assets.append({"name": name, "url": url, "size": int(a.get("size") or 0)})
    return {
        "version": str(data.get("tag_name") or "").lstrip("vV"),
        "name": str(data.get("name") or ""),
        "body": str(data.get("body") or ""),
        "html_url": str(data.get("html_url") or RELEASES_PAGE),
        "assets": assets,
    }


def pick_asset(info: dict | None, mode: str) -> dict | None:
    """실행 형태에 맞는 다운로드 파일을 고른다. mode: installed / portable / 그 외"""
    assets = (info or {}).get("assets") or []
    pattern = SETUP_ASSET_RE if mode == "installed" else PORTABLE_ASSET_RE if mode == "portable" else None
    if pattern is None:
        return None
    for a in assets:
        if pattern.match(a.get("name") or ""):
            return a
    return None


# ------------------------------------------------------------------ 다운로드
def download(url: str, dest: Path, progress_cb=None, cancel_cb=None) -> Path:
    """파일을 내려받아 dest 에 저장한다(임시 파일 → 이름 변경).

    progress_cb(done_bytes, total_bytes) — total 이 0 이면 크기를 모른다.
    cancel_cb() 가 True 를 반환하면 즉시 중단하고 예외를 던진다.
    """
    import time
    import urllib.request
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as resp, open(tmp, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            last = 0.0
            while True:
                if cancel_cb and cancel_cb():
                    raise InterruptedError("cancelled")
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                now = time.time()
                if progress_cb and now - last >= 0.2:
                    last = now
                    progress_cb(done, total)
        tmp.replace(dest)
        return dest
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ------------------------------------------------------------------ 워커 스레드
class UpdateCheckWorker(QThread):
    """릴리스 확인을 백그라운드에서 수행한다. result: dict | None, failed: 오류 메시지"""
    result = Signal(object)
    failed = Signal(str)

    def run(self):
        try:
            self.result.emit(fetch_latest_release())
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class UpdateDownloadWorker(QThread):
    """업데이트 파일을 백그라운드에서 내려받는다."""
    progress = Signal(int, int)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, url: str, dest: Path, parent=None):
        super().__init__(parent)
        self.url = url
        self.dest = Path(dest)
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            p = download(self.url, self.dest, self.progress.emit, lambda: self._cancel)
            self.finished_ok.emit(str(p))
        except InterruptedError:
            self.failed.emit("다운로드를 취소했습니다")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


# ------------------------------------------------------------------ 설치 실행
def run_installed_update(setup_path: Path) -> None:
    """설치형: Setup exe 를 실행한다. Inno Setup 이 실행 중인 앱을 정리하고 설치한다."""
    setup_path = Path(setup_path)
    subprocess.Popen([str(setup_path)], cwd=str(setup_path.parent))


def run_portable_update(zip_path: Path, app_dir: Path, pid: int) -> Path:
    """포터블: zip 을 staging 에 풀고, 앱(pid)이 끝난 뒤 파일을 교체하고 재실행한다.

    실행한 배치 스크립트 경로를 반환한다. 데이터 폴더(data\\)는 zip 에 없으므로
    교체(/e, 강제 삭제 없음) 후에도 그대로 남는다.
    경로가 한글이더라도 배치 파일 자체는 ASCII 로 유지하고, 실제 경로는
    환경 변수로 전달한다(콘솔 코드 페이지 문제 회피).
    """
    zip_path = Path(zip_path)
    app_dir = Path(app_dir)
    staging = Path(tempfile.gettempdir()) / f"PhotoNest-update-{pid}"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(staging)
    src = staging / "PhotoNest"
    if not src.is_dir():
        src = staging          # zip 구조가 다른 경우 대비
    bat = staging / "update_run.bat"
    lines = [
        "@echo off",
        "setlocal",
        ":wait",
        'tasklist /FI "PID eq %PHOTONEST_UPD_PID%" /NH 2>nul | find "%PHOTONEST_UPD_PID%" >nul',
        "if errorlevel 1 goto install",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":install",
        'xcopy "%PHOTONEST_UPD_SRC%\\*" "%PHOTONEST_UPD_DST%\\" /e /y /q /i >nul',
        "if errorlevel 1 exit /b 1",
        'start "" "%PHOTONEST_UPD_DST%\\PhotoNest.exe"',
        "cd /d %SystemRoot%",
        'rmdir /s /q "%PHOTONEST_UPD_STAGE%" >nul 2>&1',
        "endlocal",
        "",
    ]
    bat.write_text("\r\n".join(lines), encoding="ascii")
    env = dict(os.environ)
    env.update({
        "PHOTONEST_UPD_PID": str(pid),
        "PHOTONEST_UPD_SRC": str(src),
        "PHOTONEST_UPD_DST": str(app_dir),
        "PHOTONEST_UPD_STAGE": str(staging),
    })
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen(["cmd", "/c", str(bat)], cwd=str(staging), creationflags=flags, env=env)
    return bat
