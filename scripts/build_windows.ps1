# Build CAedit v2.0 Standalone ALL-IN-ONE Windows Package
# Bundles: CAedit.exe (PyWebView GUI) + Portable Python 3.11 Runtime + AI Engine Libraries
#          (faster-whisper, opencv, Pillow, numpy, huggingface_hub) + Static ffmpeg.exe/ffprobe.exe
#          + Engine/ + Workspace/ (12 HyperFrames, Style Profiles, CapCut Templates, LUTs) + Skills/
param(
    [string]$Version = "v2.0.2"
)
$ErrorActionPreference = "Stop"
if (-not $Version.StartsWith("v")) { $Version = "v$Version" }

$RootDir = Split-Path -Parent $PSScriptRoot
Set-Location $RootDir

$BuildTmp = Join-Path $RootDir "build_win_tmp"
$DistApp  = Join-Path $RootDir "dist\CAedit"
$DistZip  = Join-Path $RootDir "dist\CAedit-$Version-Windows-x64.zip"

Write-Host "[1/6] Setting up build venv for PyInstaller GUI..." -ForegroundColor Cyan
if (-not (Test-Path ".venv_win")) {
    python -m venv .venv_win
}
$BuildPy = Join-Path $RootDir ".venv_win\Scripts\python.exe"
& $BuildPy -m pip install --upgrade pip
& $BuildPy -m pip install pywebview pyinstaller Pillow

Write-Host "[2/6] Building CAedit.exe (Native PyWebView GUI)..." -ForegroundColor Cyan
if (Test-Path $DistApp)  { Remove-Item -Recurse -Force $DistApp }
if (Test-Path $DistZip)  { Remove-Item -Force $DistZip }
if (Test-Path $BuildTmp) { Remove-Item -Recurse -Force $BuildTmp }
New-Item -ItemType Directory -Force -Path $BuildTmp | Out-Null

& $BuildPy -m PyInstaller `
    --noconfirm `
    --onedir `
    --windowed `
    --name "CAedit" `
    --contents-directory "_internal" `
    --add-data "Windows\ui;Windows\ui" `
    Windows\caedit_win.py

Write-Host "[3/6] Copying Engine/, Workspace/, Skills/ & Windows/ui/ into All-in-One folder..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path "$DistApp\Workspace\Shared_Assets" | Out-Null
New-Item -ItemType Directory -Force -Path "$DistApp\Skills" | Out-Null
New-Item -ItemType Directory -Force -Path "$DistApp\Windows\ui" | Out-Null
New-Item -ItemType Directory -Force -Path "$DistApp\bin" | Out-Null

Copy-Item -Recurse -Force "Engine" "$DistApp\Engine"
Get-ChildItem -Path "$DistApp\Engine" -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -Recurse -Force "Windows\ui\*" "$DistApp\Windows\ui\"
Copy-Item -Recurse -Force "Workspace\CapCut_Templates" "$DistApp\Workspace\CapCut_Templates"
Copy-Item -Recurse -Force "Workspace\Style_Profiles" "$DistApp\Workspace\Style_Profiles"
Copy-Item -Recurse -Force "Workspace\HyperFrames_Library" "$DistApp\Workspace\HyperFrames_Library"
if (Test-Path "Workspace\Shared_Assets\LUTS") { Copy-Item -Recurse -Force "Workspace\Shared_Assets\LUTS" "$DistApp\Workspace\Shared_Assets\LUTS" }
if (Test-Path "Workspace\Shared_Assets\BGM")  { Copy-Item -Recurse -Force "Workspace\Shared_Assets\BGM"  "$DistApp\Workspace\Shared_Assets\BGM" }
Copy-Item -Force "Workspace\Shared_Assets\capcut_catalog.json" "$DistApp\Workspace\Shared_Assets\"
Copy-Item -Force "Workspace\Shared_Assets\capcut_sfx_library.json" "$DistApp\Workspace\Shared_Assets\"
if (Test-Path ".agents\skills\caedit-director") {
    Copy-Item -Recurse -Force ".agents\skills\caedit-director" "$DistApp\Skills\caedit-director"
}

Write-Host "[4/6] Bundling Portable Windows x64 Python 3.11.9 + All AI Engine Libraries..." -ForegroundColor Cyan
$PyRuntime = Join-Path $DistApp "python_runtime"
New-Item -ItemType Directory -Force -Path $PyRuntime | Out-Null
$EmbedZip = Join-Path $BuildTmp "python-3.11.9-embed-amd64.zip"
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip" -OutFile $EmbedZip
Expand-Archive -Path $EmbedZip -DestinationPath $PyRuntime -Force

# Enable site-packages & Engine path in python311._pth
$PthFile = Join-Path $PyRuntime "python311._pth"
@"
python311.zip
.
Lib\site-packages
..\Engine
import site
"@ | Set-Content -Path $PthFile -Encoding ASCII

# Install pip + portable Windows AI stack directly into python_runtime\Lib\site-packages
$GetPip = Join-Path $BuildTmp "get-pip.py"
Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $GetPip
$PortPy = Join-Path $PyRuntime "python.exe"
& $PortPy $GetPip --no-warn-script-location
& $PortPy -m pip install --no-cache-dir --no-warn-script-location `
    "Pillow>=10.3.0" `
    "numpy>=1.26.0" `
    "scipy>=1.11.0" `
    "faster-whisper>=1.0.3" `
    "huggingface_hub>=0.23.0" `
    "opencv-python-headless>=4.9.0" `
    "requests>=2.31.0"

