@echo off
setlocal
cd /d "%~dp0"

if exist "dist\RocketRaccoon\RocketRaccoon.exe" (
    start "" "dist\RocketRaccoon\RocketRaccoon.exe"
    exit /b 0
)

if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
    exit /b 0
)

echo Rocket Raccoon virtual environment not found. Running setup...
powershell -ExecutionPolicy Bypass -File "%~dp0installer\install.ps1"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
)
