# PhotoNest 1.4.2

사람과 동물의 오분류를 줄이기 위해 얼굴과 동물 후보를 한 번 더 검사합니다. 기존 분석 기록은 그대로 유지됩니다. **동물 → 종류 → 사진 선택 → 동물 종류 수정**에서 선택한 사진의 해당 분류를 변경하거나 제거할 수 있습니다. 잘못 묶인 인물 카드는 **… → 숨기기**로 감출 수 있습니다. 전체 분석 결과를 초기화하면 직접 수정한 분류와 인물 이름도 지워집니다.

**v1.4.1 포터블에서 업데이트:** 이전 버전의 자동 교체 과정이 무한 대기할 수 있습니다. 분석을 중지하고 앱을 종료한 뒤 기존 `data` 폴더를 별도로 백업하세요. 새 압축 파일을 별도 위치에 풀고, 그 안의 `PhotoNest` 폴더 내용을 기존 `PhotoNest.exe`가 있는 폴더에 덮어쓰세요. 기존 `data` 폴더는 삭제하지 마세요.

Windows용 로컬 사진 정리 프로그램입니다. Immich 같은 둘러보기 화면에 어두운 글래스 스타일을 입혔고, 사진은 PC 안에서만 처리됩니다. 사진·태그·사람 이름 같은 정보는 SQLite 카탈로그에, 원본 사진은 기존 폴더 그대로 둡니다.

- 10만 장 이상을 염두에 둔 가상화 타임라인(화면에 보이는 타일만 그림)
- 사람(얼굴 클러스터링)과 동물(개·고양이·새·말·양·소·코끼리·곰·얼룩말·기린) 자동 분류
- 완전 중복(SHA-256)과 비슷한 사진(dHash) 찾기, 삭제 대신 격리 폴더로 이동
- GPS 지도, 라이브 포토, 태그·즐겨찾기
- 지도 마커 팝업에 사진 썸네일 표시(로컬 썸네일 캐시를 앱 내부 URL로 서빙)
- 시놀로지 NAS(SMB/UNC) 원본 백업·복구와 카탈로그(zip) 백업·복구
- 스캔 병렬화(파일 stat·메타데이터 읽기를 워커 풀로 — 로컬 기준 약 4.6배 빨라짐)
- GitHub Releases 기반 자동 업데이트 확인·교체(설치판·포터블), 설정 백업·복원

## 화면

| 사진 타임라인 | 뷰어 |
| --- | --- |
| ![사진 타임라인](docs/screenshots/photos.png) | ![뷰어](docs/screenshots/viewer.png) |

| 사람 | 지도 |
| --- | --- |
| ![사람](docs/screenshots/people.png) | ![지도](docs/screenshots/map.png) |

중복 정리 화면: [docs/screenshots/duplicates.png](docs/screenshots/duplicates.png)

## 주요 기능

| 영역 | 내용 |
| --- | --- |
| 라이브러리 | 폴더(로컬 디스크, NAS UNC 경로) 추가·제거(사이드바 **라이브러리 폴더** 버튼 또는 설정 페이지), 검색창에 네트워크 주소(`\\NAS\photo`, `smb://NAS/photo`, `192.168.0.10/photo` 등) 입력 후 Enter로 연결, 백그라운드 스캔과 상단 진행 배너(단계·진행 수·경로·경과 시간·중지·닫기), 스캔 중 추가한 폴더 자동 이어서 스캔, 접근 오류 원인 표시(기존 사진 누락 처리 없음), 중단 후 이어하기, 바뀐 파일만 증분 갱신. **라이브러리 폴더** 관리 대화상자에서 폴더별 **[지금 스캔]**과 **[모두 스캔]**으로 수동 재스캔 실행. 스캔은 파일 stat·메타데이터 읽기를 병렬 워커 풀로 처리해 로컬 기준 약 4.6배, 네트워크(NAS) 폴더일수록 더 빠르게 동작 |
| 둘러보기 | 날짜별 타임라인(세로·가로 사진 모두 종횡비 유지 중앙 크롭), 검색(파일 이름·태그·카메라·경로), 즐겨찾기, 태그, 사람, 동물, 뷰어(확대·이동·정보·탐색기 열기) |
| 정리 | 완전 중복과 유사 중복 그룹, 추천 선택, 선택 항목을 `data/quarantine/<시각>/`으로 이동하고 `manifest.json`에 원래 경로 기록(자동 삭제 없음) |
| 지도 | GPS가 있는 사진을 어두운 지도에 클러스터 마커로 표시, 마커를 누르면 사진 썸네일과 파일 이름·촬영 시각·좌표 말풍선 표시(썸네일은 로컬 캐시에서 즉시 응답, 썸네일이 없으면 원본에서 생성) |
| AI 분석 | YuNet 얼굴 검출 + SFace 임베딩으로 같은 사람 묶기, YOLOX로 사람과 동물 영역 검출, MobileNetV2로 개·고양이 재확인. 모델은 로컬 ONNX라 오프라인 동작 |
| 백업·복구 | 카탈로그(DB + 얼굴 크롭)를 zip으로 백업/복원, 원본 사진을 NAS 등으로 SHA-256 검증하며 증분 백업/복구(중단 후 이어하기) |
| 업데이트 | GitHub Releases에서 새 버전 자동 확인(시작 시, 설정에서 끌 수 있음)과 **지금 확인** 버튼. 설치판은 새 Setup을 내려받아 실행하고, 포터블은 zip을 받아 파일을 교체한 뒤 재실행 |
| 설정 | 시놀로지 NAS 주소·공유 폴더·하위 폴더(전체 UNC 경로 붙여넣기 가능), 연결 테스트, 라이브러리 폴더별 스캔 상태·오류·다시 스캔·제거, 백업 경로, 유사 중복 민감도, AI 상태 확인과 초기화, 자동 업데이트 확인 토글, 설정 JSON 내보내기·불러오기 |

