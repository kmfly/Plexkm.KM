$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DistDir = Join-Path $RepoRoot "dist"

function Get-AddonVersion([string]$AddonXml) {
    [xml]$xml = Get-Content -LiteralPath $AddonXml -Encoding UTF8
    return [string]$xml.addon.version
}

function Test-AddonZip(
    [string]$ZipPath,
    [string]$AddonId
) {
    $archive = [System.IO.Compression.ZipFile]::OpenRead($ZipPath)

    try {
        $expectedPrefix = "$AddonId/"

        $badEntries = @(
            $archive.Entries |
            Where-Object {
                $_.FullName.Contains("\") -or
                -not $_.FullName.StartsWith(
                    $expectedPrefix,
                    [System.StringComparison]::Ordinal
                )
            }
        )

        if ($badEntries.Count -gt 0) {
            $badEntries |
                Select-Object -First 20 -ExpandProperty FullName

            throw "Invalid ZIP paths found: $ZipPath"
        }

        $addonXmlEntry = $archive.GetEntry("$AddonId/addon.xml")

        if ($null -eq $addonXmlEntry) {
            throw "addon.xml is missing from ZIP: $ZipPath"
        }
    }
    finally {
        $archive.Dispose()
    }

    Write-Host "$AddonId ZIP structure: PASS"
}

function New-AddonZip([string]$AddonId) {
    $AddonDir = Join-Path $RepoRoot $AddonId
    $AddonXml = Join-Path $AddonDir "addon.xml"

    if (-not (Test-Path -LiteralPath $AddonXml)) {
        throw "addon.xml not found: $AddonXml"
    }

    $Version = Get-AddonVersion $AddonXml
    $ZipPath = Join-Path $DistDir ("{0}-{1}.zip" -f $AddonId, $Version)

    New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

    if (Test-Path -LiteralPath $ZipPath) {
        Remove-Item -LiteralPath $ZipPath -Force
    }

    $files = Get-ChildItem -LiteralPath $AddonDir -File -Recurse -Force |
        Where-Object {
            $_.FullName -notmatch '[\\/]__pycache__[\\/]' -and
            $_.Extension -notin ".pyc", ".pyo", ".log"
        } |
        Sort-Object FullName

    $stream = [System.IO.File]::Open(
        $ZipPath,
        [System.IO.FileMode]::Create,
        [System.IO.FileAccess]::ReadWrite,
        [System.IO.FileShare]::None
    )

    $archive = New-Object System.IO.Compression.ZipArchive(
        $stream,
        [System.IO.Compression.ZipArchiveMode]::Create,
        $false
    )

    try {
        foreach ($file in $files) {
            $relativePath = $file.FullName.Substring($AddonDir.Length)
            $relativePath = $relativePath -replace '^[\\/]+', ''
            $relativePath = $relativePath -replace '\\', '/'

            $entryName = "$AddonId/$relativePath"

            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $archive,
                $file.FullName,
                $entryName,
                [System.IO.Compression.CompressionLevel]::Optimal
            ) | Out-Null
        }
    }
    finally {
        $archive.Dispose()
        $stream.Dispose()
    }

    Test-AddonZip -ZipPath $ZipPath -AddonId $AddonId
    Write-Host "Created: $ZipPath"
}

New-AddonZip "plugin.video.plex_km"
New-AddonZip "skin.plex.km"

Write-Host "Build complete."
