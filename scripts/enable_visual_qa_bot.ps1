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

Write-Host "==============================================================" -ForegroundColor Cyan
Write-Host "   AnyFile Desk - Free AI Visual Tester & Auto-Fixer Setup    " -ForegroundColor Cyan
Write-Host "==============================================================" -ForegroundColor Cyan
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
    throw "Could not detect your GitHub repository. Run this inside your AnyFileDesk folder."
}
Write-Host "[OK] Connected to repository: $repoFull" -ForegroundColor Green

# Ensure qa_artifacts/ stays ignored by git
$gitignorePath = Join-Path $ProjectRoot ".gitignore"
if (Test-Path $gitignorePath) {
    $gi = Get-Content $gitignorePath -Raw
    if ($gi -notmatch "qa_artifacts/") {
        Add-Content -Path $gitignorePath -Value "`r`n# Local Visual QA screenshots`r`nqa_artifacts/"
    }
}

Write-Host "[1/3] Creating QA Bot labels (ai-qa-fix, qa-bug-report)..." -ForegroundColor Cyan
& gh label create "ai-qa-fix"     --repo $repoFull --color "0EA5E9" --description "Automated bug fix PR opened by the AI Visual QA Bot" --force 2>&1 | Out-Null
& gh label create "qa-bug-report" --repo $repoFull --color "F97316" --description "Bug report filed automatically by the AI Visual QA Bot" --force 2>&1 | Out-Null
Write-Host "[OK] Labels ready." -ForegroundColor Green

Write-Host "[2/3] Uploading AI Visual Tester & Auto-Fixer Bot to GitHub..." -ForegroundColor Cyan
& git add .github/workflows/ai-visual-qa.yml scripts/ai_visual_qa_bot.py scripts/enable_visual_qa_bot.ps1 ENABLE_VISUAL_QA_BOT.bat .gitignore
$statusOut = & git status --porcelain
if (-not [string]::IsNullOrWhiteSpace($statusOut)) {
    & git commit -m "Add free AI Visual Tester and Self-Healing Auto-Fixer Bot" | Out-Null
    & git push origin main
    Write-Host "[OK] Pushed Visual QA Bot to GitHub!" -ForegroundColor Green
} else {
    Write-Host "[OK] Visual QA Bot files are already up to date on GitHub." -ForegroundColor Green
}

Write-Host "[3/3] Starting your first live Visual QA test run on GitHub now..." -ForegroundColor Cyan
try {
    & gh workflow run "ai-visual-qa.yml" --repo $repoFull 2>&1 | Out-Null
    Write-Host "[OK] First live Visual QA run triggered!" -ForegroundColor Green
} catch {
    Write-Host "[INFO] Workflow uploaded. You can trigger it anytime from the Actions tab." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "==============================================================" -ForegroundColor Green
Write-Host "  ALL DONE! Your Free AI Visual Tester & Auto-Fixer is LIVE!  " -ForegroundColor Green
Write-Host "==============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "What runs automatically from now on ($0/free):" -ForegroundColor Cyan
Write-Host "  1. Runs on every new update you upload AND every 24 hours (8:30 AM IST)." -ForegroundColor White
Write-Host "  2. Tests Video, Audio, 10KB/50KB Images, PDFs, Docs + real PySide6 UI screenshots." -ForegroundColor White
Write-Host "  3. Free Gemini Vision inspects the screenshots & compressed outputs for visual bugs." -ForegroundColor White
Write-Host "  4. If any bug is found, it writes a fix, re-tests it, and opens a 1-click Merge PR!" -ForegroundColor White
Write-Host ""
Start-Process "https://github.com/$repoFull/actions"