## 배포판 받아서 실행하기 (Python 불필요)

`dist\` 폴더에 두 가지 배포판이 있습니다. 둘 다 Python이나 인터넷 연결 없이 실행되며, AI 모델 4종이 안에 들어 있습니다. 지도 타일만 인터넷이 필요합니다.

| 파일 | 크기 | 설명 |
| --- | --- | --- |
| `PhotoNest-Setup-1.4.2.exe` | 약 263 MB | 설치 프로그램. 시작 메뉴와 바탕 화면에 바로 가기를 만들고 제거 프로그램을 등록합니다. |
| `PhotoNest-Portable-1.4.2-win64.zip` | 약 349 MB | 포터블. 압축을 풀고 `PhotoNest\PhotoNest.exe`만 실행하면 됩니다. |

### 설치판

1. `PhotoNest-Setup-1.4.2.exe`를 실행합니다. 관리자 권한(UAC) 없이 현재 사용자 폴더 `%LOCALAPPDATA%\Programs\PhotoNest`에 설치됩니다.
2. 마법사는 한국어로 표시되며, 설치가 끝나면 PhotoNest를 바로 실행할 수 있습니다. 설치 마법사와 제어판의 프로그램 목록에는 버전 1.4.2가 표시됩니다.
3. 데이터(카탈로그·썸네일·백업·격리 파일)는 `%LOCALAPPDATA%\PhotoNest\data`에 저장됩니다. 설치 폴더는 읽기 전용으로 두고 데이터는 사용자 폴더에 따로 둡니다.
4. 제거해도 `%LOCALAPPDATA%\PhotoNest\data`의 데이터는 지워지지 않습니다. 완전히 지우려면 이 폴더를 직접 삭제하세요.

### 포터블

1. zip 압축을 아무 폴더에 풉니다(예: `D:\PhotoNest`). 폴더 안에 `PhotoNest.exe`, `_internal`, `portable.flag`가 있습니다.
2. `PhotoNest.exe`를 실행합니다. `portable.flag` 파일이 있으면 데이터는 실행 파일 옆 `data\` 폴더에 저장되므로 USB 메모리나 외장 디스크에 넣어 옮겨도 설정과 카탈로그가 함께 따라갑니다.
3. `portable.flag`를 지우면 설치판처럼 `%LOCALAPPDATA%\PhotoNest\data`를 사용합니다.

### 버전 표시

- 사이드바 맨 위 로고 아래: `v1.4.2 · SYNOLOGY READY`
- 창 제목: `PhotoNest v1.4.2 — 사진 관리`
- 설정 페이지 맨 아래 **정보** 카드: `PhotoNest v1.4.2 · 포터블/설치형`과 데이터 폴더 경로, **데이터 폴더 열기** 버튼
- `PhotoNest.exe` 파일 속성 → 자세히: 파일 버전/제품 버전 1.4.2, 설치 프로그램도 동일

버전 값은 `version.py`의 `VERSION` 하나만 바꾸고 다시 빌드하면 화면·exe 리소스·설치 프로그램에 함께 반영됩니다.

### 자동 업데이트

- 프로그램 시작 시 GitHub Releases(`mandu211221/PhotoNest`)에서 새 버전을 확인합니다. 더 새로운 버전이 있으면 업데이트 확인 대화상자가 뜨고, **업데이트**를 누르면 내려받아 자동으로 교체합니다.
- 설치판은 새 `PhotoNest-Setup-<버전>.exe`를 내려받아 실행하고 PhotoNest가 자동으로 끝납니다. 포터블은 zip을 임시 폴더에 풀고 PhotoNest가 종료된 뒤 파일을 교체하고 다시 실행합니다(`data\` 폴더는 그대로 유지).
- 자동 확인은 설정 페이지 **업데이트** 카드의 "프로그램 시작 시 자동으로 새 버전 확인" 토글로 끌 수 있고, **지금 확인** 버튼으로 항상 수동 확인도 할 수 있습니다.
- 아직 Releases에 등록한 파일이 없으면("업데이트 없음"으로 처리) 알림이 뜨지 않습니다. 소스에서 직접 실행하는 환경에서는 네트워크 확인을 하지 않으며, 자동 교체가 지원되지 않는 환경에서는 다운로드 페이지를 엽니다.

### 서명과 SmartScreen

배포 파일에는 코드 서명이 없습니다. 처음 실행할 때 Windows SmartScreen이 "Windows의 PC 보호" 경고를 띄울 수 있습니다. **추가 정보 → 실행**을 누르면 됩니다. 경고를 없애려면 코드 서명 인증서로 `PhotoNest.exe`와 설치 프로그램에 서명해야 합니다.

## 소스에서 실행하기

Python 3.12 기준입니다.

```powershell
cd phototagger
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe tools\download_models.py
```

`tools\download_models.py`는 아래 모델을 `models\` 폴더에 내려받습니다. 이미 있으면 건너뜁니다.

- `face_detection_yunet_2023mar.onnx` (얼굴 검출)
- `face_recognition_sface_2021dec.onnx` (얼굴 임베딩)
- `object_detection_yolox_2022nov.onnx` (사람과 동물 10종 검출)
- `mobilenetv2-7.onnx` ([ONNX Model Zoo MobileNetV2](https://github.com/onnx/models/tree/main/validated/vision/classification/mobilenet), Apache 2.0, `models/MobileNet-LICENSE.txt`)

모델이 없어도 앱은 실행되며, AI 분석을 시작할 때 자동으로 내려받습니다.

## 실행 (소스)

- 탐색기에서 `run.bat`을 두 번 누르면 콘솔 창 없이 실행됩니다.
- 오류 메시지를 보려면 `run.bat debug` 또는 `.venv\Scripts\python.exe app.py`로 실행하세요.
- 환경 변수 `PHOTONEST_DATA_DIR`를 지정하면 데이터 폴더를 원하는 위치로 바꿀 수 있습니다(테스트나 여러 라이브러리를 분리할 때 유용).

처음 실행하면 데이터베이스와 폴더가 만들어집니다. 소스 실행에서는 `data/`, 포터블에서는 `PhotoNest\data\`, 설치판에서는 `%LOCALAPPDATA%\PhotoNest\data\`가 기준입니다.

| 경로 | 용도 |
| --- | --- |
| `data/library.db` | 카탈로그(SQLite, WAL) |
| `data/thumbs/` | 썸네일·미리보기 캐시 |
| `data/faces/` | 사람 카드에 쓰는 얼굴 크롭 |
| `data/motion/` | 모션 포토에서 뽑아낸 영상 |
| `data/backups/` | 기본 카탈로그 백업 zip |
| `data/quarantine/` | 중복 정리로 옮긴 파일과 `manifest.json` |
| `data/settings.json` | 설정 값 |

## 사용 방법

1. 오른쪽 위 **폴더 추가**로 사진 폴더를 고릅니다. 추가하면 바로 스캔이 시작되고, 상단 배너에 현재 단계(연결 확인 → 폴더 찾는 중 → 사진 정보 확인)·진행 수·현재 경로·경과 시간과 **중지** 버튼이 표시됩니다. 배너의 **X(닫기)** 버튼을 누르면 배너만 숨겨지고 스캔은 계속 진행되며, 상태는 왼쪽 사이드바(맨 아래 **라이브러리** 카드)에서 확인할 수 있고 그곳의 **스캔 중지** 버튼으로 즉시 멈출 수 있습니다. 스캔 중에 폴더를 더 추가하면 현재 스캔이 끝난 뒤 자동으로 이어서 스캔합니다.
2. 스캔이 끝나면 **사람** 또는 **동물** 페이지에서 **분석 시작**을 누릅니다. 30장 기준 약 3초 걸렸고, 진행 중에도 결과가 자동으로 갱신됩니다. 분석이 끝난 사진은 다시 분석하지 않습니다.
3. **사진** 타일을 누르면 뷰어가 열립니다. 좌우 화살표(또는 키보드)로 이동하고, 오른쪽 패널에서 즐겨찾기·태그·정보를 다룹니다.
4. **중복 정리**에서 그룹을 확인한 뒤 **선택 항목 격리**를 누릅니다. 추천 선택은 그룹마다 가장 좋은 한 장을 남깁니다.
5. **백업 · 복구**에서 **지금 백업**(카탈로그)과 **NAS로 백업**(원본)을 실행합니다.

### 시놀로지 NAS 연결

1. **설정 → Synology NAS**에 NAS 주소(예: `192.168.0.10`), 공유 폴더(기본 `photo`), 하위 폴더(선택)를 넣고 **연결 테스트**를 누릅니다. NAS 주소 칸에는 `\\NAS\photo\2024` 같은 전체 경로를 붙여넣어도 됩니다.
2. **라이브러리에 추가**를 누르면 `\\NAS주소\공유폴더\하위폴더` 경로가 사진 폴더로 등록됩니다.
3. 오른쪽 위 검색창에 네트워크 주소를 입력하고 Enter를 눌러도 바로 연결됩니다. `\\NAS\photo`, `//NAS/photo/2024`, `smb://NAS/photo`, `192.168.0.10`, `192.168.0.10/photo`, `nas.local/photo` 형식을 지원하며, 공유 폴더를 생략하면 설정의 공유 폴더(기본 `photo`)를 사용합니다. 입력 중에는 안내 문구만 보이고, Enter를 누르면 라이브러리에 추가한 뒤 스캔을 시작합니다.
4. **설정 → 라이브러리 폴더** 카드에서 등록된 폴더와 사진 수, 마지막 스캔 결과를 볼 수 있습니다. NAS가 꺼져 있거나 주소·권한이 잘못되면 해당 폴더에 빨간색 오류 원인이 표시되고 상단에 경고 배너가 뜹니다. 그 폴더의 기존 사진은 누락 처리되지 않으며, NAS를 켠 뒤 **[지금 스캔]**으로 다시 확인할 수 있습니다. 폴더는 **[제거]**로 카탈로그에서 뺄 수 있습니다(원본 파일은 유지).
5. 원본 백업 위치는 **백업 경로 → NAS 원본 백업 경로**에 `\\NAS이름\photo\PhotoNest`처럼 입력합니다. 창에서 폴더를 고를 수도 있습니다.

