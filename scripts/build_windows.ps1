# Build CAedit v2.0 Standalone Windows Package (CAedit.exe + Engine + Shared Resources)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

Write-Host "[1/4] Checking Python environment..." -ForegroundColor Cyan
if (-not (Test-Path ".venv_win")) {
    python -m venv .venv_win
}
$Py = Join-Path $RootDir ".venv_win\Scripts\python.exe"
& $Py -m pip install --upgrade pip
& $Py -m pip install -r Windows\requirements_win.txt

Write-Host "[2/4] Cleaning previous dist/build..." -ForegroundColor Cyan
if (Test-Path "dist\CAedit") { Remove-Item -Recurse -Force "dist\CAedit" }
if (Test-Path "dist\CAedit_Windows.zip") { Remove-Item -Force "dist\CAedit_Windows.zip" }

Write-Host "[3/4] Running PyInstaller for CAedit v2.0 (Windows)..." -ForegroundColor Cyan
& $Py -m PyInstaller `
    --noconfirm `
    --onedir `
    --windowed `
    --name "CAedit" `
    --add-data "Windows\ui;Windows\ui" `
    --add-data "Engine;Engine" `
    --add-data "Workspace\CapCut_Templates;Workspace\CapCut_Templates" `
    --add-data "Workspace\Style_Profiles;Workspace\Style_Profiles" `
    --add-data "Workspace\HyperFrames_Library;Workspace\HyperFrames_Library" `
    --add-data "Workspace\Shared_Assets\capcut_catalog.json;Workspace\Shared_Assets" `
    --add-data "Workspace\Shared_Assets\capcut_sfx_library.json;Workspace\Shared_Assets" `
    --add-data ".agents\skills\caedit-director;Skills\caedit-director" `
    Windows\caedit_win.py

Write-Host "[4/4] Creating portable archive dist\CAedit_Windows.zip..." -ForegroundColor Cyan
Compress-Archive -Path "dist\CAedit\*" -DestinationPath "dist\CAedit_Windows.zip" -Force
Write-Host "[OK] Packaged CAedit v2.0 for Windows -> dist\CAedit_Windows.zip" -ForegroundColor Green
