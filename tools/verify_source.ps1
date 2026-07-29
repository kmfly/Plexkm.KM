$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ExpectedSkinVersion = "1.0.2"
$ExpectedPluginVersion = "1.0.2"

$SkinXml = Join-Path $RepoRoot "skin.plex.km\addon.xml"
$PluginXml = Join-Path $RepoRoot "plugin.video.plex_km\addon.xml"
$StartupXml = Join-Path $RepoRoot "skin.plex.km\xml\Startup.xml"
$ServicePy = Join-Path $RepoRoot "plugin.video.plex_km\service.py"
$IncludesButtonsXml = Join-Path $RepoRoot "skin.plex.km\xml\Includes_Buttons.xml"
$DialogAddonInfoXml = Join-Path $RepoRoot "skin.plex.km\xml\DialogAddonInfo.xml"
$SkinIcon = Join-Path $RepoRoot "skin.plex.km\resources\icon.png"
$StartupLogo = Join-Path $RepoRoot "skin.plex.km\media\startup\plexkm_white_v4.png"

[xml]$Skin = Get-Content -LiteralPath $SkinXml -Encoding UTF8
[xml]$Plugin = Get-Content -LiteralPath $PluginXml -Encoding UTF8

if ($Skin.addon.id -ne "skin.plex.km") {
    throw "Invalid skin addon id"
}

if ($Plugin.addon.id -ne "plugin.video.plex_km") {
    throw "Invalid plugin addon id"
}

if ($Skin.addon.version -ne $ExpectedSkinVersion) {
    throw "Unexpected skin version: $($Skin.addon.version)"
}

if ($Plugin.addon.version -ne $ExpectedPluginVersion) {
    throw "Unexpected plugin version: $($Plugin.addon.version)"
}

$Dependency = @(
    $Skin.addon.requires.import |
    Where-Object {
        $_.addon -eq "plugin.video.plex_km"
    }
)

if ($Dependency.Count -ne 0) {
    throw "plugin.video.plex_km must not be a required skin dependency"
}

$StartupText = Get-Content `
    -LiteralPath $StartupXml `
    -Raw `
    -Encoding UTF8

if (-not $StartupText.Contains(
    "KM repository for Kodi의 비디오 애드온에서 Plex KM을 설치해 주세요."
)) {
    throw "Unified repository installation notice is missing"
}

$ServiceText = Get-Content `
    -LiteralPath $ServicePy `
    -Raw `
    -Encoding UTF8

foreach ($marker in @(
    "AUTOSTART_HOME_WAIT_V1916",
    "AUTOSTART_HOME_RESUME_V1916",
    "INSTALL_GATE_STATE_V1917",
    "INSTALL_GATE_NOTICE_V1917",
    "INSTALL_GATE_PASS_V1917",
    "bidirectional_install_skin_active_gate"
)) {
    if (-not $ServiceText.Contains($marker)) {
        throw "Required service marker is missing: $marker"
    }
}

$runIndex = $ServiceText.IndexOf("def run():")

if ($runIndex -lt 0) {
    throw "run() function is missing"
}

$runText = $ServiceText.Substring($runIndex)

$gateIndex = $runText.IndexOf(
    "    if not _wait_for_pkm_skin_active_v1917(monitor):"
)

$initializationIndex = $runText.IndexOf(
    '    _ensure_kodi_splash_disabled_v1737(reason="service_startup_v1737")'
)

if ($gateIndex -lt 0) {
    throw "v1917 startup gate call is missing"
}

if ($initializationIndex -lt 0) {
    throw "PKM initialization call is missing"
}

if ($gateIndex -gt $initializationIndex) {
    throw "v1917 startup gate must run before PKM initialization"
}

$IncludesText = Get-Content `
    -LiteralPath $IncludesButtonsXml `
    -Raw `
    -Encoding UTF8

$DialogText = Get-Content `
    -LiteralPath $DialogAddonInfoXml `
    -Raw `
    -Encoding UTF8

if (-not $IncludesText.Contains('<include name="AddonInfoDialogButton">')) {
    throw "AddonInfoDialogButton include is missing"
}

if (-not $IncludesText.Contains('<include name="AddonInfoDialogToggleButton">')) {
    throw "AddonInfoDialogToggleButton include is missing"
}

if (
    ([regex]::Matches(
        $DialogText,
        '<include content="AddonInfoDialogButton">'
    ).Count) -ne 5
) {
    throw "AddonInfoDialogButton usage count must be 5"
}

if (
    ([regex]::Matches(
        $DialogText,
        '<include content="AddonInfoDialogToggleButton">'
    ).Count) -ne 2
) {
    throw "AddonInfoDialogToggleButton usage count must be 2"
}

if ($DialogText.Contains('<include content="InfoDialogButton">')) {
    throw "Shared InfoDialogButton must not remain in DialogAddonInfo.xml"
}

if ($DialogText.Contains('<include content="InfoDialogToggleButton">')) {
    throw "Shared InfoDialogToggleButton must not remain in DialogAddonInfo.xml"
}

$id13 = [regex]::Match(
    $DialogText,
    '(?s)<control type="radiobutton" id="13">.*?</control>'
)

if (-not $id13.Success) {
    throw "DialogAddonInfo control id 13 is missing"
}

if (-not $id13.Value.Contains('<radiowidth>64</radiowidth>')) {
    throw "DialogAddonInfo control id 13 width is not 64"
}

if (-not $id13.Value.Contains('<radioheight>64</radioheight>')) {
    throw "DialogAddonInfo control id 13 height is not 64"
}

$SkinIconHash = (
    Get-FileHash `
        -LiteralPath $SkinIcon `
        -Algorithm SHA256
).Hash

$StartupLogoHash = (
    Get-FileHash `
        -LiteralPath $StartupLogo `
        -Algorithm SHA256
).Hash

if ($SkinIconHash -ne $StartupLogoHash) {
    throw "Skin icon is not the exact plexkm_white_v4.png original"
}

$Forbidden = Get-ChildItem `
    -LiteralPath $RepoRoot `
    -Recurse `
    -Force |
    Where-Object {
        ($_.PSIsContainer -and $_.Name -eq "__pycache__") -or
        (
            -not $_.PSIsContainer -and
            $_.Extension -in ".pyc", ".pyo", ".log"
        )
    }

if ($Forbidden) {
    $Forbidden |
        ForEach-Object {
            Write-Host $_.FullName
        }

    throw "Runtime/generated files found"
}

Write-Host "Source verification passed."
Write-Host "Skin version: $($Skin.addon.version)"
Write-Host "Plugin version: $($Plugin.addon.version)"
Write-Host "Addon info icons: 64x64 square, add-on dialog only"
Write-Host "Skin icon: exact plexkm_white_v4.png original"
Write-Host "Repository label: KM repository for Kodi"