@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        echo Instala Python 3.12 x64 con el iniciador py y vuelve a ejecutar este script.
        exit /b 1
    )
    py -3.12 -m venv .venv
    if errorlevel 1 exit /b 1
)

if "%~1"=="" (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
) else (
    ".venv\Scripts\python.exe" -m pip install --no-index --find-links "%~f1" -r requirements.txt
)
exit /b %errorlevel%