# Trim pip/tests/pycache from portable runtime to keep zip compact & clean
Get-ChildItem -Path $PyRuntime -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "[5/6] Bundling Static Windows x64 ffmpeg.exe & ffprobe.exe..." -ForegroundColor Cyan
$FfZip = Join-Path $BuildTmp "ffmpeg-win64.zip"
$FfExtract = Join-Path $BuildTmp "ffmpeg_out"
try {
    Invoke-WebRequest -Uri "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" -OutFile $FfZip
} catch {
    Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $FfZip
}
Expand-Archive -Path $FfZip -DestinationPath $FfExtract -Force
$FfmpegExe  = Get-ChildItem -Path $FfExtract -Recurse -Filter "ffmpeg.exe"  | Select-Object -First 1
$FfprobeExe = Get-ChildItem -Path $FfExtract -Recurse -Filter "ffprobe.exe" | Select-Object -First 1
if (-not $FfmpegExe -or -not $FfprobeExe) {
    throw "Could not locate ffmpeg.exe / ffprobe.exe in downloaded archive!"
}
Copy-Item -Force $FfmpegExe.FullName  "$DistApp\bin\ffmpeg.exe"
Copy-Item -Force $FfprobeExe.FullName "$DistApp\bin\ffprobe.exe"

Write-Host "[6/6] Smoke-testing All-in-One Windows Runtime & Creating CAedit-$Version-Windows-x64.zip..." -ForegroundColor Cyan
$env:PYTHONUTF8 = "1"
& "$DistApp\bin\ffmpeg.exe" -version | Select-Object -First 1
& $PortPy "$DistApp\Engine\agent_toolkit.py" list-templates | Select-Object -First 12
& $PortPy -c "import PIL, numpy, cv2, faster_whisper, huggingface_hub; print('[OK] All Windows AI libraries imported cleanly!')"

# Clean build temp and zip using optimal compression
Remove-Item -Recurse -Force $BuildTmp
Compress-Archive -Path "$DistApp\*" -DestinationPath $DistZip -CompressionLevel Optimal -Force
$ZipMB = [math]::Round((Get-Item $DistZip).Length / 1MB, 1)
Write-Host "[OK] Packaged Standalone All-in-One CAedit $Version for Windows -> $DistZip ($ZipMB MB)" -ForegroundColor Green
