<#
.SYNOPSIS
    myTools icindeki 3 aracin (FileCraft, MindVault, BriefCast) bagimsiz Windows .exe uygulamalarini derler.
    Varsayilan olarak aninda acilis (<1 sn) saglayan --onedir modunda derler; tek dosya icin -OneFile kullanilabilir.
    Derlenen .exe'ler hem cift tikla masaustu arayuzuyle hem de komut satiri (CLI) argumanlariyla calisir.
#>
param(
    [ValidateSet("all", "filecraft", "mindvault", "briefcast", "pdfstudio")]
    [string]$Target = "all",
    [switch]$OneFile,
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
    Remove-Item $DistDir -Recurse -Force -ErrorAction SilentlyContinue
}
New-Item -ItemType Directory -Path $DistDir -Force | Out-Null

$ModeFlag = if ($OneFile) { "--onefile" } else { "--onedir" }

$CommonArgs = @(
    "--noconfirm",
    $ModeFlag,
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

function New-AppShortcut {
    param([string]$ShortcutPath, [string]$TargetExe, [string]$Description)
    try {
        $ws = New-Object -ComObject WScript.Shell
        $sc = $ws.CreateShortcut($ShortcutPath)
        $sc.TargetPath = $TargetExe
        $sc.WorkingDirectory = Split-Path -Parent $TargetExe
        $sc.Description = $Description
        $sc.Save()
    } catch {}
}

function Build-Tool {
    param([string]$Name, [string]$DisplayName, [string]$Entry, [string[]]$ExtraArgs)
    Write-Host "`n=== Derleniyor ($ModeFlag): $Name.exe ===" -ForegroundColor Cyan
    $argsList = @($CommonArgs) + $ExtraArgs + @("--name", $Name, $Entry)
    & $PyInstaller @argsList
    if ($LASTEXITCODE -ne 0) {
        throw "$Name derlenirken hata olustu (exit $LASTEXITCODE)"
    }
    if ($OneFile) {
        $exePath = Join-Path $DistDir "$Name.exe"
        $sizeMb = [math]::Round((Get-Item $exePath).Length / 1MB, 1)
        Write-Host "✓ Hazir: $exePath ($sizeMb MB)" -ForegroundColor Green
    } else {
        $exePath = Join-Path $DistDir "$Name\$Name.exe"
        $dirBytes = (Get-ChildItem (Join-Path $DistDir $Name) -Recurse -File | Measure-Object -Property Length -Sum).Sum
        $sizeMb = [math]::Round($dirBytes / 1MB, 1)
        New-AppShortcut -ShortcutPath (Join-Path $DistDir "$DisplayName.lnk") -TargetExe $exePath -Description "$DisplayName — myTools"
        Write-Host "✓ Hazir: $exePath (klasor toplam $sizeMb MB)" -ForegroundColor Green
    }
}

if ($Target -in @("all", "filecraft")) {
    Build-Tool -Name "filecraft" -DisplayName "FileCraft" `
        -Entry (Join-Path $Root "tools\filecraft\launcher.py") `
        -ExtraArgs @(
            "--paths", (Join-Path $Root "tools\filecraft\src"),
            "--collect-all", "rapidocr_onnxruntime",
            "--collect-all", "py7zr",
            "--hidden-import", "pillow_heif"
        )
}

if ($Target -in @("all", "mindvault")) {
    Build-Tool -Name "mindvault" -DisplayName "MindVault" `
        -Entry (Join-Path $Root "tools\mindvault\launcher.py") `
        -ExtraArgs @(
            "--paths", (Join-Path $Root "tools\mindvault\src"),
            "--hidden-import", "lxml.etree",
            "--hidden-import", "lxml._elementpath"
        )
}

if ($Target -in @("all", "briefcast")) {
    Build-Tool -Name "briefcast" -DisplayName "BriefCast" `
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

if ($Target -in @("all", "pdfstudio")) {
    if ($OneFile) {
        Build-Tool -Name "pdfstudio" -DisplayName "PDFStudio" `
            -Entry (Join-Path $Root "tools\pdfstudio\launcher.py") `
            -ExtraArgs @(
                "--windowed",
                "--icon", (Join-Path $Root "tools\pdfstudio\src\pdfstudio\static\favicon.ico"),
                "--paths", (Join-Path $Root "tools\pdfstudio\src"),
                "--add-data", ((Join-Path $Root "tools\pdfstudio\src\pdfstudio\static") + ";pdfstudio\static"),
                "--collect-all", "rapidocr_onnxruntime"
            )
    } else {
        Write-Host "`n=== Derleniyor (Windowless GUI + CLI): pdfstudio.exe + pdfstudio-cli.exe ===" -ForegroundColor Cyan
        $specPath = Join-Path $Root "tools\pdfstudio\pdfstudio.spec"
        & $PyInstaller --noconfirm --distpath $DistDir --workpath $BuildDir $specPath
        if ($LASTEXITCODE -ne 0) {
            throw "pdfstudio derlenirken hata olustu (exit $LASTEXITCODE)"
        }
        $exePath = Join-Path $DistDir "pdfstudio\pdfstudio.exe"
        $dirBytes = (Get-ChildItem (Join-Path $DistDir "pdfstudio") -Recurse -File | Measure-Object -Property Length -Sum).Sum
        $sizeMb = [math]::Round($dirBytes / 1MB, 1)
        New-AppShortcut -ShortcutPath (Join-Path $DistDir "PDFStudio.lnk") -TargetExe $exePath -Description "PDFStudio — Guvenli Kisisel PDF Okuyucu ve Editor"
        Write-Host "✓ Hazir: $exePath + pdfstudio-cli.exe (klasor toplam $sizeMb MB, SIFIR konsol penceresi!)" -ForegroundColor Green
    }
}

Write-Host "`nTum hedef EXE derlemeleri tamamlandi: $DistDir" -ForegroundColor Green
