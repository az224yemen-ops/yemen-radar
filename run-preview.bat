@echo off
setlocal
cd /d "%~dp0"

echo ================================================
echo   YOSIN Ar - Local Preview (SAFE MODE)
echo ================================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
  py -3.12 --version >nul 2>nul
  if errorlevel 1 (
    echo Python 3.12 was not found. Trying the default Python...
    python --version
    if errorlevel 1 goto no_python
    set PYTHON_CMD=python
  ) else (
    set PYTHON_CMD=py -3.12
  )
) else (
  python --version
  if errorlevel 1 goto no_python
  set PYTHON_CMD=python
)

if not exist .venv (
  echo Creating isolated Python environment...
  %PYTHON_CMD% -m venv .venv
  if errorlevel 1 goto failed
)
call .venv\Scripts\activate.bat
echo Installing required packages (first run only may take a few minutes)...
python -m pip install --upgrade pip
if errorlevel 1 goto failed
python -m pip install -r requirements.txt
if errorlevel 1 goto failed

if not exist data mkdir data
set YOSIN_PREVIEW_MODE=1
set DATABASE_URL=sqlite:///./data/yosin_preview.db
set QA_DATABASE_URL=
set ADMIN_PASSWORD=
set SECRET_KEY=yosin-local-preview-only-change-before-any-public-hosting
echo.
echo Safe mode enabled. No automatic RSS/GDELT/USGS/AIS/market ingestion will run.
echo Preview URL: http://127.0.0.1:8765/dashboard
echo Press CTRL+C to stop the local server.
echo.
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
goto end

:no_python
echo Python 3.12 is required. Install it from https://www.python.org/downloads/windows/
pause
exit /b 1

:failed
echo Setup failed. Review the error above, then run this file again.
pause
exit /b 1

:end
endlocal
