<#
.SYNOPSIS
    myTools icindeki 3 aracin (FileCraft, MindVault, BriefCast) bagimsiz Windows .exe dosyalarini derler.
    Derlenen .exe'ler hem cift tikla masaustu arayuzuyle hem de komut satiri (CLI) argumanlariyla calisir.
#>
param(
    [ValidateSet("all", "filecraft", "mindvault", "briefcast")]
    [string]$Target = "all",
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PyInstaller = Join-Path $Root ".venv\Scripts\pyinstaller.exe"

if (-not (Test-Path $PyInstaller)) {
    throw "PyInstaller bulunamadi: $PyInstaller. Once sanal ortam kurulumunu tamamlayin."
}

$DistDir = Join-Path $Root "dist"
$BuildDir = Join-Path $Root "build"

if ($Clean) {
    Remove-Item $BuildDir -Recurse -Force -ErrorAction SilentlyContinue
}

$CommonArgs = @(
    "--noconfirm",
    "--onefile",
    "--console",
    "--distpath", $DistDir,
    "--workpath", $BuildDir,
    "--specpath", $BuildDir,
    "--paths", (Join-Path $Root "shared"),
    "--hidden-import", "uvicorn.logging",
    "--hidden-import", "uvicorn.loops",
    "--hidden-import", "uvicorn.loops.auto",
    "--hidden-import", "uvicorn.protocols",
    "--hidden-import", "uvicorn.protocols.http",
    "--hidden-import", "uvicorn.protocols.http.auto",
    "--hidden-import", "uvicorn.protocols.websockets",
    "--hidden-import", "uvicorn.protocols.websockets.auto",
    "--hidden-import", "uvicorn.lifespan",
    "--hidden-import", "uvicorn.lifespan.on",
    "--hidden-import", "multipart",
    "--hidden-import", "tkinter",
    "--hidden-import", "tkinter.filedialog",
    "--collect-data", "certifi"
)

function Build-Tool {
    param([string]$Name, [string]$Entry, [string[]]$ExtraArgs)
    Write-Host "`n=== Derleniyor: $Name.exe ===" -ForegroundColor Cyan
    $argsList = @($CommonArgs) + $ExtraArgs + @("--name", $Name, $Entry)
    & $PyInstaller @argsList
    if ($LASTEXITCODE -ne 0) {
        throw "$Name derlenirken hata olustu (exit $LASTEXITCODE)"
    }
    $exePath = Join-Path $DistDir "$Name.exe"
    $sizeMb = [math]::Round((Get-Item $exePath).Length / 1MB, 1)
    Write-Host "✓ Hazir: $exePath ($sizeMb MB)" -ForegroundColor Green
}

if ($Target -in @("all", "filecraft")) {
    Build-Tool -Name "filecraft" `
        -Entry (Join-Path $Root "tools\filecraft\launcher.py") `
        -ExtraArgs @(
            "--paths", (Join-Path $Root "tools\filecraft\src"),
            "--collect-all", "rapidocr_onnxruntime",
            "--collect-all", "py7zr",
            "--hidden-import", "pillow_heif"
        )
}

if ($Target -in @("all", "mindvault")) {
    Build-Tool -Name "mindvault" `
        -Entry (Join-Path $Root "tools\mindvault\launcher.py") `
        -ExtraArgs @(
            "--paths", (Join-Path $Root "tools\mindvault\src"),
            "--hidden-import", "lxml.etree",
            "--hidden-import", "lxml._elementpath"
        )
}

if ($Target -in @("all", "briefcast")) {
    Build-Tool -Name "briefcast" `
        -Entry (Join-Path $Root "tools\briefcast\launcher.py") `
        -ExtraArgs @(
            "--paths", (Join-Path $Root "tools\briefcast\src"),
            "--paths", (Join-Path $Root "tools\mindvault\src"),
            "--collect-all", "faster_whisper",
            "--collect-binaries", "ctranslate2",
            "--collect-binaries", "av",
            "--collect-all", "onnxruntime",
            "--hidden-import", "yt_dlp"
        )
}

Write-Host "`nTum hedef EXE derlemeleri tamamlandi: $DistDir" -ForegroundColor Green
