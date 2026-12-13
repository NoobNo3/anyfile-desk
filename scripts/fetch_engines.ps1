$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BinDir      = Join-Path $ProjectRoot "vendor\bin"
$QpdfDir     = Join-Path $BinDir "qpdf"

if (-not (Test-Path $BinDir))  { New-Item -ItemType Directory -Path $BinDir -Force | Out-Null }
if (-not (Test-Path $QpdfDir)) { New-Item -ItemType Directory -Path $QpdfDir -Force | Out-Null }

# 1. Fetch official FFmpeg Essentials (gyan.dev)
$ffmpegExe  = Join-Path $BinDir "ffmpeg.exe"
$ffprobeExe = Join-Path $BinDir "ffprobe.exe"

if ((Test-Path $ffmpegExe) -and (Test-Path $ffprobeExe)) {
    Write-Host "[OK] FFmpeg and FFprobe already present in vendor\bin." -ForegroundColor Green
} else {
    Write-Host "[1/2] Downloading official FFmpeg Release Essentials from gyan.dev (~110 MB)..." -ForegroundColor Cyan
    $ffZip = Join-Path $env:TEMP "anyfiledesk_ffmpeg_essentials.zip"
    $ffUrl = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"

    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri $ffUrl -OutFile $ffZip -UseBasicParsing
    $ProgressPreference = "Continue"

    Write-Host "      Extracting ffmpeg.exe and ffprobe.exe..." -ForegroundColor Cyan
    $zip = [System.IO.Compression.ZipFile]::OpenRead($ffZip)
    try {
        foreach ($entry in $zip.Entries) {
            if ($entry.Name -eq "ffmpeg.exe" -or $entry.Name -eq "ffprobe.exe") {
                $target = Join-Path $BinDir $entry.Name
                [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
            }
        }
    } finally {
        $zip.Dispose()
    }
    Remove-Item $ffZip -Force -ErrorAction SilentlyContinue

    if ((Test-Path $ffmpegExe) -and (Test-Path $ffprobeExe)) {
        Write-Host "[OK] FFmpeg ready in vendor\bin." -ForegroundColor Green
    } else {
        throw "Failed to extract ffmpeg.exe / ffprobe.exe."
    }
}

# 2. Fetch official qpdf (Apache 2.0) from GitHub Releases
$qpdfExe = Join-Path $QpdfDir "qpdf.exe"

if (Test-Path $qpdfExe) {
    Write-Host "[OK] qpdf already present in vendor\bin\qpdf." -ForegroundColor Green
} else {
    Write-Host "[2/2] Fetching latest official qpdf Windows 64-bit release from GitHub..." -ForegroundColor Cyan
    try {
        $headers = @{ "User-Agent" = "AnyFileDesk-Builder" }
        $release = Invoke-RestMethod -Uri "https://api.github.com/repos/qpdf/qpdf/releases/latest" -Headers $headers
        $asset = $release.assets | Where-Object { $_.name -match "mingw64\.zip$" } | Select-Object -First 1
        if (-not $asset) {
            $asset = $release.assets | Where-Object { $_.name -match "msvc64\.zip$" } | Select-Object -First 1
        }
        if (-not $asset) {
            $asset = $release.assets | Where-Object { $_.name -match "64.*\.zip$" } | Select-Object -First 1
        }

        if ($asset) {
            $qZip = Join-Path $env:TEMP "anyfiledesk_qpdf.zip"
            Write-Host "      Downloading $($asset.name)..." -ForegroundColor Cyan
            $ProgressPreference = "SilentlyContinue"
            Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $qZip -UseBasicParsing
            $ProgressPreference = "Continue"

            Write-Host "      Extracting qpdf.exe and runtime DLLs..." -ForegroundColor Cyan
            $zip = [System.IO.Compression.ZipFile]::OpenRead($qZip)
            try {
                foreach ($entry in $zip.Entries) {
                    if ($entry.FullName -match "(^|/)bin/[^/]+\.(exe|dll)$") {
                        $target = Join-Path $QpdfDir $entry.Name
                        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
                    }
                }
            } finally {
                $zip.Dispose()
            }
            Remove-Item $qZip -Force -ErrorAction SilentlyContinue

            if (Test-Path $qpdfExe) {
                Write-Host "[OK] qpdf ready in vendor\bin\qpdf." -ForegroundColor Green
            } else {
                Write-Host "[WARN] qpdf.exe not found inside archive. App will fall back to pypdf optimizer." -ForegroundColor Yellow
            }
        } else {
            Write-Host "[WARN] Could not locate qpdf Windows zip asset. App will fall back to pypdf optimizer." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "[WARN] Could not download qpdf ($($_.Exception.Message)). Continuing with pypdf optimizer." -ForegroundColor Yellow
    }
}
