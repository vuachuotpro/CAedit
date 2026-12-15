# Build All-in-One Windows 1-Click Installer (x64 or Native ARM64)
# Bundles: CAedit.exe (with CAedit.ico) + Embedded Python + AI libs + FFmpeg + llama-server.exe + Oswald & iCiel Panton + WebView2/VC++ bootstrappers
param(
    [string]$Version = "1.0.0",
    [ValidateSet("x64", "arm64")]
    [string]$Arch = "x64",
    [string]$PrebuiltGuiDir = ""
)

$ErrorActionPreference = "Stop"
$VerClean = $Version.TrimStart("v")
$IsArm64 = ($Arch -eq "arm64")
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$DistApp = Join-Path $Root "dist\CAedit-Windows-$Arch"
$BuildTmp = Join-Path $Root "dist\_win_build_tmp_$Arch"
if (Test-Path $DistApp) { Remove-Item -Recurse -Force $DistApp }
if (Test-Path $BuildTmp) { Remove-Item -Recurse -Force $BuildTmp }
New-Item -ItemType Directory -Force -Path $DistApp, $BuildTmp | Out-Null

if ($PrebuiltGuiDir) {
    Write-Host "[1/6] & [2/6] Using verified prebuilt x64 GUI shell from $PrebuiltGuiDir (zero .NET 8 dependency on ARM64)..." -ForegroundColor Cyan
    $PreExe = Join-Path $PrebuiltGuiDir "CAedit.exe"
    $PreInt = Join-Path $PrebuiltGuiDir "_internal"
    if (-not (Test-Path $PreExe)) { throw "Prebuilt CAedit.exe not found at $PreExe" }
    if (-not (Test-Path $PreInt)) { throw "Prebuilt _internal folder not found at $PreInt" }
    Copy-Item -Force $PreExe $DistApp
    Copy-Item -Recurse -Force $PreInt "$DistApp\_internal"
} else {
    Write-Host "[1/6] Installing PyInstaller + PyWebView + psutil for GUI wrapper ($Arch)..." -ForegroundColor Cyan
    python -m pip install --upgrade pip pyinstaller pywebview psutil pillow

    Write-Host "[2/6] Building CAedit.exe ($Arch, with CAedit.ico + Engine imports)..." -ForegroundColor Cyan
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
}

Write-Host "[3/6] Copying CAedit Engine, Workspace, Skills & Fonts..." -ForegroundColor Cyan
Copy-Item -Recurse -Force "Engine" "$DistApp\Engine"
Copy-Item -Recurse -Force "Workspace" "$DistApp\Workspace"
Copy-Item -Recurse -Force "Windows\ui" "$DistApp\Windows\ui"
if (Test-Path ".agents\skills\caedit-director") {
    New-Item -ItemType Directory -Force -Path "$DistApp\Skills\caedit-director" | Out-Null
    Copy-Item -Recurse -Force ".agents\skills\caedit-director\*" "$DistApp\Skills\caedit-director"
}
Get-ChildItem -Path $DistApp -Include "__pycache__","*.pyc",".DS_Store" -Recurse -Force | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

