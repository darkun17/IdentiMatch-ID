@echo off
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto deps
py -3.11 -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
    py -3.11 -m venv .venv
) else (
    python -c "import sys,struct; assert sys.version_info[:2]==(3,11) and struct.calcsize('P')==8"
    if errorlevel 1 goto fail
    python -m venv .venv
)
if errorlevel 1 goto fail
:deps
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto fail
if not exist .env copy .env.example .env >nul
.venv\Scripts\python.exe scripts\download_models.py
if errorlevel 1 goto fail
echo Instalacion lista. Ejecute start.bat o run.py desde Visual Studio.
exit /b 0
:fail
echo Error de instalacion. Revise Python 3.11 x64, Internet y proxy.
exit /b 1
