"""AI 모델(얼굴 검출·인식, 동물 검출)을 models/ 폴더에 내려받는다.

사용법:
    .venv\\Scripts\\python.exe tools\\download_models.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ai  # noqa: E402


def main() -> int:
    print("PhotoNest AI 모델 준비 중...", flush=True)
    if ai.models_present():
        print("이미 모든 모델이 있습니다:", ai.MODELS_DIR)
        return 0
    ok = ai.download_models(lambda msg: print(" -", msg, flush=True))
    if not ok:
        print("모델 다운로드에 실패했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.")
        print("필요한 파일:", ", ".join(ai.MODEL_URLS))
        return 1
    print("모델 준비 완료:", ai.MODELS_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
