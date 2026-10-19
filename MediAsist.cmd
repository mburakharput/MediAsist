@echo off
cd /d "%~dp0"
if exist "%~dp0MediAsist.exe" (
    start "" "%~dp0MediAsist.exe"
    exit /b
)
python -B uygulama\Baslat.py
if errorlevel 1 pause
