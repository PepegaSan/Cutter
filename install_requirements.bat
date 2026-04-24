@echo off
setlocal
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo.
if errorlevel 1 (
  echo Installation fehlgeschlagen.
) else (
  echo Installation fertig. GUI starten: start_gui.bat
)
pause
