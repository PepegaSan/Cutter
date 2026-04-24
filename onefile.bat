@echo off
REM Build a single-folder-style one-file EXE with PyInstaller.
cd /d "%~dp0"

where pyinstaller >nul 2>nul
if errorlevel 1 (
  echo PyInstaller not found. Run: pip install pyinstaller
  pause
  exit /b 1
)

REM Uses VideoCutter.spec (versioned in git) — edit the .spec for collect_all / hiddenimports.
pyinstaller --noconfirm --clean VideoCutter.spec

if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)

echo.
echo Output: dist\VideoCutter.exe
echo Test the EXE before publishing. Some DLLs (NVENC, Resolve) are machine-specific.
pause
