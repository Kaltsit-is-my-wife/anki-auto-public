@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found.
    echo Create it and install dependencies first:
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -c "import anki_auto.cli" >nul 2>&1
if errorlevel 1 (
    echo [ERROR] anki-auto is not installed in .venv.
    echo Run:
    echo   .venv\Scripts\python.exe -m pip install -e .
    pause
    exit /b 1
)

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m anki_auto.cli gui
) else (
    start "" ".venv\Scripts\python.exe" -m anki_auto.cli gui
)
exit /b 0
