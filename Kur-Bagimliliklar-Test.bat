@echo off
setlocal
cd /d "%~dp0"
set "VENV=%~dp0.mediasist-test-venv"
if not exist "%VENV%\Scripts\python.exe" (
  py -3 -m venv "%VENV%"
  if errorlevel 1 goto fail
)
"%VENV%\Scripts\python.exe" -m pip install -r requirements-build.txt
if errorlevel 1 goto fail
"%VENV%\Scripts\python.exe" -m pip check
if errorlevel 1 goto fail
set "PYTHONPATH=%CD%\uygulama;%CD%\tests;%CD%"
"%VENV%\Scripts\python.exe" -u -m unittest discover -s tests -p test_auto_sync.py -v
if errorlevel 1 goto fail
echo BASARILI: ozel wheel gerekmeden otomatik senkron testleri gecti.
pause
exit /b 0
:fail
echo BASARISIZ: yukaridaki ayrintilari paylasin.
pause
exit /b 1
