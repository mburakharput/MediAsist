@echo off
cd /d "%~dp0"
python -B uygulama\Baslat.py
if errorlevel 1 pause
