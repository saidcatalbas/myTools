<#
.SYNOPSIS
    myTools derlenmis EXE klasorlerini kullanici Windows PATH degiskenine ekler.
    Boylece herhangi bir PowerShell/CMD penceresinden dogrudan `filecraft`, `mindvault`, `briefcast` komutlari calisir.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DistDir = Join-Path $Root "dist"

$Targets = @(
    (Join-Path $DistDir "filecraft"),
    (Join-Path $DistDir "mindvault"),
    (Join-Path $DistDir "briefcast"),
    (Join-Path $DistDir "pdfstudio"),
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

$Added = @()
foreach ($dir in $Targets) {
    if ($Parts -notcontains $dir) {
        $Parts += $dir
        $Added += $dir
    }
}

if ($Added.Count -gt 0) {
    [Environment]::SetEnvironmentVariable("Path", ($Parts -join ";"), "User")
    Write-Host "✓ Kullanici PATH'ine eklendi:" -ForegroundColor Green
    $Added | ForEach-Object { Write-Host "  + $_" -ForegroundColor Cyan }
    Write-Host "Not: Yeni acilan tum PowerShell/CMD pencerelerinde filecraft, mindvault ve briefcast dogrudan calisacaktir." -ForegroundColor Yellow
} else {
    Write-Host "✓ Tum myTools EXE yollari zaten PATH icinde." -ForegroundColor Green
}
