"""PhotoNest Windows 배포 빌드: 포터블 zip + 설치 프로그램(exe).

사용법 (프로젝트 폴더에서):
    .venv\\Scripts\\python.exe tools\\build_release.py
    .venv\\Scripts\\python.exe tools\\build_release.py --skip-installer

준비물:
    pip install -r requirements-build.txt   (PyInstaller)
    Inno Setup 6.7+ 또는 7.x  (없으면 설치 프로그램 단계만 건너뛴다)

결과물 (dist/):
    PhotoNest\\                                 PyInstaller onedir 빌드
    PhotoNest-Portable-<버전>-win64.zip        포터블(압축 해제 후 PhotoNest.exe 실행, 데이터는 exe 옆 data\\)
    PhotoNest-Setup-<버전>.exe                 설치 프로그램(시작 메뉴·바탕 화면 바로 가기, 데이터는 %LOCALAPPDATA%\\PhotoNest)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from version import APP_NAME, VERSION  # noqa: E402

DIST = ROOT / "dist"
BUILD = ROOT / "build"
PACKAGING = ROOT / "packaging"
ISS = PACKAGING / "installer.iss"


def mb(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB"


def write_version_info() -> Path:
    parts = (VERSION.split(".") + ["0", "0", "0", "0"])[:4]
    quad = ", ".join(str(int(p)) for p in parts)
    text = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({quad}),
    prodvers=({quad}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [StringStruct('CompanyName', '{APP_NAME}'),
         StringStruct('FileDescription', '{APP_NAME} - 사진 관리'),
         StringStruct('FileVersion', '{VERSION}'),
         StringStruct('InternalName', '{APP_NAME}'),
         StringStruct('LegalCopyright', '{APP_NAME}'),
         StringStruct('OriginalFilename', '{APP_NAME}.exe'),
         StringStruct('ProductName', '{APP_NAME}'),
         StringStruct('ProductVersion', '{VERSION}')])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    p = PACKAGING / "version_info.txt"
    p.write_text(text, encoding="utf-8")
    return p


def ensure_utf8_bom(p: Path) -> None:
    raw = p.read_text(encoding="utf-8-sig")
    p.write_bytes(b"\xef\xbb\xbf" + raw.encode("utf-8"))


def run_pyinstaller() -> Path:
    for req in ("models/face_detection_yunet_2023mar.onnx", "models/face_recognition_sface_2021dec.onnx",
                "models/object_detection_yolox_2022nov.onnx", "models/mobilenetv2-7.onnx",
                "models/MobileNet-LICENSE.txt", "photonest.ico", "photonest.png"):
        if not (ROOT / req).exists():
            raise SystemExit(f"빌드에 필요한 파일이 없습니다: {req}")
    write_version_info()
    ensure_utf8_bom(ISS)
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"),
        str(PACKAGING / "PhotoNest.spec"),
    ]
    print("== PyInstaller 빌드 ==", flush=True)
    t = time.time()
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        raise SystemExit("PyInstaller 빌드 실패")
    exe = DIST / "PhotoNest" / "PhotoNest.exe"
    if not exe.exists():
        raise SystemExit(f"빌드 결과물이 없습니다: {exe}")
    print(f"   완료: {exe}  ({time.time() - t:.0f}초)", flush=True)
    return DIST / "PhotoNest"


def make_portable(build_dir: Path) -> Path:
    print("== 포터블 zip 생성 ==", flush=True)
    stage_root = BUILD / "portable"
    stage = stage_root / "PhotoNest"
    if stage_root.exists():
        shutil.rmtree(stage_root)
    shutil.copytree(build_dir, stage)
    (stage / "portable.flag").write_text(
        "이 파일이 있으면 PhotoNest는 데이터(카탈로그·썸네일·백업)를 이 폴더 옆의 data 폴더에 저장합니다.\r\n"
        "이 파일을 지우면 데이터는 %LOCALAPPDATA%\\PhotoNest\\data 에 저장됩니다.\r\n",
        encoding="utf-8-sig",
    )
    if (ROOT / "README.md").exists():
        shutil.copy2(ROOT / "README.md", stage / "README.md")
    out = DIST / f"{APP_NAME}-Portable-{VERSION}-win64.zip"
    if out.exists():
        out.unlink()
    t = time.time()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for root, _dirs, files in os.walk(stage):
            for f in files:
                full = Path(root) / f
                arc = Path("PhotoNest") / full.relative_to(stage)
                z.write(full, arc.as_posix())
    print(f"   완료: {out}  ({mb(out.stat().st_size)}, {time.time() - t:.0f}초)", flush=True)
    return out


def find_iscc() -> Path | None:
    env = os.environ.get("INNO_SETUP_ISCC", "").strip()
    cands = []
    if env:
        cands.append(Path(env))
    local = os.environ.get("LOCALAPPDATA", "")
    for base in [local, r"C:\Program Files (x86)", r"C:\Program Files"]:
        if not base:
            continue
        for ver in ("Inno Setup 7", "Inno Setup 6"):
            cands.append(Path(base) / "Programs" / ver / "ISCC.exe")
            cands.append(Path(base) / ver / "ISCC.exe")
    for c in cands:
        if c.exists():
            return c
    return None


def make_installer() -> Path | None:
    iscc = find_iscc()
    if iscc is None:
        print("== 설치 프로그램: Inno Setup(ISCC.exe)을 찾지 못해 건너뜁니다 ==", flush=True)
        return None
    ensure_utf8_bom(ISS)
    out = DIST / f"{APP_NAME}-Setup-{VERSION}.exe"
    if out.exists():
        out.unlink()
    print(f"== 설치 프로그램 생성 ({iscc}) ==", flush=True)
    t = time.time()
    r = subprocess.run([str(iscc), f"/DMyAppVersion={VERSION}", str(ISS)], cwd=str(ROOT))
    if r.returncode != 0 or not out.exists():
        raise SystemExit("Inno Setup 컴파일 실패")
    print(f"   완료: {out}  ({mb(out.stat().st_size)}, {time.time() - t:.0f}초)", flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-installer", action="store_true", help="설치 프로그램(exe) 생성을 건너뛴다")
    ap.add_argument("--skip-portable", action="store_true", help="포터블 zip 생성을 건너뛴다")
    ap.add_argument("--only-portable", action="store_true", help="PyInstaller 빌드를 건너뛰고 기존 dist/PhotoNest로 zip만 만든다")
    args = ap.parse_args()

    DIST.mkdir(exist_ok=True)
    BUILD.mkdir(exist_ok=True)
    build_dir = DIST / "PhotoNest"
    if not args.only_portable:
        build_dir = run_pyinstaller()
    outs = []
    if not args.skip_portable:
        outs.append(make_portable(build_dir))
    if not args.skip_installer:
        inst = make_installer()
        if inst:
            outs.append(inst)
    print("\n== 결과물 ==", flush=True)
    for p in outs:
        print(f"  {p}  ({mb(p.stat().st_size)})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
