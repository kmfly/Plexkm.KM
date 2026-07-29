$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$ExpectedVersion = "1.0.1"

$SkinXml = Join-Path $RepoRoot "skin.plex.km\addon.xml"
$PluginXml = Join-Path $RepoRoot "plugin.video.plex_km\addon.xml"
$StartupXml = Join-Path $RepoRoot "skin.plex.km\xml\Startup.xml"
$ServicePy = Join-Path $RepoRoot "plugin.video.plex_km\service.py"

[xml]$Skin = Get-Content -LiteralPath $SkinXml -Encoding UTF8
[xml]$Plugin = Get-Content -LiteralPath $PluginXml -Encoding UTF8

if ($Skin.addon.id -ne "skin.plex.km") { throw "Invalid skin addon id" }
if ($Plugin.addon.id -ne "plugin.video.plex_km") { throw "Invalid plugin addon id" }
if ($Skin.addon.version -ne $ExpectedVersion) { throw "Unexpected skin version: $($Skin.addon.version)" }
if ($Plugin.addon.version -ne $ExpectedVersion) { throw "Unexpected plugin version: $($Plugin.addon.version)" }

$Dependency = @(
    $Skin.addon.requires.import |
    Where-Object { $_.addon -eq "plugin.video.plex_km" }
)

if ($Dependency.Count -ne 0) {
    throw "plugin.video.plex_km must not be a required skin dependency"
}

$StartupText = Get-Content -LiteralPath $StartupXml -Raw -Encoding UTF8
if (-not $StartupText.Contains("Plexkm.KM 저장소의 비디오 애드온에서 Plex KM을 설치해 주세요.")) {
    throw "Manual plugin installation notice is missing"
}

$ServiceText = Get-Content -LiteralPath $ServicePy -Raw -Encoding UTF8
if (-not $ServiceText.Contains("AUTOSTART_HOME_WAIT_V1916")) {
    throw "Modal wait marker is missing"
}
if (-not $ServiceText.Contains("AUTOSTART_HOME_RESUME_V1916")) {
    throw "Modal resume marker is missing"
}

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
Write-Host "Installation flow: skin first, plugin manual"