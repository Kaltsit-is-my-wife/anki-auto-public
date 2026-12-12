@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0.venv\Scripts\python.exe"
if exist "%PY%" goto run
echo [Anki Auto] First-time setup: creating .venv and installing dependencies...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m venv "%~dp0.venv"
) else (
    python -m venv "%~dp0.venv"
)
if not exist "%PY%" (
    echo [ERROR] Python 3.11+ was not found. Please install Python 3.11+ or download the Windows .exe from GitHub Releases.
    pause
    exit /b 1
)
"%PY%" -m pip install --upgrade pip
"%PY%" -m pip install -e "%~dp0"
if errorlevel 1 (
    echo [ERROR] Package installation failed.
    pause
    exit /b 1
)
:run
echo [Anki Auto] Starting Studio... Keep this window open (you may minimize it).
"%PY%" -m anki_auto studio %*
if errorlevel 1 pause
