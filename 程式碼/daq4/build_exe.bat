@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Install Python 3.12 from https://www.python.org
  echo         and tick "Add python.exe to PATH" during install.
  pause
  exit /b 1
)
python -X utf8 build.py
if errorlevel 1 ( echo [ERROR] build failed & pause & exit /b 1 )
pause
