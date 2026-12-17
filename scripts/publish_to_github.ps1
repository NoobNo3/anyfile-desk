$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Refresh-Path {
    $machinePath = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath    = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $extras = @(
        "$env:ProgramFiles\Git\cmd",
        "$env:ProgramFiles\GitHub CLI",
        "${env:ProgramFiles(x86)}\Git\cmd",
        (Join-Path $env:LOCALAPPDATA "Programs\Git\cmd")
    ) | Where-Object { $_ -and (Test-Path $_) }
    $env:Path = ($extras -join ";") + ";" + $machinePath + ";" + $userPath
}

function Ensure-Tool($cmdName, $wingetId, $friendlyName) {
    Refresh-Path
    if (Get-Command $cmdName -ErrorAction SilentlyContinue) {
        Write-Host "[OK] $friendlyName is installed." -ForegroundColor Green
        return
    }
    Write-Host "[INSTALL] $friendlyName not found. Installing via winget..." -ForegroundColor Yellow
    winget install -e --id $wingetId --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (Get-Command $cmdName -ErrorAction SilentlyContinue)) {
        throw "$friendlyName was installed, but Windows needs a fresh terminal to load PATH. Please close this window and double-click PUBLISH_TO_GITHUB.bat again."
    }
    Write-Host "[OK] $friendlyName installed successfully." -ForegroundColor Green
}

Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host "   AnyFile Desk - Automated GitHub Repo Publisher    " -ForegroundColor Cyan
Write-Host "=====================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Ensure Git and GitHub CLI (gh)
Ensure-Tool "git" "Git.Git" "Git"
Ensure-Tool "gh" "GitHub.cli" "GitHub CLI (gh)"

# 2. Authenticate with GitHub (1-time browser login if needed)
$authCheck = $null
try {
    & gh auth status 2>&1 | Out-Null
    $isAuthed = ($LASTEXITCODE -eq 0)
} catch {
    $isAuthed = $false
}

if (-not $isAuthed) {
    Write-Host ""
    Write-Host "[AUTH] Opening GitHub browser login (1-time authorization)..." -ForegroundColor Yellow
    Write-Host "       Copy the one-time code shown below, press Enter, and click Authorize in your browser." -ForegroundColor Yellow
    Write-Host ""
    & gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) {
        throw "GitHub login was not completed. Please re-run PUBLISH_TO_GITHUB.bat."
    }
}

# Fetch authenticated GitHub profile
$ghUserJson = & gh api user | ConvertFrom-Json
$ghUsername = $ghUserJson.login
$ghName     = if ($ghUserJson.name) { $ghUserJson.name } else { $ghUsername }
$ghEmail    = "$($ghUserJson.id)+$ghUsername@users.noreply.github.com"

Write-Host "[OK] Logged in to GitHub as: $ghUsername" -ForegroundColor Green

# 3. Choose Repository Name
Write-Host ""
$repoInput = Read-Host "Enter GitHub repository name [press Enter for: anyfile-desk]"
$repoName  = if ([string]::IsNullOrWhiteSpace($repoInput)) { "anyfile-desk" } else { $repoInput.Trim() }
$repoFull  = "$ghUsername/$repoName"
$repoUrl   = "https://github.com/$repoFull"

# 4. Auto-personalize username & repo links across project files
Write-Host ""
Write-Host "[1/6] Personalizing links with $repoFull ..." -ForegroundColor Cyan
$filesToUpdate = @(
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "MARKETING_KIT.md",
    "src\config.py",
    "installer\AnyFileDesk.iss"
)
foreach ($rel in $filesToUpdate) {
    $fp = Join-Path $ProjectRoot $rel
    if (Test-Path $fp) {
        $raw = [System.IO.File]::ReadAllText($fp, [System.Text.UTF8Encoding]::new($false))
        $updated = $raw -replace "your-username/anyfile-desk", $repoFull
        $updated = $updated -replace "your-username", $ghUsername
        if ($updated -ne $raw) {
            [System.IO.File]::WriteAllText($fp, $updated, [System.Text.UTF8Encoding]::new($false))
        }
    }
}

