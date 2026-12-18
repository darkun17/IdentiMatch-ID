@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (echo Ejecute setup.bat primero. & exit /b 1)
echo Abra http://localhost:8000 en Edge o Chrome.
.venv\Scripts\python.exe run.py