SMB 접속은 Windows에 저장된 자격 증명을 그대로 사용합니다. 앱은 비밀번호를 따로 저장하지 않습니다. NAS 계정이 Windows에 저장되어 있지 않으면 파일 탐색기에서 해당 공유 폴더에 한 번 접속하거나 Windows 자격 증명 관리자에 추가한 뒤 다시 시도하세요.

### 백업 구조

- **카탈로그 백업**: `catalog-YYYYMMDD-HHMMSS.zip` 파일 하나에 `library.db`, `manifest.json`, `faces/*.jpg`가 들어갑니다. 태그·즐겨찾기·사람 이름·인덱스가 대상이며 원본 사진은 포함되지 않습니다.
- **카탈로그 복구**: zip의 무결성을 먼저 검사하고, 지금 DB를 `data/library.db.before-restore-<시각>.bak`로 남긴 뒤 SQLite backup API로 내용을 덮어씁니다. 복구 뒤에는 썸네일 캐시를 다시 만들며, 백업 시점 이후에 추가된 원본 파일은 폴더를 다시 스캔해 반영하면 됩니다.
- **원본 사진 백업**: `<백업 경로>\<라이브러리 번호_이름>\<원본 상대 경로>` 구조로 복사합니다. 파일마다 SHA-256을 기록해 이미 같은 파일이 있으면 건너뛰고, 중간에 멈춰도 다음 실행에서 이어서 진행합니다. NAS에서 복구할 때는 로컬 폴더를 고르고 같은 방식으로 해시를 검증합니다.

