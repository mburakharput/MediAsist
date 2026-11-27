@echo off
setlocal
cd /d "%~dp0"
set "PYEXE="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 --version >nul 2>nul
  if not errorlevel 1 set "PYEXE=py -3"
)
if not defined PYEXE (
  where python >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  echo HATA: Python 3 bulunamadi.
  pause
  exit /b 2
)
if not exist "%~dp0Test-Tam-Regresyon.py" (
  echo HATA: Test-Tam-Regresyon.py ayni klasorde bulunamadi.
  pause
  exit /b 2
)
%PYEXE% "%~dp0Test-Tam-Regresyon.py" --timeout 180
set "RESULT=%ERRORLEVEL%"
echo.
echo Regresyon cikis kodu: %RESULT%
echo Rapor klasoru: test-sonuclari
pause
exit /b %RESULT%
