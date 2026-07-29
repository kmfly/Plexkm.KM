$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot

$SkinXml = Join-Path $RepoRoot "skin.plex.km\addon.xml"
$PluginXml = Join-Path $RepoRoot "plugin.video.plex_km\addon.xml"

[xml]$Skin = Get-Content -LiteralPath $SkinXml -Encoding UTF8
[xml]$Plugin = Get-Content -LiteralPath $PluginXml -Encoding UTF8

if ($Skin.addon.id -ne "skin.plex.km") { throw "Invalid skin addon id" }
if ($Plugin.addon.id -ne "plugin.video.plex_km") { throw "Invalid plugin addon id" }
if ($Skin.addon.version -ne "1.0.0") { throw "Unexpected skin version: $($Skin.addon.version)" }
if ($Plugin.addon.version -ne "1.0.0") { throw "Unexpected plugin version: $($Plugin.addon.version)" }

$Dependency = $Skin.addon.requires.import | Where-Object { $_.addon -eq "plugin.video.plex_km" }
if (-not $Dependency) { throw "Skin dependency on plugin.video.plex_km is missing" }
if ($Dependency.version -ne "1.0.0") { throw "Unexpected plugin dependency version: $($Dependency.version)" }

$Forbidden = Get-ChildItem -LiteralPath $RepoRoot -Recurse -Force |
    Where-Object {
        ($_.PSIsContainer -and $_.Name -eq "__pycache__") -or
        (-not $_.PSIsContainer -and $_.Extension -in ".pyc", ".pyo", ".log")
    }
if ($Forbidden) {
    $Forbidden | ForEach-Object { Write-Host $_.FullName }
    throw "Runtime/generated files found"
}

Write-Host "Source verification passed."
Write-Host "Skin version: $($Skin.addon.version)"
Write-Host "Plugin version: $($Plugin.addon.version)"
Write-Host "Required plugin version: $($Dependency.version)"