## 지원 파일 형식

- 일반 이미지: jpg, jpeg, jpe, jfif, png, webp, bmp, tif, tiff, gif, heic, heif, avif, jxl, hdr, tga, ppm, pgm, pbm, pcx, ico, dds
- RAW: cr2, cr3, nef, nrw, arw, srf, sr2, dng, orf, rw2, raf, pef, srw, 3fr, erf, mrw, x3f (`rawpy` 사용)
- 라이브 포토: 같은 이름의 `HEIC/JPG + MOV/MP4` 쌍, 그리고 파일 끝에 영상이 붙은 구글·삼성 모션 포토(XMP `MicroVideoOffset`/`Item:Length`). 타일에 `LIVE` 배지가 붙고 뷰어에서 재생할 수 있습니다.

스캔할 때 `@eaDir`, `#recycle`, `$RECYCLE.BIN`, `System Volume Information`, 점(`.`)으로 시작하는 폴더와 `._*` 임시 파일은 건너뜁니다.

## 폴더 구조

```text
phototagger/
  app.py            메인 창, 내비게이션, 스캔·AI·복구 진행 관리, 업데이트 확인·교체
  version.py        앱 이름과 버전(1.4.2) 한 곳에서 관리
  smoke.py          빌드된 exe 검증용 스모크 테스트(--smoke-test)
  netpaths.py       네트워크 주소(UNC/SMB) 정규화·해석과 접근 오류 설명
  theme.py          색상·QSS 테마
  common.py         공용 위젯(둥근 이미지, 토스트, 확인 대화상자 등)
  icons.py          인라인 SVG 아이콘
  db.py             SQLite 스키마와 질의 함수
  media.py          이미지 로딩, EXIF/GPS, 해시, 라이브 포토 처리
  scanner.py        백그라운드 스캔(QThread, stat·메타데이터 읽기 병렬 워커 풀)
  update.py         GitHub Releases 확인·다운로드·교체(설치판/포터블)
  thumbs.py         썸네일 생성·캐시
  mapthumb.py       지도 팝업 썸네일 서빙(appthumb:// 커스텀 URL 스킴 핸들러)
  timeline.py       가상화 타임라인 뷰
  viewer.py         사진 뷰어
  ai.py             얼굴·동물 AI (ONNX, 오프라인)
  duplicates.py     중복 탐지와 격리
  backup.py         카탈로그·원본 백업과 복구
  pages_photos.py   사진·즐겨찾기 페이지
  pages_browse.py   사람·동물·태그 페이지
  pages_backup.py   중복 정리·지도·백업·설정(업데이트 토글, 설정 백업/복원 포함) 페이지
  models/           ONNX 모델
  packaging/        PyInstaller spec, Inno Setup 스크립트, 생성된 버전 리소스
  tools/            테스트·유틸 스크립트(build_release.py, bench_scan.py 등)
  docs/screenshots/ 화면 캡처
  dist/             배포 산출물(빌드 후 생성)
```

