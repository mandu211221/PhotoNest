# -*- coding: utf-8 -*-
"""PhotoNest v1.4.1 GitHub Release 생성 + 에셋 업로드 (일회성).

- 토큰은 `git credential fill` 로 확보한다(출력하지 않음).
- 에셋 이름은 앱의 업데이트 확인 패턴과 일치해야 한다:
  PhotoNest-Setup-1.4.1.exe / PhotoNest-Portable-1.4.1-win64.zip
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

VERSION = "1.4.1"
TAG = f"v{VERSION}"
ASSETS = [
    ("PhotoNest-Setup-1.4.1.exe", "설치판 (Setup)"),
    ("PhotoNest-Portable-1.4.1-win64.zip", "포터블 (Portable)"),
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
    return f"""PhotoNest v{VERSION} 릴리스입니다. (v1.4.0의 버그 수정 릴리스)

## 수정
- **한글(비-ASCII) 경로에서 AI 분석 실패** — OpenCV가 Windows에서 ANSI 코드페이지로 경로를 열어, 포터블을 한글 폴더(예: 바탕 화면)에 압축 풀면 `Can't read ONNX file` 오류로 사람·동물 분석이 실패했습니다. 이제 모델 경로에 한글 등 비-ASCII 문자가 있으면 ASCII 임시 폴더로 복사한 사본을 로드합니다. 어느 폴더에 놓든 사람·동물 분석이 정상 동작합니다.
  - 검증: 한글 폴더에 압축 해제한 포터블로 30장 스캔 + AI 분석(얼굴·인물·동물) 스모크 통과, 전용 테스트 10개 항목 및 회귀 테스트(신규 기능·코어 E2E) 통과.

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