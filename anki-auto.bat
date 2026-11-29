@echo off
setlocal
if exist "%~dp0.venv\Scripts\python.exe" (
    "%~dp0.venv\Scripts\python.exe" -m anki_auto %*
) else (
    python -m anki_auto %*
)
exit /b %errorlevel%