## 배포판 빌드하기

준비물은 프로젝트 가상 환경의 PyInstaller와 Inno Setup 7(또는 6.7+)입니다. Inno Setup은 `%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe`, `C:\Program Files (x86)\Inno Setup 6\ISCC.exe` 등을 자동으로 찾고, `INNO_SETUP_ISCC` 환경 변수로 직접 지정할 수도 있습니다.

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe -X utf8 tools\build_release.py
```

빌드 순서는 다음과 같습니다.

1. `packaging\version_info.txt`를 `version.py` 기준으로 만들고 PyInstaller로 `dist\PhotoNest\`(onedir, 콘솔 없음, `PhotoNest.exe`)를 만듭니다. 모델·아이콘·이미지 디코더 DLL(pillow-heif, pillow-jxl, rawpy, OpenCV)이 함께 들어가고, Chromium 디버그 자원과 영어·한국어 외 로케일은 제외합니다.
2. `dist\PhotoNest\`를 복사해 `portable.flag`와 이 README를 넣고 `dist\PhotoNest-Portable-1.4.2-win64.zip`으로 압축합니다.
3. Inno Setup으로 `packaging\installer.iss`를 컴파일해 `dist\PhotoNest-Setup-1.4.2.exe`를 만듭니다. 설치 프로그램은 `PrivilegesRequired=lowest`라 관리자 권한 없이 설치되며, 기본 설치 위치는 `%LOCALAPPDATA%\Programs\PhotoNest`입니다.

### 빌드 결과 검증

빌드한 exe는 `--smoke-test <출력 폴더>` 모드로 스스로 점검할 수 있습니다. `PHOTONEST_SMOKE_PHOTOS`에 테스트 사진 폴더를 주면 폴더 추가 → 스캔 → AI 분석 → 모든 확장자 썸네일/미리보기 → 9개 페이지와 뷰어 캡처를 수행하고 `result.json`에 결과를 씁니다. 종료 코드 0이면 통과입니다.

```powershell
$env:PHOTONEST_SMOKE_PHOTOS = "$PWD\test_lib\photos"
$env:PHOTONEST_SMOKE_EXPECT = "30"
.\dist\PhotoNest\PhotoNest.exe --smoke-test "$PWD\test_lib\smoke_out"
Get-Content test_lib\smoke_out\result.json -Encoding utf8
```

`dist\PhotoNest`에는 `portable.flag`가 없으므로 이 실행은 설치형과 같은 방식으로 `%LOCALAPPDATA%\PhotoNest\data`를 사용합니다. `PHOTONEST_DATA_DIR`로 임시 폴더를 지정할 수도 있습니다.

## 테스트

`tools/`의 스크립트로 핵심 기능과 화면을 자동 검증할 수 있습니다.

```powershell
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python.exe -X utf8 tools\e2e_core.py          # 코어 E2E: 스캔·중복·AI·백업/복구
.venv\Scripts\python.exe -X utf8 tools\ui_flows.py          # UI 흐름: 검색·필터·뷰어·격리·백업
.venv\Scripts\python.exe -X utf8 tools\test_network.py      # NAS 경로: 스캔·상태 표시·검색창 연결·오류 처리
.venv\Scripts\python.exe -X utf8 tools\test_new_features.py # 신규 기능: 배너 닫기·중지 버튼·폴더 관리 수동 스캔·업데이트 가드·설정 백업/복원
.venv\Scripts\python.exe -X utf8 tools\test_map_popup.py   # 지도 팝업: 스킴 등록·핸들러 응답·웹엔진 이미지 로딩
.venv\Scripts\python.exe -X utf8 tools\test_korean_models.py # 한글(비-ASCII) 경로 AI 모델 로드
.venv\Scripts\python.exe -X utf8 tools\ui_shots.py          # 화면 캡처(../preview)
.venv\Scripts\python.exe -X utf8 tools\bench_scan.py        # 스캔 속도 벤치마크(합성 사진, 기본 600장)
.venv\Scripts\python.exe -X utf8 tools\make_icon.py         # 앱 아이콘 재생성
```

- `e2e_core.py`는 `data/`를 지우고 `test_lib/photos`의 테스트 사진 30장으로 다시 시작합니다. 실제 라이브러리가 들어 있으면 실행하지 마세요.
- `ui_flows.py`와 `ui_shots.py`는 `e2e_core.py`를 먼저 실행해 만든 상태를 기준으로 합니다.
- `test_network.py`는 `test_lib/net_test_data`에 별도 데이터 폴더를 만들어 실행하며, 실제 NAS가 없어도 Windows 관리 공유인 `\\localhost\C$\...\test_lib\photos`·`test_lib\restored`를 UNC 경로로 스캔해 연결·진행 표시·오류 처리를 검증합니다. 실행 중 만든 화면은 `test_lib/network_shots/`에 저장됩니다.
- `test_new_features.py`는 별도 데이터 폴더(`test_lib/newfeat_data`)에서 실행되며, 스캔 병렬화 결과 무결성, 배너 닫기(X) 버튼, 사이드바 스캔 중지 버튼, 라이브러리 폴더 관리 대화상자 수동 스캔(폴더별 [지금 스캔]·[모두 스캔]), 자동 업데이트 확인 가드(모드·토글·스모크), 설정 백업/복원, 업데이트 토글 저장을 검증합니다.
- `test_map_popup.py`는 별도 데이터 폴더(`test_lib/mappop_data`)에서 실행되며, `appthumb://` 커스텀 스킴 등록(멱등), 썸네일 바이트 생성·캐시, 스킴 핸들러 응답(정상 JPEG/없는 ID/잘못된 ID), 실제 QtWebEngine 페이지에서의 이미지 로딩, 팝업 HTML 템플릿을 검증합니다.

