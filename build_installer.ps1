# Reproducible build script for Celeris Windows Installer

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot ".venv-build\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creating clean build virtual environment..."
    python -m venv .venv-build
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt pyinstaller
}

Write-Host "Generating Celeris icon..."
& $venvPython installer\generate_icon.py

Write-Host "Building standalone Celeris executable with PyInstaller..."
& $venvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name Celeris `
    --icon assets\icon.ico `
    --add-data "assets\icon.ico;assets" `
    --add-data "shrinker\ui\web;shrinker\ui\web" `
    --collect-all pypdfium2 `
    --collect-all pypdfium2_raw `
    --collect-all webview `
    --collect-all clr_loader `
    --collect-all pythonnet `
    run.py

$isccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
}

if (-not $iscc) {
    throw "Inno Setup (ISCC.exe) tidak ditemukan. Install dengan: winget install --id JRSoftware.InnoSetup"
}

Write-Host "Compiling Celeris Windows Setup.exe..."
& $iscc installer\celeris.iss
Write-Host "Selesai! Installer tersedia di folder release\."