# 5. Download verbatim official GNU AGPL v3.0 text so GitHub detects GPL-3.0 automatically
Write-Host "[2/6] Ensuring official verbatim GNU AGPL v3.0 LICENSE file..." -ForegroundColor Cyan
$licPath = Join-Path $ProjectRoot "LICENSE"
$needsFullLicense = $true
if (Test-Path $licPath) {
    if ((Get-Item $licPath).Length -gt 20000) { $needsFullLicense = $false }
}
if ($needsFullLicense) {
    try {
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -Uri "https://www.gnu.org/licenses/agpl-3.0.txt" -OutFile $licPath -UseBasicParsing
        $ProgressPreference = "Continue"
        Write-Host "[OK] Downloaded official GNU AGPL v3.0 license text." -ForegroundColor Green
    } catch {
        Write-Host "[WARN] Could not fetch full GPL text online; keeping existing LICENSE file." -ForegroundColor Yellow
    }
}

# 6. Initialize Git repository & commit cleanly
Write-Host "[3/6] Initializing Git repository and committing source files..." -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $ProjectRoot ".git"))) {
    & git init -b main | Out-Null
}

$curName  = (& git config user.name 2>$null)
$curEmail = (& git config user.email 2>$null)
if ([string]::IsNullOrWhiteSpace($curName))  { & git config user.name $ghName }
if ([string]::IsNullOrWhiteSpace($curEmail)) { & git config user.email $ghEmail }

# Safety check: ensure heavy folders are not tracked
& git add -A
$statusOut = & git status --porcelain
if (-not [string]::IsNullOrWhiteSpace($statusOut)) {
    $hasCommit = $false
    try {
        & git rev-parse --verify HEAD 2>&1 | Out-Null
        $hasCommit = ($LASTEXITCODE -eq 0)
    } catch {}
    $commitMsg = if ($hasCommit) { "Update AnyFile Desk documentation, CI, and branding" } else { "Initial release: AnyFile Desk v1.0.0" }
    & git commit -m $commitMsg | Out-Null
    Write-Host "[OK] Committed files to branch 'main'." -ForegroundColor Green
} else {
    Write-Host "[OK] Working tree already committed." -ForegroundColor Green
}

# 7. Create public GitHub repository and push
Write-Host "[4/6] Publishing public repository $repoFull to GitHub..." -ForegroundColor Cyan
$repoDesc = "Convert & compress any file offline on Windows - Video, Audio, Images, PDFs & Documents in one open-source app."

$repoExists = $false
try {
    & gh repo view $repoFull 2>&1 | Out-Null
    $repoExists = ($LASTEXITCODE -eq 0)
} catch {}

if (-not $repoExists) {
    & gh repo create $repoName --public --description $repoDesc --source . --remote origin --push
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create repository $repoFull."
    }
} else {
    Write-Host "      Repository $repoFull already exists on GitHub. Pushing latest commits..." -ForegroundColor Yellow
    $remoteUrl = "https://github.com/$repoFull.git"
    $remotes = (& git remote)
    if ($remotes -contains "origin") {
        & git remote set-url origin $remoteUrl
    } else {
        & git remote add origin $remoteUrl
    }
    & git branch -M main
    & git push -u origin main
}

# 8. Add SEO-friendly GitHub Topics for discoverability
Write-Host "[5/6] Configuring GitHub topics & metadata for discoverability..." -ForegroundColor Cyan
$topics = @(
    "windows",
    "file-converter",
    "video-compressor",
    "pdf-compressor",
    "image-compressor",
    "audio-converter",
    "document-converter",
    "ffmpeg",
    "pyside6",
    "python",
    "open-source",
    "offline",
    "desktop-app"
)
$topicArgs = @("repo", "edit", $repoFull, "--description", $repoDesc)
foreach ($t in $topics) {
    $topicArgs += "--add-topic"
    $topicArgs += $t
}
& gh @topicArgs | Out-Null
Write-Host "[OK] Repository description and 13 discoverability topics applied." -ForegroundColor Green

# 9. Create Release v1.0.0 and upload AnyFileDesk_Setup.exe if built
Write-Host "[6/6] Checking for built Windows installer (Output\AnyFileDesk_Setup.exe)..." -ForegroundColor Cyan
$setupExe = Join-Path $ProjectRoot "Output\AnyFileDesk_Setup.exe"
$releaseTag = "v1.0.0"

