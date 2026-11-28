# Download source archives for the GPL/LGPL components inside the packaged app, to publish next to it.
# Any failed download stops the script, so that a release cannot be assembled without them.
param([Parameter(Mandatory)][string]$OutputFolder)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
New-Item -ItemType Directory -Force $OutputFolder | Out-Null

# Versions must match docs/DEPENDENCY_AUDIT.md. Update both together.
$sources = [ordered]@{
    "pillow-heif-1.9.0-source.tar.gz" = "https://github.com/bigcat88/pillow_heif/archive/refs/tags/v1.9.0.tar.gz"
    "libheif-1.23.7-source.tar.gz"    = "https://github.com/strukturag/libheif/archive/refs/tags/v1.23.7.tar.gz"
    "libde265-1.1.3-source.tar.gz"    = "https://github.com/strukturag/libde265/archive/refs/tags/v1.1.3.tar.gz"
    "x265-4.3-source.tar.gz"          = "https://github.com/Multicorewareinc/x265/archive/refs/tags/4.3.tar.gz"
}
foreach ($name in $sources.Keys) {
    $target = Join-Path $OutputFolder $name
    Invoke-WebRequest -Uri $sources[$name] -OutFile $target -UseBasicParsing
    if ((Get-Item $target).Length -lt 10KB) { throw "$name is unexpectedly small" }
    Write-Host "downloaded $name"
}

@"
# Source code for this release

AWI Transfer: the "Source code" archives of this release (GPL-3.0-only), including the build scripts in packaging/.

Attached here: pillow-heif 1.9.0, libheif 1.23.7, libde265 1.1.3, x265 4.3. pillow-heif's archive contains the
scripts used to build its Windows libraries.

Used unmodified from their projects' official binaries; source is available from:

- Qt 6.12.0:                https://download.qt.io/official_releases/qt/6.12/6.12.0/
- PySide6 / shiboken 6.12.0: https://download.qt.io/official_releases/QtForPython/pyside6/
- FFmpeg 9.0.1 (as built for Qt): https://ffmpeg.org/releases/  and https://code.qt.io/cgit/qt/qtmultimedia.git/
- CPython 3.14.0:           https://www.python.org/downloads/source/
- Pillow 13.0.0:            https://github.com/python-pillow/Pillow
- comtypes 1.5.0:           https://github.com/enthought/comtypes
- OpenSSL:                  https://openssl-library.org/source/

The distributor keeps these available for as long as the release is offered. If a link stops working, contact
vwajin@gmail.com.
"@ | Out-File -Encoding utf8 (Join-Path $OutputFolder "SOURCE.md")
