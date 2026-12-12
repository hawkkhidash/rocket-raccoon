# Rocket Raccoon — Automated Windows Setup Script
param(
    [switch]$CreateDesktopShortcut = $true
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "=== ROCKET RACCOON SETUP ===" -ForegroundColor Cyan

# 1. Locate Python 3.11+
$PythonExe = $null
$Candidates = @(
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "C:\Python311\python.exe",
    "C:\Python312\python.exe"
)
foreach ($c in $Candidates) {
    if (Test-Path $c) { $PythonExe = $c; break }
}
if (-not $PythonExe) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
        $PythonExe = $cmd.Source
    }
}

if (-not $PythonExe) {
    Write-Host "Python 3.11+ not found. Installing Python 3.11 via winget..." -ForegroundColor Yellow
    winget install --id Python.Python.3.11 -e -s winget --scope user --accept-package-agreements --accept-source-agreements --override "/quiet InstallAllUsers=0 Include_launcher=0 PrependPath=1 Include_test=0"
    $PythonExe = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
}

if (-not (Test-Path $PythonExe)) {
    throw "Python 3.11+ could not be located. Please install Python 3.11 from python.org and re-run."
}

$VerText = & $PythonExe --version
Write-Host "Using $VerText ($PythonExe)" -ForegroundColor Green

# 2. Create virtual environment if missing
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Cyan
    & $PythonExe -m venv .venv
}

# 3. Install dependencies
Write-Host "Installing dependencies from requirements.txt..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt

# 4. Prepare .env from template if absent
if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example (edit .env or configure API key in Settings UI)." -ForegroundColor Yellow
}

# 5. Create Desktop shortcut via silent VBScript launcher
if ($CreateDesktopShortcut) {
    $Desktop = [Environment]::GetFolderPath("Desktop")
    $ShortcutPath = Join-Path $Desktop "Rocket Raccoon.lnk"
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = "wscript.exe"
    $Shortcut.Arguments = """$ProjectRoot\RocketRaccoon.vbs"""
    $Shortcut.WorkingDirectory = $ProjectRoot
    $Shortcut.Description = "Rocket Raccoon Personal Desktop AI Assistant"
    $IcoPath = Join-Path $ProjectRoot "ui\assets\rocket_icon.ico"
    if (Test-Path $IcoPath) {
        $Shortcut.IconLocation = $IcoPath
    }
    $Shortcut.Save()
    Write-Host "Desktop shortcut created: $ShortcutPath" -ForegroundColor Green
}

Write-Host "Setup complete! Double-click 'RocketRaccoon.vbs' or the Desktop shortcut to launch." -ForegroundColor Green
