# -*- mode: python ; coding: utf-8 -*-
"""PhotoNest Windows 배포용 PyInstaller spec (onedir).

빌드는 tools/build_release.py 로 실행한다.
  - 읽기 전용 자원: models/*.onnx, photonest.png  → _internal 안에 포함
  - 이미지 디코더 DLL: pillow-heif, pillow-jxl, rawpy, opencv
"""
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(ROOT))
from version import VERSION  # noqa: E402

SP = Path(sys.prefix) / "Lib" / "site-packages"
# 일부 환경에서는 site-packages 가 다른 위치일 수 있으므로 실제 패키지 위치로 보정
import pillow_jxl  # noqa: E402

SP = Path(pillow_jxl.__file__).resolve().parent.parent

datas = [
    (str(ROOT / "models" / "mobilenetv2-7.onnx"), "models"),
    (str(ROOT / "models" / "MobileNet-LICENSE.txt"), "models"),
    (str(ROOT / "models" / "face_detection_yunet_2023mar.onnx"), "models"),
    (str(ROOT / "models" / "face_recognition_sface_2021dec.onnx"), "models"),
    (str(ROOT / "models" / "object_detection_yolox_2022nov.onnx"), "models"),
    (str(ROOT / "photonest.png"), "."),
]

binaries = []
# pillow-heif: 휠이 DLL 을 site-packages 루트에 두고, 패키지가 그 폴더를 DLL 경로로 추가한다.
for n in os.listdir(SP):
    low = n.lower()
    if low.endswith(".dll") and low.startswith(("libheif", "libde265", "libx265", "libgcc", "libstdc++", "libwinpthread")):
        binaries.append((str(SP / n), "."))
# pillow-jxl: 패키지가 pillow_jxl_plugin.libs 폴더를 DLL 경로로 추가한다.
jxl_libs = SP / "pillow_jxl_plugin.libs"
if jxl_libs.is_dir():
    for n in os.listdir(jxl_libs):
        if n.lower().endswith(".dll"):
            binaries.append((str(jxl_libs / n), "pillow_jxl_plugin.libs"))
# rawpy: raw_r.dll, vcomp140.dll 이 rawpy 패키지 폴더에 있어야 한다.
for src, dst in collect_dynamic_libs("rawpy"):
    binaries.append((src, "rawpy"))
# opencv: ffmpeg 동영상 DLL 등
for src, dst in collect_dynamic_libs("cv2"):
    binaries.append((src, "cv2"))

hiddenimports = [
    "smoke",
    "mapthumb",
    "pillow_heif",
    "pillow_jxl",
    "rawpy",
    "cv2",
    "PIL.Image",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
]

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
    optimize=0,
)


def _keep(entry) -> bool:
    """배포에 필요 없는 디버그용/다국어 Chromium 자원을 뺀다."""
    dest = entry[0].replace("\\", "/").lower()
    base = dest.rsplit("/", 1)[-1]
    if base.endswith(".debug.pak") or base == "v8_context_snapshot.debug.bin":
        return False
    if "/qtwebengine_locales/" in dest and base not in ("en-us.pak", "ko.pak"):
        return False
    return True


a.datas = [e for e in a.datas if _keep(e)]
a.binaries = [e for e in a.binaries if _keep(e)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PhotoNest",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "photonest.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PhotoNest",
)
