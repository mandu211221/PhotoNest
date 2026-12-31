# -*- coding: utf-8 -*-
"""한글 경로 모델 로드 재현 테스트.
가설: OpenCV dnn이 ANSI 코드페이지로 경로를 열어 한글 폴더 경로에서 로드 실패.
"""
import shutil
import sys
import tempfile
from pathlib import Path

import cv2

NAMES = [
    "face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx",
    "object_detection_yolox_2022nov.onnx",
]
SRC_DIR = Path(
    r"C:\Users\zerow\OneDrive\바탕 화면"
    r"\PhotoNest-Portable-1.4.0-win64\PhotoNest\_internal\models")

print("opencv:", cv2.__version__)
print("SRC_DIR:", SRC_DIR, "exists:", SRC_DIR.is_dir())

results = {}

# 1) 한글 경로 직접 로드
for n in NAMES:
    p = SRC_DIR / n
    try:
        if "yunet" in n:
            cv2.FaceDetectorYN.create(str(p), "", (320, 320))
        elif "sface" in n:
            cv2.FaceRecognizerSF.create(str(p), "")
        else:
            cv2.dnn.readNet(str(p))
        results[n] = "DIRECT_OK"
    except Exception as e:
        results[n] = f"DIRECT_FAIL: {str(e)[:200]}"

# 2) ASCII 임시 경로로 복사 후 로드
tmp = Path(tempfile.mkdtemp(prefix="pn_ascii_"))
for n in NAMES:
    p2 = tmp / n
    shutil.copy2(SRC_DIR / n, p2)
    try:
        if "yunet" in n:
            cv2.FaceDetectorYN.create(str(p2), "", (320, 320))
        elif "sface" in n:
            cv2.FaceRecognizerSF.create(str(p2), "")
        else:
            cv2.dnn.readNet(str(p2))
        results[n + " [ascii copy]"] = "OK"
    except Exception as e:
        results[n + " [ascii copy]"] = f"FAIL: {str(e)[:200]}"

for k, v in results.items():
    print(f"{k}: {v}")

shutil.rmtree(tmp, ignore_errors=True)
any_fail = any("FAIL" in v for v in results.values())
print("REPRO", "CONFIRMED" if any_fail else "NOT_REPRODUCED")