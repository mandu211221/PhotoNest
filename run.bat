@echo off
cd /d "%~dp0"

rem run.bat        : start without console window (pythonw)
rem run.bat debug  : start with console for error messages (python)

set "PY=.venv\Scripts\pythonw.exe"
if /i "%~1"=="debug" set "PY=.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo [PhotoNest] Virtual environment .venv was not found.
  echo Run these commands once, then start again:
  echo.
  echo   py -3.12 -m venv .venv
  echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
  echo   .venv\Scripts\python.exe tools\download_models.py
  echo.
  pause
  exit /b 1
)

if /i "%~1"=="debug" (
  "%PY%" -X utf8 app.py
) else (
  start "" "%PY%" -X utf8 app.py
)