### v1.4.2 검증

- `tools/test_pet_filter.py`: 사람과 동물이 함께 있는 경우의 영역 판정, 실제 사진 분류, 여러 사진의 동물 분류 변경·제거를 검사합니다.
- 소스·설치판(별도 테스트 데이터 폴더)·한글 경로 포터블에서 30장 분석 통과. 사람 사진 3장은 한 인물로 묶였고, 이전에 인물로 잡히던 강아지 사진은 개로, 고양이 두 마리가 찍힌 사진은 고양이로 분류됐습니다.
- `PhotoNest-Setup-1.4.2.exe` SHA-256: `B1D8D766F911F630F73F08E130918DB020CEF987198EA2AFF0BD44462CC2F59E`
- `PhotoNest-Portable-1.4.2-win64.zip` SHA-256: `928A7AB04AD1B376342BCBC26BD001B0DE8FB366825C0A5EFDE9FD9C125D694B`

### 이전 버전 검증 기록

- 코어 E2E: 30장 스캔(10종 확장자), GPS 13장, 라이브 포토 2종 감지, 중복 3그룹, AI 30장 약 3초(얼굴 4개·인물 2명, 고양이 1장), 카탈로그 백업/검증/복구, 원본 백업 30장과 복구 후 SHA-256 일치, 재실행 시 30장 모두 건너뛰기
- UI 흐름: 검색·필터·뷰어(즐겨찾기, 태그 추가/삭제, 이동), 사람 이름 변경, 모든 사진의 썸네일·미리보기 생성, 격리와 재스캔, 증분 AI, 설정 저장, 카탈로그·원본 백업과 복구 통과
- 화면 캡처: 9개 페이지와 뷰어 2종에서 예외 없음
- 네트워크 경로 테스트: 주소 10종 변환과 일반 검색어 구분, 검색창 Enter로 UNC 폴더 연결과 입력 중 안내, 스캔 배너·진행 문구·경과 시간·중지 버튼, 스캔 중 추가한 폴더 자동 이어서 스캔(30장+30장=60장), 잘못된 공유 경로의 오류 문구와 기존 사진 유지, 설정의 라이브러리 폴더 카드 오류 표시와 NAS 연결 테스트 성공/실패 문구 통과
- 라이브러리 폴더 제거: 사이드바 **라이브러리 폴더** 버튼과 설정 페이지 양쪽에서 제거 가능, 확인 취소 시 유지, 스캔 중 제거 차단, 제거 시 카탈로그 기록만 지워지고 원본 사진 파일은 그대로 유지(30장 파일 무손상)
- 타임라인 표시: 세로·가로 사진이 찌부러지지 않도록 종횡비 유지 중앙 크롭 렌더링, 썸네일 원본 해상도(384px) 보존
- 스캔 병렬화(v1.2.0): 파일 stat·메타데이터 읽기를 워커 풀로 병렬화, DB 쓰기는 순차 유지. 합성 사진 600장 벤치마크에서 전체 스캔 4.96초 → 1.08초(약 4.6배), 증분 재스캔은 동일. 200장 스캔 결과 무결성(발견 수·메타데이터·폴더 상태) 검증 통과
- 신규 기능(v1.2.0): 상단 배너 X(닫기) 버튼으로 배너만 숨기고 스캔·사이드바 상태 유지, 새 스캔 시 배너 재표시, 사이드바 스캔 중지 버튼(스캔 중 표시·활성, 중지 후 숨김, "스캔 중지됨" 상태), 자동 업데이트 확인 가드(소스/테스트 모드·토글 꺼짐·스모크 검증 중 확인 안 함, 설치 모드+토글 켬이면 확인 시도), 설정 JSON 내보내기/불러오기(허용 키 필터링, 잘못된 파일 거부, 불러오기 후 DB·UI 갱신), 업데이트 토글 저장/복원 49개 항목 통과
- 지도 팝업 썸네일(v1.3.0): 마커 팝업 최상단에 사진 썸네일 표시. `appthumb://t/<사진ID>` 커스텀 URL 스킴(QApplication 생성 전 등록, SecureScheme 플래그로 mixed-content 차단 없음)을 QtWebEngine 스킴 핸들러가 로컬 썸네일 캐시에서 즉시 응답하며, 캐시에 없으면 원본에서 생성. 썸네일 실패 시 이미지만 숨기고 팝업은 기존 대로 표시(우아한 degrade). `tools/test_map_popup.py` 16개 항목 통과 — 스킴 등록 멱등, 썸네일 바이트(JPEGmagic), 핸들러 정상/없는 ID/잘못된 ID/빈 경로, 실제 웹엔진 페이지에서 이미지 로딩(384x288), 팝업 HTML·CSS. 회귀 4종(E2E·UI 흐름·신규 기능·네트워크)과 화면 캡처 재검증 통과
- 라이브러리 폴더 관리 수동 스캔(v1.4.0): 사이드바 **라이브러리 폴더** 대화상자에 폴더별 **[지금 스캔]**과 하단 **[모두 스캔]**(등록된 전체 루트) 추가. 클릭 시 대화상자를 닫고 시작해 메인 창의 스캔 배너·진행 상태가 바로 보이며, 스캔 중에는 기존 대로 큐잉·"스캔이 이미 진행 중입니다" 안내. 폴더가 없으면 [모두 스캔] 비활성 + 경고 토스트. `tools/test_new_features.py` 62개 항목(수동 스캔 신규 8개 포함) 통과, 회귀 4종(E2E·UI 흐름·신규 기능·네트워크) 재검증 통과. 아울러 e2e_core에서 원본 백업/복구 워커(QThread) 완료 시그널 emit 직후 GC가 스레드 종료 전에 C++ 객체를 파괴해 테스트가 조용히 죽던 레이스를 수정(워커 `wait()` 추가)
- 한글 경로 AI 모델 로드 수정(v1.4.1): OpenCV dnn이 Windows에서 ANSI 코드페이지로 경로를 열어, 포터블을 한글 폴더(예: 바탕 화면)에 풀면 "Can't read ONNX file" 오류로 사람·동물 분석이 실패하던 문제를 수정. `ai._loadable_path()`가 모델 경로에 비-ASCII 문자가 있으면 ASCII 전용 임시 폴더(`%TEMP%\PhotoNest_models`)로 복사한 사본을 로드하고, ASCII 경로는 그대로 사용. `tools/test_korean_models.py` 10개 항목(한글 경로 복사·엔진 생성·검출 실행·ASCII 회귀) 통과, 회귀(신규 기능 62개·코어 E2E) 재검증 통과
- 배포판: `dist\PhotoNest-Setup-1.4.1.exe` 무인 설치/제거(제거 후 데이터 폴더 `%LOCALAPPDATA%\PhotoNest` 유지, 설치 폴더는 삭제 확인), 설치판 실행(데이터 `%LOCALAPPDATA%\PhotoNest\data`, 모드 installed), 포터블 zip 압축 해제 후 실행(데이터 `PhotoNest\data`, 모드 portable), 세 빌드(소스 트리·설치판·포터블) 모두 `--smoke-test` 통과(30장 스캔·AI·10종 확장자 썸네일/미리보기·9개 페이지·뷰어, 네트워크 주소 해석·스캔 상태 기록·배너 숨김 포함), exe/설치 프로그램 버전 리소스 1.4.1 확인. 아울러 v1.4.1 수정 검증을 위해 포터블 zip을 **한글 폴더에 압축 해제한 뒤** exe를 실행하는 스모크(`tools/smoke_ko_path_141.ps1`)를 추가 — 30장 스캔 + AI(얼굴·인물·동물) 전부 통과
- 배포 파일 SHA-256(2026-12-31 v1.4.1 빌드, 프로젝트 README가 기준 — zip 안의 README 사본은 빌드 시점 차이가 있어 해시가 다를 수 있음):
  - `PhotoNest-Setup-1.4.1.exe`: `45930255BBA2AD9F261048855D16D5E760BCF8CF4A44F8790402A6E832AB8167`
  - `PhotoNest-Portable-1.4.1-win64.zip`: `B47940607BDF9724ACB117802278BD6ECE7AF84C30D658F4549310F8A0D11B1C`
