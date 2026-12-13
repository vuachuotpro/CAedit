# Build All-in-One Windows 1-Click Installer (CAedit-v<Ver>-Windows-Setup.exe)
# Bundles: CAedit.exe (with CAedit.ico) + Embedded Python 3.11 + AI libs + FFmpeg + Oswald & iCiel Panton + WebView2/VC++ bootstrappers
param(
    [string]$Version = "2.1.1"
)

$ErrorActionPreference = "Stop"
$VerClean = $Version.TrimStart("v")
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$DistApp = Join-Path $Root "dist\CAedit-Windows-x64"
$BuildTmp = Join-Path $Root "dist\_win_build_tmp"
if (Test-Path $DistApp) { Remove-Item -Recurse -Force $DistApp }
if (Test-Path $BuildTmp) { Remove-Item -Recurse -Force $BuildTmp }
New-Item -ItemType Directory -Force -Path $DistApp, $BuildTmp | Out-Null

Write-Host "[1/6] Installing PyInstaller + PyWebView + psutil for GUI wrapper..." -ForegroundColor Cyan
python -m pip install --upgrade pip pyinstaller pywebview psutil pillow

Write-Host "[2/6] Building CAedit.exe (with CAedit.ico + Engine imports)..." -ForegroundColor Cyan
$IconPath = Join-Path $Root "Windows\CAedit.ico"
$UiPath = Join-Path $Root "Windows\ui"
$EnginePath = Join-Path $Root "Engine"
pyinstaller `
  --noconfirm `
  --clean `
  --windowed `
  --name "CAedit" `
  --icon "$IconPath" `
  --paths "$EnginePath" `
  --collect-all "webview" `
  --collect-all "clr_loader" `
  --collect-all "pythonnet" `
  --hidden-import "platform_compat" `
  --hidden-import "theme_packs" `
  --hidden-import "psutil" `
  --hidden-import "webview" `
  --contents-directory "_internal" `
  --add-data "$UiPath;Windows\ui" `
  --distpath "$BuildTmp\pyi_dist" `
  --workpath "$BuildTmp\pyi_work" `
  --specpath "$BuildTmp" `
  (Join-Path $Root "Windows\caedit_win.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

Copy-Item -Recurse -Force "$BuildTmp\pyi_dist\CAedit\*" $DistApp

Write-Host "[3/6] Copying CAedit Engine, Workspace, Skills & Fonts..." -ForegroundColor Cyan
Copy-Item -Recurse -Force "Engine" "$DistApp\Engine"
Copy-Item -Recurse -Force "Workspace" "$DistApp\Workspace"
Copy-Item -Recurse -Force "Windows\ui" "$DistApp\Windows\ui"
if (Test-Path ".agents\skills\caedit-director") {
    New-Item -ItemType Directory -Force -Path "$DistApp\Skills\caedit-director" | Out-Null
    Copy-Item -Recurse -Force ".agents\skills\caedit-director\*" "$DistApp\Skills\caedit-director"
}
Get-ChildItem -Path $DistApp -Include "__pycache__","*.pyc",".DS_Store" -Recurse -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "[4/6] Bundling Embedded Python 3.11 + AI Dependencies (zero manual install)..." -ForegroundColor Cyan
$PyZip = Join-Path $BuildTmp "python-3.11.9-embed-amd64.zip"
$PyEnv = Join-Path $DistApp "python_env"
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip" -OutFile $PyZip
Expand-Archive -Path $PyZip -DestinationPath $PyEnv -Force

$PthFile = Get-ChildItem -Path $PyEnv -Filter "python*._pth" | Select-Object -First 1
$PthLines = Get-Content $PthFile.FullName | ForEach-Object { if ($_ -match "^#\s*import site") { "import site" } else { $_ } }
$PthLines += "Lib\site-packages"
$PthLines += "..\Engine"
Set-Content -Path $PthFile.FullName -Value $PthLines -Encoding ASCII

$GetPip = Join-Path $BuildTmp "get-pip.py"
Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $GetPip
$PortPy = Join-Path $PyEnv "python.exe"
& $PortPy $GetPip --no-warn-script-location
& $PortPy -m pip install --no-cache-dir --no-warn-script-location `
  faster-whisper huggingface-hub opencv-python-headless Pillow numpy psutil soundfile scipy

Write-Host "[5/6] Bundling FFmpeg + Local VLM Runtime (llama-server.exe) + WebView2 & VC++ Bootstrappers..." -ForegroundColor Cyan
$BinDir = Join-Path $DistApp "bin"
$LlamaDir = Join-Path $BinDir "llama"
$RedistDir = Join-Path $DistApp "redist"
New-Item -ItemType Directory -Force -Path $BinDir, $LlamaDir, $RedistDir | Out-Null

