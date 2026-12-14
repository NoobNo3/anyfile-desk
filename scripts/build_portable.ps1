param(
    [Parameter(Mandatory = $true)]
    [string]$Version,
    [string]$OutDir = "release_assets"
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DistDir     = Join-Path $ProjectRoot "dist"
$VendorBin   = Join-Path $ProjectRoot "vendor\bin"
$OutPath     = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $ProjectRoot $OutDir }

if (-not (Test-Path $OutPath)) {
    New-Item -ItemType Directory -Path $OutPath -Force | Out-Null
}

$VerClean   = $Version.TrimStart("v")
$TagName    = "v$VerClean"
$FolderName = "AnyFileDesk-Portable-$TagName-x64"
$StageRoot  = Join-Path $env:TEMP ("anyfiledesk_portable_" + [Guid]::NewGuid().ToString("N"))
$StageApp   = Join-Path $StageRoot $FolderName
New-Item -ItemType Directory -Path $StageApp -Force | Out-Null

try {
    $OneDirExe  = Join-Path $DistDir "AnyFileDesk\AnyFileDesk.exe"
    $OneFileExe = Join-Path $DistDir "AnyFileDesk.exe"

    if (Test-Path $OneDirExe) {
        Write-Host "[portable] Packaging onedir PyInstaller build..." -ForegroundColor Cyan
        Copy-Item -Path (Join-Path $DistDir "AnyFileDesk\*") -Destination $StageApp -Recurse -Force
    } elseif (Test-Path $OneFileExe) {
        Write-Host "[portable] Packaging onefile PyInstaller build..." -ForegroundColor Cyan
        Copy-Item -Path $OneFileExe -Destination $StageApp -Force
    } else {
        throw "Could not find dist\AnyFileDesk\AnyFileDesk.exe or dist\AnyFileDesk.exe. Run PyInstaller build first."
    }

    $HasFfmpeg = Get-ChildItem -Path $StageApp -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $HasFfmpeg -and (Test-Path $VendorBin)) {
        $TargetVendor = Join-Path $StageApp "vendor\bin"
        New-Item -ItemType Directory -Path $TargetVendor -Force | Out-Null
        Copy-Item -Path (Join-Path $VendorBin "*") -Destination $TargetVendor -Recurse -Force
    }

    Set-Content -Path (Join-Path $StageApp "portable.flag") -Value "portable=true`nversion=$TagName" -Encoding UTF8
    $ReadmePortable = @"
AnyFile Desk $TagName (Portable Windows x64)
============================================

1. Extract this entire folder anywhere you like (Desktop, Documents, USB drive).
2. Double-click AnyFileDesk.exe to launch.
3. No installation or admin rights required. Everything runs 100% offline.

Official releases & updates:
https://github.com/NoobNo3/anyfile-desk/releases
"@
    Set-Content -Path (Join-Path $StageApp "README_PORTABLE.txt") -Value $ReadmePortable -Encoding UTF8

    $ZipFile = Join-Path $OutPath "$FolderName.zip"
    if (Test-Path $ZipFile) {
        Remove-Item -Path $ZipFile -Force
    }

    [System.IO.Compression.ZipFile]::CreateFromDirectory(
        $StageRoot,
        $ZipFile,
        [System.IO.Compression.CompressionLevel]::Optimal,
        $false
    )

    if (-not (Test-Path $ZipFile)) {
        throw "Failed to create portable zip at $ZipFile"
    }

    $SizeMB = [Math]::Round((Get-Item $ZipFile).Length / 1MB, 1)
    Write-Host "[OK] Created portable archive: $ZipFile ($SizeMB MB)" -ForegroundColor Green
} finally {
    if (Test-Path $StageRoot) {
        Remove-Item -Path $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
