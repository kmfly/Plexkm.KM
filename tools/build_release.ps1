$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $RepoRoot "dist"
$StageDir = Join-Path $env:TEMP "Plexkm.KM-build"

function Get-AddonVersion([string]$AddonXml) {
    [xml]$xml = Get-Content -LiteralPath $AddonXml -Encoding UTF8
    return [string]$xml.addon.version
}

function New-AddonZip([string]$AddonId) {
    $AddonDir = Join-Path $RepoRoot $AddonId
    $AddonXml = Join-Path $AddonDir "addon.xml"
    if (-not (Test-Path -LiteralPath $AddonXml)) {
        throw "addon.xml not found: $AddonXml"
    }

    $Version = Get-AddonVersion $AddonXml
    $StageAddonDir = Join-Path $StageDir $AddonId
    $ZipPath = Join-Path $DistDir ("{0}-{1}.zip" -f $AddonId, $Version)

    New-Item -ItemType Directory -Force -Path $StageAddonDir | Out-Null
    Copy-Item -Path (Join-Path $AddonDir "*") -Destination $StageAddonDir -Recurse -Force

    Get-ChildItem -LiteralPath $StageAddonDir -Directory -Recurse -Force |
        Where-Object { $_.Name -eq "__pycache__" } |
        Remove-Item -Recurse -Force
    Get-ChildItem -LiteralPath $StageAddonDir -File -Recurse -Force |
        Where-Object { $_.Extension -in ".pyc", ".pyo", ".log" } |
        Remove-Item -Force

    if (Test-Path -LiteralPath $ZipPath) {
        Remove-Item -LiteralPath $ZipPath -Force
    }
    Compress-Archive -LiteralPath $StageAddonDir -DestinationPath $ZipPath -CompressionLevel Optimal
    Write-Host "Created: $ZipPath"
}

if (Test-Path -LiteralPath $StageDir) {
    Remove-Item -LiteralPath $StageDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $DistDir, $StageDir | Out-Null

try {
    New-AddonZip "plugin.video.plex_km"
    New-AddonZip "skin.plex.km"
}
finally {
    if (Test-Path -LiteralPath $StageDir) {
        Remove-Item -LiteralPath $StageDir -Recurse -Force
    }
}

Write-Host "Build complete."
