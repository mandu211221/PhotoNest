# -*- coding: utf-8 -*-
"""PhotoNest v1.4.0 GitHub Release 생성 + 에셋 업로드 (일회성).

- 토큰은 `git credential fill` 로 확보한다(출력하지 않음).
- 에셋 이름은 앱의 업데이트 확인 패턴과 일치해야 한다:
  PhotoNest-Setup-1.4.0.exe / PhotoNest-Portable-1.4.0-win64.zip
- 크기와 SHA-256은 dist/ 파일을 실행 시점에 읽어 표에 채운다.
"""
import hashlib
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VERSION = "1.4.0"
TAG = f"v{VERSION}"
ASSETS = [
    ("PhotoNest-Setup-1.4.0.exe", "설치판 (Setup)"),
    ("PhotoNest-Portable-1.4.0-win64.zip", "포터블 (Portable)"),
]


def get_token() -> str:
    p = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
    )
    tok = None
    for line in p.stdout.splitlines():
        if line.startswith("password="):
            tok = line[len("password="):].strip()
    if not tok:
        raise SystemExit("TOKEN MISSING (git credential fill 실패)")
    return tok


def asset_table(dist: Path) -> str:
    rows = []
    for name, label in ASSETS:
        path = dist / name
        size = path.stat().st_size
        sha = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        rows.append(f"| `{name}` ({label}) | 약 {size / (1024 * 1024):.1f} MB | `{sha}` |")
    return "\n".join(rows)


def make_body(dist: Path) -> str:
    return f"""PhotoNest v{VERSION} 릴리스입니다.

## 새로 추가된 기능
- **라이브러리 폴더 관리 수동 스캔** — 사이드바의 **라이브러리 폴더** 대화상자에 폴더별 **[지금 스캔]**과 **[모두 스캔]**(등록된 모든 루트) 버튼을 추가했습니다. 누르면 대화상자가 닫히고 증분 스캔(새로 추가된 파일만 모음)이 시작되어 메인 창의 스캔 진행 배너를 바로 볼 수 있습니다. 등록한 폴더가 없으면 [모두 스캔]이 비활성화됩니다.

## 개선
- 회귀 테스트 전수 재검증(코어 E2E, UI 흐름, 신규 기능, 네트워크) 통과.
- 테스트 하네스(e2e_core)에서 백업/복구 워커 스레드 종료 시점의 경쟁 상태로 테스트가 조용히 죽던 문제를 수정했습니다.

## 설치 파일
| 파일 | 크기 | SHA-256 |
|---|---|---|
{asset_table(dist)}

코드 서명을 하지 않아 Windows SmartScreen 경고가 표시될 수 있습니다. 더 자세한 사용법과 변경 내역은 저장소의 README를 참고하세요."""


def main() -> None:
    tok = get_token()
    headers_base = {
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "User-Agent": "PhotoNest-Updater",
    }

    api = "https://api.github.com/repos/mandu211221/PhotoNest/releases"
    try:
        payload = json.dumps({
            "tag_name": TAG,
            "name": f"PhotoNest v{VERSION}",
            "body": make_body(Path(__file__).resolve().parent.parent / "dist"),
            "draft": False,
            "prerelease": False,
        }).encode("utf-8")
        req = urllib.request.Request(api, data=payload, headers={
            **headers_base,
            "Content-Type": "application/json",
        })
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code != 422:
            print("CREATE FAILED:", e.code, e.read().decode("utf-8", "replace"),
                  file=sys.stderr, flush=True)
            raise
        # 이미 존재하는 릴리스면 태그로 조회해 재사용한다
        req = urllib.request.Request(api + "/tags/" + TAG, headers=headers_base)
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
    rid = data["id"]
    # upload_url 은 '.../assets{?name,label}' 형태 — 경로 부분만 쓰고 쿼리는 직접 붙인다
    upload_base = data["upload_url"].split("{", 1)[0].rstrip("/")
    print("RELEASE ID:", rid, flush=True)
    print("HTML URL:", data["html_url"], flush=True)
    print("TAG:", data["tag_name"], flush=True)

    dist = Path(__file__).resolve().parent.parent / "dist"
    for name, label in ASSETS:
        path = dist / name
        size = path.stat().st_size
        print("UPLOADING", name, f"({size:,} bytes) ...", flush=True)
        url = (upload_base
               + "?name=" + urllib.parse.quote(name)
               + "&label=" + urllib.parse.quote(label))
        with open(path, "rb") as f:
            req = urllib.request.Request(url, data=f, headers={
                **headers_base,
                "Content-Type": "application/octet-stream",
                # 파일 객체 본문은 Content-Length 가 없으면 chunked 로 보내져
                # GitHub 가 거부한다("Bad Content-Length") — 명시적으로 지정한다
                "Content-Length": str(size),
            }, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=900) as r:
                    res = json.loads(r.read().decode("utf-8"))
                    print("  OK:", res["name"], f'({res["size"]:,} bytes)',
                          res["browser_download_url"], flush=True)
            except urllib.error.HTTPError as e:
                print("  UPLOAD FAILED:", e.code,
                      e.read().decode("utf-8", "replace")[:500],
                      file=sys.stderr, flush=True)
                raise
    print("RELEASE_DONE", flush=True)


if __name__ == "__main__":
    sys.exit(main())