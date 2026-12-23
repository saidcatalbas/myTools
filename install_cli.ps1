<#
.SYNOPSIS
    myTools dist klasorunu kullanici Windows PATH degiskenine ekler.
    Boylece herhangi bir PowerShell/CMD penceresinden dogrudan `filecraft`, `mindvault`, `briefcast` komutlari calisir.
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DistDir = Join-Path $Root "dist"

if (-not (Test-Path $DistDir)) {
    Write-Warning "dist klasoru henuz olusturulmamis. Once .\build_all.ps1 calistirin."
    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
}

$CurrentPath = [Environment]::GetEnvironmentVariable("Path", "User")
$Parts = @()
if ($CurrentPath) {
    $Parts = $CurrentPath.Split(";") | Where-Object { $_ -and $_.Trim() -ne "" }
}

if ($Parts -contains $DistDir) {
    Write-Host "✓ Zaten PATH icinde: $DistDir" -ForegroundColor Green
} else {
    $NewPath = ($Parts + $DistDir) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    Write-Host "✓ Kullanici PATH'ine eklendi: $DistDir" -ForegroundColor Green
    Write-Host "Not: Degisikligin etkin olmasi icin yeni bir terminal acin." -ForegroundColor Yellow
}
