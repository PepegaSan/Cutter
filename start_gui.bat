@echo off
setlocal
cd /d "%~dp0"
python cutter.py
if errorlevel 1 (
  echo.
  echo Start fehlgeschlagen. Pruefen: Python im PATH, pip install -r requirements.txt
  pause
)
