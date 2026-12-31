# -*- coding: utf-8 -*-
"""v1.4.0 릴리스 검증: 앱의 업데이트 확인 로직이 릴리스를 올바르게 인식하는지."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import urllib.request

import update

info = update.fetch_latest_release()
if info is None:
    print("FAIL: latest release not found (404)")
    sys.exit(1)

print("LATEST:", info["version"], "|", info["name"])
print("URL:", info["html_url"])
print("ASSETS:", [(a["name"], a["size"]) for a in info["assets"]])

inst = update.pick_asset(info, "installed")
port = update.pick_asset(info, "portable")
print("INSTALLED PICK:", inst["name"] if inst else None)
print("PORTABLE PICK:", port["name"] if port else None)

print("NEWER VS 1.3.0:", update.is_newer(info["version"], "1.3.0"))
print("NEWER VS 1.4.0:", update.is_newer(info["version"], "1.4.0"))

# 다운로드 URL HEAD 확인(둘 다 200 + 크기 일치)
for a in (inst, port):
    req = urllib.request.Request(a["url"], method="HEAD")
    with urllib.request.urlopen(req, timeout=30) as r:
        print("HEAD", a["name"], "->", r.status, r.headers.get("Content-Length"))

ok = (info["version"] == "1.4.0" and inst is not None and port is not None
      and inst["name"] == "PhotoNest-Setup-1.4.0.exe"
      and port["name"] == "PhotoNest-Portable-1.4.0-win64.zip"
      and update.is_newer(info["version"], "1.3.0")
      and not update.is_newer(info["version"], "1.4.0"))
print("VERIFY_OK" if ok else "VERIFY_FAIL")