- GitHub 릴리스(v1.3.0): 태그 `v1.3.0`과 Release 게시, 두 에셋 업로드(크기 로컬 파일과 일치, 다운로드 URL 200 확인). 앱 업데이트 확인 로직으로 재검증 — 최신 버전 1.3.0 인식, 모드별 에셋 선택(installed→Setup exe, portable→Portable zip), 버전 비교(1.2.0 기준 업데이트 있음, 1.3.0 기준 없음) 모두 통과

## 알려진 제한과 다음 단계

- **Google Photos 연동**: API 제약상 사진을 직접 읽어오는 기능은 넣지 않았습니다. Google Takeout으로 받은 폴더나 Picker로 내려받은 폴더를 사진 폴더로 추가하는 방식이 현실적이며, 이후 연동을 붙일 수 있습니다.
- **Apple iCloud 사진**: Windows용 공식 라이브러리 API가 없어 iCloud 사진 폴더나 내보내기 폴더를 인덱싱하는 방식이 필요합니다. 아직 미구현입니다.
- **WebDAV**: 설정에 포트(5006) 항목만 있고 실제 전송은 SMB(UNC)만 지원합니다.
- **지도**: 타일을 인터넷에서 받아오므로 오프라인이면 지도 배경이 비어 보입니다(마커는 남음). 타일 제공자는 Esri Dark Gray입니다.
- **얼굴 분류 한계**: 강아지 얼굴처럼 사람이 아닌 얼굴도 사람으로 묶일 수 있고, 옆모습이나 작은 얼굴은 놓칠 수 있습니다. 이름 변경·합치기·숨기기는 가능하지만, 잘못 묶인 얼굴만 빼는 기능은 아직 없습니다.
- **동물 검출 한계**: 테스트 사진 2장 중 1장(고양이)만 검출됐고, 다른 동물 사진 1장은 놓쳤습니다. 모델 입력 크기나 신뢰도 기준을 조정해 볼 수 있습니다.
- **대용량 검증 범위**: 타임라인 가상화, 배치 커밋, 이어하기는 10만 장을 염두에 두고 설계했지만 실제 측정은 30장 테스트 라이브러리와 합성 사진 벤치마크(600장)로만 했습니다.
- **자동 업데이트 릴리스 파일**: 업데이트 확인은 GitHub Releases(`mandu211221/PhotoNest`)를 사용하며, 릴리스 태그는 `v<버전>` 형식이고 에셋 이름이 `PhotoNest-Setup-<버전>.exe`·`PhotoNest-Portable-<버전>-win64.zip` 규칙을 맞춰야 합니다.
- **XMP 태그 내보내기**: 지금은 태그가 카탈로그에만 저장됩니다. 사진 파일 옆 XMP 사이드카나 메타데이터로 내보내는 기능은 다음 단계입니다.
- **자동 백업 예약**: 백업은 버튼으로 수동 실행합니다.
