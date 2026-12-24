<#
.SYNOPSIS
    myTools derlenmis EXE klasorlerini kullanici Windows PATH degiskenine ekler ve eski filecraft/pdfstudio yollarini temizler.
    Boylece herhangi bir PowerShell/CMD penceresinden dogrudan `sscDocTool`, `sscDocTool-cli`, `mindvault`, `briefcast` komutlari calisir.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DistDir = Join-Path $Root "dist"

$Obsolete = @(
    (Join-Path $DistDir "filecraft"),
    (Join-Path $DistDir "pdfstudio")
)

$Targets = @(
    (Join-Path $DistDir "sscdoctool"),
    (Join-Path $DistDir "mindvault"),
    (Join-Path $DistDir "briefcast"),
    $DistDir
) | Where-Object { Test-Path $_ }

if (-not $Targets.Count) {
    throw "dist klasoru bos. Once .\build_all.ps1 calistirin."
}

$CurrentPath = [Environment]::GetEnvironmentVariable("Path", "User")
$Parts = @()
if ($CurrentPath) {
    $Parts = $CurrentPath.Split(";") | Where-Object { $_ -and $_.Trim() -ne "" }
}

$Removed = @()
$CleanParts = @()
foreach ($p in $Parts) {
    if ($Obsolete -contains $p) {
        $Removed += $p
    } else {
        $CleanParts += $p
    }
}

$Added = @()
foreach ($dir in $Targets) {
    if ($CleanParts -notcontains $dir) {
        $CleanParts += $dir
        $Added += $dir
    }
}

if ($Added.Count -gt 0 -or $Removed.Count -gt 0) {
    [Environment]::SetEnvironmentVariable("Path", ($CleanParts -join ";"), "User")
    if ($Removed.Count -gt 0) {
        Write-Host "✓ Eski yollar PATH'ten temizlendi:" -ForegroundColor Yellow
        $Removed | ForEach-Object { Write-Host "  - $_" -ForegroundColor DarkYellow }
    }
    if ($Added.Count -gt 0) {
        Write-Host "✓ Kullanici PATH'ine eklendi:" -ForegroundColor Green
        $Added | ForEach-Object { Write-Host "  + $_" -ForegroundColor Cyan }
    }
    Write-Host "Not: Yeni acilan tum PowerShell/CMD pencerelerinde sscDocTool, sscDocTool-cli, mindvault ve briefcast dogrudan calisacaktir." -ForegroundColor Yellow
} else {
    Write-Host "✓ Tum myTools EXE yollari zaten guncel." -ForegroundColor Green
}
