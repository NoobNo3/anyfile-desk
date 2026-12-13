$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Add-Type -AssemblyName System.IO.Compression.FileSystem

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BinDir      = Join-Path $ProjectRoot "vendor\bin"

if (-not (Test-Path $BinDir)) {
    New-Item -ItemType Directory -Path $BinDir -Force | Out-Null
}

# 1. Fetch official FFmpeg Essentials (GitHub mirror first, gyan.dev & BtbN fallbacks)
$ffmpegExe  = Join-Path $BinDir "ffmpeg.exe"
$ffprobeExe = Join-Path $BinDir "ffprobe.exe"

if ((Test-Path $ffmpegExe) -and (Test-Path $ffprobeExe)) {
    Write-Host "[OK] FFmpeg and FFprobe already present in vendor\bin." -ForegroundColor Green
} else {
    Write-Host "[1/2] Downloading official FFmpeg Release Essentials (~114 MB)..." -ForegroundColor Cyan
    $ffZip = Join-Path $env:TEMP "anyfiledesk_ffmpeg_essentials.zip"
    $ffMirrors = @(
        "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
    )

    $ProgressPreference = "SilentlyContinue"
    $downloaded = $false
    foreach ($url in $ffMirrors) {
        try {
            Write-Host "    Trying FFmpeg mirror: $url" -ForegroundColor Gray
            Invoke-WebRequest -Uri $url -OutFile $ffZip -UseBasicParsing -MaximumRedirection 10
            if ((Test-Path $ffZip) -and ((Get-Item $ffZip).Length -gt 10MB)) {
                $downloaded = $true
                break
            }
        } catch {
            Write-Warning "Mirror unavailable ($url): $($_.Exception.Message)"
        }
    }
    $ProgressPreference = "Continue"

    if (-not $downloaded) {
        throw "Failed to download FFmpeg from all mirrors."
    }

    Write-Host "    Extracting ffmpeg.exe and ffprobe.exe..." -ForegroundColor Cyan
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
        throw "Failed to extract ffmpeg.exe and ffprobe.exe."
    }
}

# 2. Fetch official qpdf Windows 64-bit build (GitHub releases)
$qpdfExe = Join-Path $BinDir "qpdf.exe"

if (Test-Path $qpdfExe) {
    Write-Host "[OK] qpdf already present in vendor\bin." -ForegroundColor Green
} else {
    Write-Host "[2/2] Downloading official qpdf for Windows..." -ForegroundColor Cyan
    $qpdfZip = Join-Path $env:TEMP "anyfiledesk_qpdf.zip"
    $qpdfMirrors = @()

    try {
        $headers = @{ "User-Agent" = "AnyFileDesk-Builder" }
        if ($env:GITHUB_TOKEN) {
            $headers["Authorization"] = "Bearer $($env:GITHUB_TOKEN)"
        }
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/qpdf/qpdf/releases/latest" -Headers $headers -UseBasicParsing
        $asset = $rel.assets | Where-Object { $_.name -match "mingw64\.zip$" } | Select-Object -First 1
        if (-not $asset) {
            $asset = $rel.assets | Where-Object { $_.name -match "msvc64\.zip$" } | Select-Object -First 1
        }
        if ($asset -and $asset.browser_download_url) {
            $qpdfMirrors += $asset.browser_download_url
        }
    } catch {
        Write-Warning "Could not query latest qpdf release API; using direct fallback URL."
    }

    $qpdfMirrors += "https://github.com/qpdf/qpdf/releases/download/v12.4.3/qpdf-12.4.3-mingw64.zip"
    $qpdfMirrors += "https://github.com/qpdf/qpdf/releases/download/v12.4.3/qpdf-12.4.3-msvc64.zip"

    $ProgressPreference = "SilentlyContinue"
    $qpdfDownloaded = $false
    foreach ($url in ($qpdfMirrors | Select-Object -Unique)) {
        try {
            Write-Host "    Trying qpdf mirror: $url" -ForegroundColor Gray
            Invoke-WebRequest -Uri $url -OutFile $qpdfZip -UseBasicParsing -MaximumRedirection 10
            if ((Test-Path $qpdfZip) -and ((Get-Item $qpdfZip).Length -gt 1MB)) {
                $qpdfDownloaded = $true
                break
            }
        } catch {
            Write-Warning "qpdf mirror unavailable ($url): $($_.Exception.Message)"
        }
    }
    $ProgressPreference = "Continue"

    if (-not $qpdfDownloaded) {
        throw "Failed to download qpdf from all mirrors."
    }

    Write-Host "    Extracting qpdf.exe and required DLLs..." -ForegroundColor Cyan
    $zip = [System.IO.Compression.ZipFile]::OpenRead($qpdfZip)
    try {
        foreach ($entry in $zip.Entries) {
            if (($entry.FullName -match "(^|/)bin/") -and ($entry.Name -match "\.(exe|dll)$")) {
                $target = Join-Path $BinDir $entry.Name
                [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $true)
            }
        }
    } finally {
        $zip.Dispose()
    }
    Remove-Item $qpdfZip -Force -ErrorAction SilentlyContinue

    if (Test-Path $qpdfExe) {
        Write-Host "[OK] qpdf ready in vendor\bin." -ForegroundColor Green
    } else {
        throw "Failed to extract qpdf.exe."
    }
}

Write-Host "[DONE] All external engines are ready in vendor\bin." -ForegroundColor Green