$FfZip = Join-Path $BuildTmp "ffmpeg.zip"
Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $FfZip
Expand-Archive -Path $FfZip -DestinationPath "$BuildTmp\ffmpeg" -Force
$FfExe = Get-ChildItem -Path "$BuildTmp\ffmpeg" -Filter "ffmpeg.exe" -Recurse | Select-Object -First 1
$FpExe = Get-ChildItem -Path "$BuildTmp\ffmpeg" -Filter "ffprobe.exe" -Recurse | Select-Object -First 1
Copy-Item $FfExe.FullName "$BinDir\ffmpeg.exe"
Copy-Item $FpExe.FullName "$BinDir\ffprobe.exe"

# Bundle verified standalone llama.cpp Windows x64 CPU runtime (works on Intel, AMD, and Snapdragon ARM64 via bundled vc_redist.x64, zero Vulkan/ARM64 DLL crashes!)
$LlamaRelHeaders = @{ "User-Agent" = "CAedit-CI-Builder" }
if ($env:GITHUB_TOKEN) { $LlamaRelHeaders["Authorization"] = "Bearer $env:GITHUB_TOKEN" }
$LlamaReleases = Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10" -Headers $LlamaRelHeaders
$LlamaAsset = $null
foreach ($rel in $LlamaReleases) {
    $LlamaAsset = $rel.assets | Where-Object { $_.name -like "*win-cpu-x64.zip" } | Select-Object -First 1
    if ($LlamaAsset) { break }
}
if (-not $LlamaAsset) { throw "Could not locate llama.cpp win-cpu-x64.zip release asset!" }
$LlamaZip = Join-Path $BuildTmp "llama-cpu-x64.zip"
Write-Host "  Downloading $($LlamaAsset.name)..." -ForegroundColor DarkCyan
Invoke-WebRequest -Uri $LlamaAsset.browser_download_url -OutFile $LlamaZip
Expand-Archive -Path $LlamaZip -DestinationPath "$BuildTmp\llama_ext" -Force
$LlamaServerExe = Get-ChildItem -Path "$BuildTmp\llama_ext" -Filter "llama-server.exe" -Recurse | Select-Object -First 1
if (-not $LlamaServerExe) { throw "llama-server.exe not found inside $($LlamaAsset.name)!" }
# Copy llama-server.exe + all its sibling DLLs (ggml*.dll, llama.dll, mtmd.dll, libomp*, etc.)
Copy-Item -Force "$($LlamaServerExe.DirectoryName)\llama-server.exe" "$LlamaDir\"
Get-ChildItem -Path $LlamaServerExe.DirectoryName -Filter "*.dll" | ForEach-Object { Copy-Item -Force $_.FullName "$LlamaDir\" }

# Official WebView2 Evergreen Bootstrapper (~1.7 MB) + VC++ Redistributable x64 (~24 MB)
Invoke-WebRequest -Uri "https://go.microsoft.com/fwlink/p/?LinkId=2124703" -OutFile "$RedistDir\MicrosoftEdgeWebview2Setup.exe"
Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile "$RedistDir\vc_redist.x64.exe"

Write-Host "[6/6] Verifying Python AI Engine + Bundled llama-server.exe & Compiling 1-Click Installer..." -ForegroundColor Cyan
& $PortPy -c "import PIL, numpy, cv2, faster_whisper, huggingface_hub, psutil; print('[OK] Windows AI Engine verified!')"
& $PortPy "$DistApp\Engine\agent_toolkit.py" inspect-catalog | Select-Object -First 12
$LlamaHelp = & "$LlamaDir\llama-server.exe" --help 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) { throw "Bundled llama-server.exe failed to run (exit $LASTEXITCODE)!" }
if ($LlamaHelp -notmatch "--mmproj") { throw "Bundled llama-server.exe does not support --mmproj!" }
Write-Host "[OK] Bundled llama-server.exe verified on real Windows (--mmproj supported, all DLLs intact)!" -ForegroundColor Green

# Locate Inno Setup Compiler (pre-installed on GitHub Actions windows-latest)
$Iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    (Get-Command iscc.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) not found! Install via 'choco install innosetup' or GitHub Actions windows-latest."
}

& $Iscc "/DAppVersion=$VerClean" (Join-Path $Root "scripts\CAedit_Setup.iss")

Remove-Item -Recurse -Force $BuildTmp
$SetupExe = Join-Path $Root "dist\CAedit-v$VerClean-Windows-Setup.exe"
$SetupMB = [math]::Round((Get-Item $SetupExe).Length / 1MB, 1)
Write-Host "[OK] Built 1-Click Windows Installer -> $SetupExe ($SetupMB MB)" -ForegroundColor Green
