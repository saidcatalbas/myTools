<#
.SYNOPSIS
    myTools icindeki 3 aracin (sscDocTool, MindVault, BriefCast) bagimsiz Windows .exe uygulamalarini derler.
    Varsayilan olarak aninda acilis (<1 sn) saglayan --onedir modunda derler; tek dosya icin -OneFile kullanilabilir.
    sscDocTool saf penceresiz GUI (sscDocTool.exe) + eslikci CLI (sscDocTool-cli.exe) olarak derlenir.
#>
param(
    [ValidateSet("all", "sscdoctool", "mindvault", "briefcast")]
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
        $sc.IconLocation = "$TargetExe,0"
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

if ($Target -in @("all", "sscdoctool")) {
    if ($OneFile) {
        Build-Tool -Name "sscDocTool" -DisplayName "sscDocTool" `
            -Entry (Join-Path $Root "tools\sscdoctool\launcher.py") `
            -ExtraArgs @(
                "--windowed",
                "--icon", (Join-Path $Root "tools\sscdoctool\src\sscdoctool\static\favicon.ico"),
                "--paths", (Join-Path $Root "tools\sscdoctool\src"),
                "--add-data", ((Join-Path $Root "tools\sscdoctool\src\sscdoctool\static") + ";sscdoctool\static"),
                "--collect-all", "rapidocr_onnxruntime",
                "--collect-all", "py7zr",
                "--hidden-import", "pillow_heif"
            )
    } else {
        Write-Host "`n=== Derleniyor (Windowless GUI + CLI): sscDocTool.exe + sscDocTool-cli.exe ===" -ForegroundColor Cyan
        $specPath = Join-Path $Root "tools\sscdoctool\sscdoctool.spec"
        & $PyInstaller --noconfirm --distpath $DistDir --workpath $BuildDir $specPath
        if ($LASTEXITCODE -ne 0) {
            throw "sscDocTool derlenirken hata olustu (exit $LASTEXITCODE)"
        }
        $exePath = Join-Path $DistDir "sscdoctool\sscDocTool.exe"
        $dirBytes = (Get-ChildItem (Join-Path $DistDir "sscdoctool") -Recurse -File | Measure-Object -Property Length -Sum).Sum
        $sizeMb = [math]::Round($dirBytes / 1MB, 1)
        New-AppShortcut -ShortcutPath (Join-Path $DistDir "sscDocTool.lnk") -TargetExe $exePath -Description "sscDocTool — Guvenli PDF, Belge ve Dosya Studyosu"
        Write-Host "✓ Hazir: $exePath + sscDocTool-cli.exe (klasor toplam $sizeMb MB, SIFIR konsol penceresi!)" -ForegroundColor Green
    }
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

Write-Host "`nTum hedef EXE derlemeleri tamamlandi: $DistDir" -ForegroundColor Green
