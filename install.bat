@echo off
cd /d "%~dp0"
echo Installing Python dependencies from requirements.txt ...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Install failed. Is Python on PATH?
  pause
  exit /b 1
)
echo.
echo Done.
pause
