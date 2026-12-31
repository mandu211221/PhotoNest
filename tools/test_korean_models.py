# -*- coding: utf-8 -*-
"""한글(비-ASCII) 경로 AI 모델 로드 수정 검증.

배경: OpenCV dnn은 Windows에서 ANSI 코드페이지로 경로를 열어 한글 폴더 안의
ONNX 모델을 못 열었다("Can't read ONNX file ... parseFile"). ai._loadable_path가
비-ASCII 경로를 감지해 ASCII 임시 폴더로 복사한 뒤 로드하도록 우회.

검증 항목:
 1. _loadable_path: ASCII 경로 → 원본 그대로 반환
 2. _loadable_path: 한글 경로 → ASCII 임시 폴더 사본 반환, 내용 일치
 3. 한글 경로 모델로 FaceEngine / AnimalEngine 생성 성공 (수정 전에는 실패)
 4. 합성 이미지로 detect() 호출 예외 없음
 5. ASCII 경로(회귀): 엔진 생성 정상
"""
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np

import ai

PASS = FAIL = 0
def check(name: str, ok: bool, extra: str = ""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {extra}")


MODELS = ROOT / "models"
NAMES = [ai.YUNET_PATH.name, ai.SFACE_PATH.name, ai.YOLOX_PATH.name]

print("== 1) ASCII 경로 → 그대로 ==")
p = ai.YUNET_PATH
check("ascii passthrough", ai._loadable_path(p) == p)

print("== 2) 한글 경로 → ASCII 사본 ==")
ko_dir = Path(tempfile.mkdtemp(prefix="한글폴더_"))
try:
    for n in NAMES:
        shutil.copy2(MODELS / n, ko_dir / n)
    loaded = []
    for n in NAMES:
        lp = ai._loadable_path(ko_dir / n)
        loaded.append(lp)
        ok = lp.is_file() and lp.stat().st_size == (ko_dir / n).stat().st_size \
            and lp.read_bytes()[:8] == (ko_dir / n).read_bytes()[:8] \
            and str(lp).isascii()
        check(f"korean→ascii copy {n}", ok, str(lp))
    # 두 번째 호출은 캐시(재생성 없음) — 동일 경로 반환
    check("cached same path", ai._loadable_path(ko_dir / NAMES[0]) == loaded[0])

    print("== 3) 한글 경로로 엔진 생성 ==")
    orig = (ai.YUNET_PATH, ai.SFACE_PATH, ai.YOLOX_PATH)
    ai.YUNET_PATH, ai.SFACE_PATH, ai.YOLOX_PATH = (ko_dir / n for n in NAMES)
    try:
        fe = ai.FaceEngine()
        ae = ai.AnimalEngine()
        check("FaceEngine created", fe.detector is not None and fe.recognizer is not None)
        check("AnimalEngine created", ae.net is not None)

        print("== 4) 합성 이미지 detect 예외 없음 ==")
        rng = np.random.default_rng(42)
        img = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
        faces = fe.detect(img)
        animals = ae.detect(img)
        check("face detect runs", isinstance(faces, list))
        check("animal detect runs", isinstance(animals, list))
    except Exception as e:
        check("engine creation on korean path", False, repr(e)[:200])
    finally:
        ai.YUNET_PATH, ai.SFACE_PATH, ai.YOLOX_PATH = orig

    print("== 5) ASCII 경로 회귀 ==")
    try:
        fe2 = ai.FaceEngine()
        ae2 = ai.AnimalEngine()
        check("ASCII engines created", fe2.detector is not None and ae2.net is not None)
    except Exception as e:
        check("ASCII engines created", False, repr(e)[:200])
finally:
    shutil.rmtree(ko_dir, ignore_errors=True)

print(f"\nRESULT: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)