@echo off
setlocal
cd /d "%~dp0"
title MediAsist - Kaynaktan Baslat

rem Kaynak klasorunun disindan calistirilsa da giris dosyasi dogru bulunur.
if not exist "uygulama\Baslat.py" (
    echo HATA: uygulama\Baslat.py bulunamadi.
    echo ZIP arsivini tamamen cikartip bu dosyayi kaynak kokunde calistirin.
    pause
    exit /b 1
)

rem Oncelikle proje icin kurulmus sanal Python ortamini kullan.
set "PYTHON="
if exist ".venv\Scripts\python.exe" set "PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined PYTHON if exist "venv\Scripts\python.exe" set "PYTHON=%CD%\venv\Scripts\python.exe"

if defined PYTHON (
    "%PYTHON%" -B "uygulama\Baslat.py" %*
    goto :result
)

rem Windows Python Launcher varsa Python 3'u kullan.
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -B "uygulama\Baslat.py" %*
    goto :result
)
where python >nul 2>nul
if not errorlevel 1 (
    python -B "uygulama\Baslat.py" %*
    goto :result
)

echo HATA: Python bulunamadi.
echo Python 3 ve proje bagimliliklarini kurun.
echo Ardindan bu BAT dosyasina yeniden cift tiklayin.
pause
exit /b 1

:result
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" (
    echo.
    echo MediAsist baslatilamadi. Hata kodu: %EXITCODE%
    echo Gereken kutuphaneleri kurmak icin:
    echo   py -3 -m pip install -r requirements.txt
    pause
)
exit /b %EXITCODE%