Write-Host "[4/6] Bundling Embedded Python ($Arch) + Native AI Dependencies..." -ForegroundColor Cyan
$PyEnv = Join-Path $DistApp "python_env"
if ($IsArm64) {
    # Python 3.12 ARM64 has full prebuilt win_arm64 wheels for numpy, opencv, ctranslate2, av, onnxruntime, scipy, pillow, psutil!
    $PyZipUrl = "https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-arm64.zip"
    $PyZip = Join-Path $BuildTmp "python-3.12.8-embed-arm64.zip"
} else {
    $PyZipUrl = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip"
    $PyZip = Join-Path $BuildTmp "python-3.11.9-embed-amd64.zip"
}
Invoke-WebRequest -Uri $PyZipUrl -OutFile $PyZip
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
if ($LASTEXITCODE -ne 0) { throw "get-pip failed with exit code $LASTEXITCODE" }
& $PortPy -m pip install --no-cache-dir --no-warn-script-location --only-binary=:all: `
  faster-whisper huggingface-hub opencv-python-headless Pillow numpy psutil soundfile scipy
if ($LASTEXITCODE -ne 0) { throw "pip install AI dependencies failed with exit code $LASTEXITCODE" }

Write-Host "[5/6] Bundling FFmpeg + Local VLM Runtime (llama-server.exe $Arch) + WebView2 & VC++ Bootstrappers..." -ForegroundColor Cyan
$BinDir = Join-Path $DistApp "bin"
$LlamaDir = Join-Path $BinDir "llama"
$RedistDir = Join-Path $DistApp "redist"
New-Item -ItemType Directory -Force -Path $BinDir, $LlamaDir, $RedistDir | Out-Null

function Download-WithRetry {
    param(
        [string[]]$Urls,
        [string]$OutFile,
        [int]$Retries = 3
    )
    foreach ($u in $Urls) {
        for ($i = 1; $i -le $Retries; $i++) {
            try {
                Write-Host "  Downloading $u (try $i/$Retries)..." -ForegroundColor DarkGray
                Invoke-WebRequest -Uri $u -OutFile $OutFile -UseBasicParsing
                if ((Test-Path $OutFile) -and ((Get-Item $OutFile).Length -gt 1024)) {
                    return
                }
            } catch {
                Write-Host "  [WARN] Download failed ($($_.Exception.Message))" -ForegroundColor Yellow
                Start-Sleep -Seconds (3 * $i)
            }
        }
    }
    throw "All download mirrors failed for $OutFile"
}

$FfZip = Join-Path $BuildTmp "ffmpeg.zip"
Download-WithRetry -Urls @(
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
) -OutFile $FfZip
Expand-Archive -Path $FfZip -DestinationPath "$BuildTmp\ffmpeg" -Force
$FfExe = Get-ChildItem -Path "$BuildTmp\ffmpeg" -Filter "ffmpeg.exe" -Recurse | Select-Object -First 1
$FpExe = Get-ChildItem -Path "$BuildTmp\ffmpeg" -Filter "ffprobe.exe" -Recurse | Select-Object -First 1
Copy-Item $FfExe.FullName "$BinDir\ffmpeg.exe"
Copy-Item $FpExe.FullName "$BinDir\ffprobe.exe"

# Bundle verified standalone llama.cpp Windows CPU runtime (native ARM64 for Snapdragon, x64 for Intel/AMD)
$LlamaPattern = if ($IsArm64) { "*win-cpu-arm64.zip" } else { "*win-cpu-x64.zip" }
$LlamaRelHeaders = @{ "User-Agent" = "CAedit-CI-Builder" }
if ($env:GITHUB_TOKEN) { $LlamaRelHeaders["Authorization"] = "Bearer $env:GITHUB_TOKEN" }
$LlamaReleases = Invoke-RestMethod -Uri "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=10" -Headers $LlamaRelHeaders
$LlamaAsset = $null
foreach ($rel in $LlamaReleases) {
    $LlamaAsset = $rel.assets | Where-Object { $_.name -like $LlamaPattern } | Select-Object -First 1
    if ($LlamaAsset) { break }
}
if (-not $LlamaAsset) { throw "Could not locate llama.cpp $LlamaPattern release asset!" }
$LlamaZip = Join-Path $BuildTmp "llama-cpu-$Arch.zip"
Write-Host "  Downloading $($LlamaAsset.name)..." -ForegroundColor DarkCyan
Invoke-WebRequest -Uri $LlamaAsset.browser_download_url -OutFile $LlamaZip
Expand-Archive -Path $LlamaZip -DestinationPath "$BuildTmp\llama_ext" -Force
$LlamaServerExe = Get-ChildItem -Path "$BuildTmp\llama_ext" -Filter "llama-server.exe" -Recurse | Select-Object -First 1
if (-not $LlamaServerExe) { throw "llama-server.exe not found inside $($LlamaAsset.name)!" }
Copy-Item -Force "$($LlamaServerExe.DirectoryName)\llama-server.exe" "$LlamaDir\"
Get-ChildItem -Path $LlamaServerExe.DirectoryName -Filter "*.dll" | ForEach-Object { Copy-Item -Force $_.FullName "$LlamaDir\" }

# Official WebView2 Evergreen Bootstrapper + VC++ Redistributables
# Hybrid ARM64 uses x64 GUI shell + native ARM64 AI Engine -> bundle BOTH vc_redist.x64.exe & vc_redist.arm64.exe
Invoke-WebRequest -Uri "https://go.microsoft.com/fwlink/p/?LinkId=2124703" -OutFile "$RedistDir\MicrosoftEdgeWebview2Setup.exe"
Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.x64.exe" -OutFile "$RedistDir\vc_redist.x64.exe"
if ($IsArm64) {
    Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.arm64.exe" -OutFile "$RedistDir\vc_redist.arm64.exe"
}

Write-Host "[6/6] QC: Verifying GUI Shell + Python AI Engine + Bundled llama-server.exe ($Arch) & Compiling 1-Click Installer..." -ForegroundColor Cyan
if (-not (Test-Path "$DistApp\CAedit.exe")) { throw "QC failed: CAedit.exe missing in $DistApp" }
if (-not (Test-Path "$DistApp\_internal\webview\lib\WebBrowserInterop.x64.dll")) {
    throw "QC failed: WebBrowserInterop.x64.dll missing in $DistApp\_internal (GUI shell broken)"
}
if ($IsArm64) {
    & $PortPy -c "import platform, sys, PIL, numpy, cv2, faster_whisper, ctranslate2, huggingface_hub, psutil, archive_indexer, vector_store; m=platform.machine().upper(); print('[OK] Windows AI Engine + v2.2 Archive/Vector verified on', m, 'ct2_cpu=', ctranslate2.get_supported_compute_types('cpu')); assert m == 'ARM64', f'Expected ARM64, got {m}'"
} else {
    & $PortPy -c "import platform, PIL, numpy, cv2, faster_whisper, ctranslate2, huggingface_hub, psutil, archive_indexer, vector_store; print('[OK] Windows AI Engine + v2.2 Archive/Vector verified on', platform.machine(), 'ct2_cpu=', ctranslate2.get_supported_compute_types('cpu'))"
}
if ($LASTEXITCODE -ne 0) { throw "Bundled Python AI Engine QC failed!" }
$CatalogOut = & $PortPy "$DistApp\Engine\agent_toolkit.py" inspect-catalog
if ($LASTEXITCODE -ne 0) { throw "agent_toolkit inspect-catalog QC failed!" }
$CatalogOut | Select-Object -First 12
$LlamaHelp = & "$LlamaDir\llama-server.exe" --help 2>&1 | Out-String
if ($LASTEXITCODE -ne 0) { throw "Bundled llama-server.exe ($Arch) failed to run (exit $LASTEXITCODE)!" }
if ($LlamaHelp -notmatch "--mmproj") { throw "Bundled llama-server.exe ($Arch) does not support --mmproj!" }
Write-Host "[OK] Bundled llama-server.exe ($Arch) verified on real Windows (--mmproj supported, all DLLs intact)!" -ForegroundColor Green

# Locate Inno Setup Compiler (auto-install via choco/winget on windows-11-arm if not preinstalled)
$Iscc = @(
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
    "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
    (Get-Command iscc.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if (-not $Iscc) {
    Write-Host "  Inno Setup 6 not preinstalled on runner -> installing automatically..." -ForegroundColor Yellow
    if (Get-Command choco -ErrorAction SilentlyContinue) {
        choco install innosetup -y --no-progress
    } else {
        winget install --id JRSoftware.InnoSetup --silent --accept-package-agreements --accept-source-agreements
    }
    $Iscc = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        "${env:LOCALAPPDATA}\Programs\Inno Setup 6\ISCC.exe",
        (Get-Command iscc.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) not found!"
}

& $Iscc "/DAppVersion=$VerClean" "/DAppArch=$Arch" (Join-Path $Root "scripts\CAedit_Setup.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed with exit code $LASTEXITCODE" }

Remove-Item -Recurse -Force $BuildTmp
$SetupBase = if ($IsArm64) { "CAedit-Pro-v$VerClean-Windows-arm64-Setup" } else { "CAedit-Pro-v$VerClean-Windows-Setup" }
$SetupExe = Join-Path $Root "dist\$SetupBase.exe"
$SetupZip = Join-Path $Root "dist\$SetupBase.zip"
if (Test-Path $SetupZip) { Remove-Item -Force $SetupZip }
# Wrap .exe inside .zip so Chrome Safe Browsing does not flag direct .exe download
Compress-Archive -Path $SetupExe -DestinationPath $SetupZip -CompressionLevel NoCompression -Force
$SetupMB = [math]::Round((Get-Item $SetupZip).Length / 1MB, 1)
Write-Host "[OK] Built & zipped 1-Click Windows ($Arch) Installer -> $SetupZip ($SetupMB MB)" -ForegroundColor Green
