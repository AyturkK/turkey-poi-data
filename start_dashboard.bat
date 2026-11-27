@echo off
setlocal
cd /d "%~dp0"

set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
set "DASHBOARD_URL=http://127.0.0.1:8501"

if not exist "%VENV_PYTHON%" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv "%~dp0.venv"
    ) else (
        py -3 -m venv "%~dp0.venv"
    )
    if errorlevel 1 goto :error
)

"%VENV_PYTHON%" -c "import streamlit, pandas, osmium, duckdb; import importlib.metadata as metadata; metadata.distribution('turkey-poi-data')" >nul 2>&1
if errorlevel 1 (
    echo Installing project dependencies into .venv...
    "%VENV_PYTHON%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 goto :error
)

"%VENV_PYTHON%" -c "import urllib.request; urllib.request.urlopen('%DASHBOARD_URL%/_stcore/health', timeout=1)" >nul 2>&1
if not errorlevel 1 (
    start "" "%DASHBOARD_URL%"
    exit /b 0
)

start "Turkey POI Dashboard" "%VENV_PYTHON%" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true
timeout /t 5 /nobreak >nul
start "" "%DASHBOARD_URL%"
exit /b 0

:error
echo Dashboard startup failed. Check the message above.
pause
exit /b 1