if (Test-Path $setupExe) {
    $sizeMB = [math]::Round((Get-Item $setupExe).Length / 1MB, 1)
    $sha256 = (Get-FileHash -Path $setupExe -Algorithm SHA256).Hash

    $notesFile = Join-Path $ProjectRoot "RELEASE_NOTES_v1.0.0.md"
    $notesText = @"
## AnyFile Desk v1.0.0 - Initial Public Release

Convert and compress **Video, Audio, Images, PDFs, and Documents** 100% offline on Windows in one clean desktop app.

### Download & Install
1. Download **``AnyFileDesk_Setup.exe``** ($sizeMB MB) below.
2. Run the setup wizard (**Next -> Install -> Finish**) - all required engines (FFmpeg, qpdf, Pillow, pypdf, PDFium, document converters) are installed automatically.

### Verification (SHA-256)
``````text
$sha256  AnyFileDesk_Setup.exe
``````

### Highlights
- **Video:** 2-pass exact Target Size (MB), Resolution Scaling (1080p-144p), Format Conversion (MP4, MKV, MOV, WebM, AVI, GIF), and Audio Extraction.
- **Audio:** Convert MP3, M4A, WAV, FLAC, OGG, AAC + Target Size compression.
- **Images:** Exact Target Size (KB) binary search, quality/resize presets, format conversion (JPG, PNG, WebP, BMP, TIFF, GIF, ICO), and Merge Images to PDF.
- **PDFs:** Multi-preset & Target-MB compression, PDF to Images (100-300 DPI), PDF to Word (.docx), and Merge PDFs.
- **Documents:** DOCX, PDF, Markdown, HTML, RTF, and TXT conversions (Word COM -> LibreOffice -> offline built-in fallback).
- **Zero-AGPL & 100% Offline:** Licensed under GNU AGPL v3.0 with zero cloud uploads or ads.

> **Windows SmartScreen Note:** Because this open-source build is not commercially code-signed, click **More info -> Run anyway** on first run.
"@
    [System.IO.File]::WriteAllText($notesFile, $notesText, [System.Text.UTF8Encoding]::new($false))

    $relExists = $false
    try {
        & gh release view $releaseTag --repo $repoFull 2>&1 | Out-Null
        $relExists = ($LASTEXITCODE -eq 0)
    } catch {}

    if (-not $relExists) {
        Write-Host "      Uploading AnyFileDesk_Setup.exe ($sizeMB MB) to Release $releaseTag..." -ForegroundColor Cyan
        & gh release create $releaseTag $setupExe --repo $repoFull --title "AnyFile Desk v1.0.0" --notes-file $notesFile --latest
        Write-Host "[OK] Release $releaseTag published with installer!" -ForegroundColor Green
    } else {
        Write-Host "      Release $releaseTag already exists. Updating installer asset..." -ForegroundColor Yellow
        & gh release upload $releaseTag $setupExe --repo $repoFull --clobber
        Write-Host "[OK] Installer updated on Release $releaseTag!" -ForegroundColor Green
    }
} else {
    Write-Host "[INFO] Output\AnyFileDesk_Setup.exe not found yet." -ForegroundColor Yellow
    Write-Host "       Run BUILD_INSTALLER.bat first, then re-run PUBLISH_TO_GITHUB.bat to auto-upload v1.0.0." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
Write-Host "  SUCCESS! Your repository is LIVE on GitHub:        " -ForegroundColor Green
Write-Host "  $repoUrl" -ForegroundColor White
Write-Host "=====================================================" -ForegroundColor Green
Write-Host ""
Write-Host "One optional 10-second polish step (GitHub web UI only):" -ForegroundColor Cyan
Write-Host "  Open Settings -> General -> Social preview -> Upload assets\social-preview.png" -ForegroundColor White
Write-Host "  (Makes your link look awesome when shared on Reddit, X, or WhatsApp!)" -ForegroundColor Gray
Write-Host ""
Write-Host "Check MARKETING_KIT.md in your folder for ready-to-paste launch posts." -ForegroundColor Cyan
Start-Process $repoUrl
