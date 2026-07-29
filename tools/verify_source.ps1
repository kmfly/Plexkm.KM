$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PluginId = "plugin.video.km"
$PluginVersion = "1.0.0"
$SkinId = "skin.plex.km"
$SkinVersion = "1.0.3"
$IconRelative = "resources/plexkm_icon_512.png"
$LegacyPluginId = "plugin.video." + "plex_km"

$PluginFolder = Join-Path $RepoRoot $PluginId
$OldPluginFolder = Join-Path $RepoRoot $LegacyPluginId
$SkinFolder = Join-Path $RepoRoot $SkinId
$PluginXmlPath = Join-Path $PluginFolder "addon.xml"
$SkinXmlPath = Join-Path $SkinFolder "addon.xml"

if (-not (Test-Path -LiteralPath $PluginFolder)) {
    throw "plugin.video.km folder is missing"
}

if (Test-Path -LiteralPath $OldPluginFolder) {
    throw "Legacy plugin folder still exists"
}

[xml]$Plugin = Get-Content `
    -LiteralPath $PluginXmlPath `
    -Raw `
    -Encoding UTF8

[xml]$Skin = Get-Content `
    -LiteralPath $SkinXmlPath `
    -Raw `
    -Encoding UTF8

if ([string]$Plugin.addon.id -ne $PluginId) {
    throw "Unexpected plugin id: $($Plugin.addon.id)"
}

if ([string]$Plugin.addon.name -ne $PluginId) {
    throw "Unexpected plugin display name: $($Plugin.addon.name)"
}

if ([string]$Plugin.addon.version -ne $PluginVersion) {
    throw "Unexpected plugin version: $($Plugin.addon.version)"
}

if ([string]$Skin.addon.id -ne $SkinId) {
    throw "Unexpected skin id: $($Skin.addon.id)"
}

if ([string]$Skin.addon.name -ne $SkinId) {
    throw "Unexpected skin display name: $($Skin.addon.name)"
}

if ([string]$Skin.addon.version -ne $SkinVersion) {
    throw "Unexpected skin version: $($Skin.addon.version)"
}

$PluginIconNode = $Plugin.SelectSingleNode(
    "/addon/extension[@point='xbmc.addon.metadata']/assets/icon"
)

$SkinIconNode = $Skin.SelectSingleNode(
    "/addon/extension[@point='xbmc.addon.metadata']/assets/icon"
)

if ($null -eq $PluginIconNode -or $PluginIconNode.InnerText -ne $IconRelative) {
    throw "Plugin icon asset path is invalid"
}

if ($null -eq $SkinIconNode -or $SkinIconNode.InnerText -ne $IconRelative) {
    throw "Skin icon asset path is invalid"
}

Add-Type -AssemblyName System.Drawing

foreach ($iconPath in @(
    (Join-Path $PluginFolder $IconRelative),
    (Join-Path $PluginFolder "icon.png"),
    (Join-Path $PluginFolder "resources\icon.png"),
    (Join-Path $SkinFolder $IconRelative),
    (Join-Path $SkinFolder "resources\icon.png")
)) {
    if (-not (Test-Path -LiteralPath $iconPath)) {
        throw "Icon missing: $iconPath"
    }

    $image = [System.Drawing.Image]::FromFile(
        (Resolve-Path -LiteralPath $iconPath).Path
    )

    try {
        if ($image.Width -ne 512 -or $image.Height -ne 512) {
            throw "Icon is not 512x512: $iconPath"
        }
    }
    finally {
        $image.Dispose()
    }
}

$OldReferences = @()

$ActiveExtensions = @(
    ".py", ".xml", ".json", ".ini",
    ".cfg", ".properties", ".xsp"
)

$ScanFiles = @(
    Get-ChildItem `
        -LiteralPath $PluginFolder `
        -Recurse `
        -File `
        -Force |
    Where-Object {
        $ActiveExtensions -contains $_.Extension.ToLowerInvariant()
    }
)

$ScanFiles += @(
    Get-ChildItem `
        -LiteralPath $SkinFolder `
        -Recurse `
        -File `
        -Force |
    Where-Object {
        $ActiveExtensions -contains $_.Extension.ToLowerInvariant()
    }
)

$BuildScriptPath = Join-Path $RepoRoot "tools\build_release.ps1"

if (Test-Path -LiteralPath $BuildScriptPath) {
    $ScanFiles += Get-Item -LiteralPath $BuildScriptPath
}

$ScanFiles |
Sort-Object FullName -Unique |
ForEach-Object {
    $text = [System.IO.File]::ReadAllText(
        $_.FullName,
        [System.Text.Encoding]::UTF8
    )

    if ($text.Contains($LegacyPluginId)) {
        $OldReferences += $_.FullName
    }
}

if ($OldReferences.Count -gt 0) {
    $OldReferences | ForEach-Object { Write-Host $_ }
    throw "Legacy plugin id remains in runtime, skin, or build files"
}

$Dependency = @(
    $Skin.addon.requires.import |
    Where-Object {
        [string]$_.addon -eq $PluginId
    }
)

if ($Dependency.Count -ne 0) {
    throw "plugin.video.km must not be a required skin dependency"
}

Write-Host "Source verification passed."
Write-Host "Plugin id/name/version: plugin.video.km / plugin.video.km / 1.0.0"
Write-Host "Skin id/name/version: skin.plex.km / skin.plex.km / 1.0.3"
Write-Host "Icons: 512x512 plexkm square assets"
Write-Host "Legacy plugin id references in active files: 0"