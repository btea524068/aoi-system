@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 ( echo [ERROR] Python not found. Install Python 3.12 and tick "Add python.exe to PATH". & pause & exit /b 1 )
python -c "import serial" 2>nul || python -m pip install pyserial
python -X utf8 mc_test.py
