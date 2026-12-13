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
        "${env:ProgramFiles(x86)}\Git\cmd"
    ) | Where-Object { $_ -and (Test-Path $_) }
    $env:Path = ($extras -join ";") + ";" + $machinePath + ";" + $userPath
}

Refresh-Path

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "   AnyFile Desk - Free Antivirus & Security Hardening     " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git not found. Please run PUBLISH_TO_GITHUB.bat first."
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) not found. Please run PUBLISH_TO_GITHUB.bat first."
}

& gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[AUTH] Signing in to GitHub..." -ForegroundColor Yellow
    & gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { throw "GitHub login failed." }
}

$repoFull = (& gh repo view --json nameWithOwner -q .nameWithOwner 2>$null).Trim()
if ([string]::IsNullOrWhiteSpace($repoFull)) {
    throw "Could not detect your GitHub repository. Make sure you ran PUBLISH_TO_GITHUB.bat in this folder first."
}
Write-Host "[OK] Connected to repository: $repoFull" -ForegroundColor Green

Write-Host "[1/2] Creating red 'security-alert' label on GitHub..." -ForegroundColor Cyan
& gh label create "security-alert" --repo $repoFull --color "DC2626" --description "Blocked: Antivirus or security scanner flagged an unsafe attachment or link" --force 2>&1 | Out-Null
Write-Host "[OK] Security label ready." -ForegroundColor Green

Write-Host "[2/2] Uploading hardened AI fixer & free ClamAV Antivirus scanner to GitHub..." -ForegroundColor Cyan
& git add scripts/ai_issue_fixer.py scripts/scan_issue_attachments.py .github/workflows/virus-scanner.yml scripts/update_security.ps1 UPDATE_SECURITY.bat
$statusOut = & git status --porcelain
if (-not [string]::IsNullOrWhiteSpace($statusOut)) {
    & git commit -m "Add free ClamAV antivirus attachment scanner and prompt-injection hardening" | Out-Null
    & git push origin main
    Write-Host "[OK] Security upgrade pushed to GitHub!" -ForegroundColor Green
} else {
    Write-Host "[OK] Security files are already up to date on GitHub." -ForegroundColor Green
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  SUCCESS! Antivirus & Hardened Security are now LIVE!    " -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host ""
Write-Host "What is protected automatically from now on ($0/free):" -ForegroundColor Cyan
Write-Host "  1. Any uploaded screenshot, video, or file in an issue/comment is scanned by ClamAV." -ForegroundColor White
Write-Host "  2. Fake screenshots (e.g. .exe renamed to .png) and executables inside ZIPs are caught instantly." -ForegroundColor White
Write-Host "  3. Hidden prompt-injection comments are stripped & API keys are hidden during tests." -ForegroundColor White
Write-Host ""
Start-Process "https://github.com/$repoFull/actions"
