"""PhotoNest - 네트워크 경로(UNC) 인식·정규화와 접근 오류 설명."""
from __future__ import annotations

import os
import re

_IPV4_RE = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_DOTTED_HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}$")


def normalize_path(path: str) -> str:
    """폴더 경로를 저장·비교용으로 정규화한다.

    - 따옴표/양끝 공백 제거, 슬래시를 역슬래시로 통일
    - smb://host/share → \\\\host\\share
    - UNC는 서버·공유 폴더 이름을 소문자로 (Windows SMB는 대소문자 구분 없음)
    - 드라이브 문자는 대문자로
    """
    s = (path or "").strip().strip('"\'')
    if not s:
        return ""
    low = s.lower()
    if low.startswith("smb://"):
        s = "\\\\" + s[6:].lstrip("/\\")
    elif low.startswith("smb:\\") or low.startswith("smb:/"):
        s = "\\\\" + s[4:].lstrip("/\\")
    s = s.replace("/", "\\")
    if s.startswith("\\\\"):
        parts = [p for p in s[2:].split("\\") if p]
        if not parts:
            return ""
        if len(parts) >= 2:
            parts[0] = parts[0].lower()
            parts[1] = parts[1].lower()
        return "\\\\" + "\\".join(parts)
    if len(s) >= 2 and s[1] == ":" and s[0].isalpha():
        drive = s[:2].upper()
        rest = s[2:].strip("\\")
        if not rest:
            return drive + "\\"
        return os.path.normpath(drive + "\\" + rest)
    return os.path.normpath(s)


def split_unc(path: str) -> tuple[str, str, str]:
    """UNC 경로를 (서버, 공유 폴더, 하위 경로)로 나눈다. UNC가 아니면 빈 문자열."""
    s = normalize_path(path)
    if not s.startswith("\\\\"):
        return "", "", ""
    parts = [p for p in s[2:].split("\\") if p]
    if not parts:
        return "", "", ""
    host = parts[0]
    share = parts[1] if len(parts) >= 2 else ""
    sub = "\\".join(parts[2:]) if len(parts) >= 3 else ""
    return host, share, sub


def _valid_host(host: str) -> bool:
    if not host or not _HOST_RE.match(host):
        return False
    if _IPV4_RE.match(host):
        return all(0 <= int(x) <= 255 for x in host.split("."))
    return True


def parse_network_input(text: str, default_share: str = "photo",
                        known_hosts: tuple[str, ...] | list[str] = ()) -> str | None:
    """검색창 입력이 네트워크 주소면 UNC 경로로 바꿔 돌려주고, 아니면 None.

    지원하는 입력:
      \\\\NAS\\photo, \\\\NAS\\photo\\2024, //NAS/photo, smb://NAS/photo
      \\\\NAS  (공유 폴더 생략 → default_share)
      192.168.0.10, 192.168.0.10/photo, nas.local/photo
      설정에 저장된 NAS 주소로 시작하는 짧은 주소 (예: nas/photo)
    """
    raw = (text or "").strip().strip('"\'')
    if not raw:
        return None
    default = (default_share or "photo").strip().strip("\\/") or "photo"

    low = raw.lower()
    if low.startswith(("\\\\", "//", "smb://", "smb:\\")):
        unc = normalize_path(raw)
        host, share, _sub = split_unc(unc)
        if not share and host and _valid_host(host):
            return f"\\\\{host.lower()}\\{default.lower()}"
        if not _valid_host(host) or not share:
            return None
        return f"\\\\{host.lower()}\\" + "\\".join([share.lower()] + ([_sub] if _sub else []))

    s = raw.replace("/", "\\")
    parts = [p for p in s.split("\\") if p]
    if not parts:
        return None
    host = parts[0]
    if ":" in host:
        host = host.split(":", 1)[0]
    host_l = host.lower()
    known = {h.strip().lower() for h in known_hosts if h and h.strip()}
    is_net = bool(_IPV4_RE.match(host)) or bool(_DOTTED_HOST_RE.match(host)) or host_l in known
    if not is_net or not _valid_host(host):
        return None
    share = parts[1] if len(parts) >= 2 else ""
    sub = "\\".join(parts[2:]) if len(parts) >= 3 else ""
    if not share:
        share = default
    if " " in share or not share:
        return None
    out = f"\\\\{host_l}\\{share.lower()}"
    if sub:
        out += "\\" + sub
    return out


def looks_like_network_input(text: str, default_share: str = "photo",
                             known_hosts: tuple[str, ...] | list[str] = ()) -> str | None:
    """검색창에 입력 중인 값이 네트워크 주소로 보이면 UNC 경로를 돌려준다.

    입력 중에는 일반 검색(예: 'Sony', '가족여행', '제주도/바다')을 방해하지 않도록
    명시적 UNC 접두사, IP/도메인 형태의 호스트, 또는 '/'·'\\'로 구분된 NAS 주소만 인정한다.
    """
    raw = (text or "").strip().strip('"\'')
    if not raw:
        return None
    low = raw.lower()
    if low.startswith(("\\\\", "//", "smb://", "smb:\\")):
        return parse_network_input(raw, default_share, known_hosts)
    if " " in raw:
        return None
    s = raw.replace("/", "\\")
    parts = [p for p in s.split("\\") if p]
    if not parts:
        return None
    host = parts[0].split(":", 1)[0]
    known = {h.strip().lower() for h in known_hosts if h and h.strip()}
    if _IPV4_RE.match(host) or _DOTTED_HOST_RE.match(host) or host.lower() in known:
        return parse_network_input(raw, default_share, known_hosts)
    return None


def friendly_path_error(path: str, err: BaseException | None = None) -> str:
    """폴더 접근 실패 원인을 사용자에게 보여 줄 짧은 문장으로 바꾼다."""
    winerr = getattr(err, "winerror", None) if err is not None else None
    reason = ""
    if winerr is not None:
        if winerr == 5:
            reason = "접근 권한이 없습니다. NAS 계정과 공유 폴더 권한을 확인하세요"
        elif winerr in (2, 3):
            reason = "폴더를 찾을 수 없습니다"
        elif winerr in (53, 67):
            reason = "네트워크 경로를 찾을 수 없습니다. NAS 주소와 공유 폴더 이름을 확인하세요"
        elif winerr in (64, 1203, 1231):
            reason = "네트워크 이름을 찾을 수 없습니다. NAS가 켜져 있고 같은 네트워크에 있는지 확인하세요"
        elif winerr in (86, 1326):
            reason = "NAS 로그인에 실패했습니다. 파일 탐색기에서 계정을 확인하거나 Windows 자격 증명을 저장하세요"
        elif winerr == 1219:
            reason = "같은 NAS에 다른 계정으로 이미 연결되어 있습니다. 기존 연결을 끊거나 탐색기에서 접속한 뒤 다시 시도하세요"
        elif winerr in (1200, 1208, 1232, 1222):
            reason = "네트워크 연결에 실패했습니다. NAS 주소와 네트워크 상태를 확인하세요"
    if not reason and err is not None:
        if isinstance(err, PermissionError):
            reason = "접근 권한이 없습니다. NAS 계정과 공유 폴더 권한을 확인하세요"
        elif isinstance(err, FileNotFoundError):
            reason = "폴더를 찾을 수 없습니다"
        elif isinstance(err, TimeoutError):
            reason = "응답이 없습니다. 네트워크 상태를 확인하세요"
        else:
            reason = str(getattr(err, "strerror", "") or err) or "폴더에 접근할 수 없습니다"
    if not reason:
        reason = "폴더에 접근할 수 없습니다"
    return f"{reason} — {path}"
