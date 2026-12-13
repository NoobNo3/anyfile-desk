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
Write-Host "   AnyFile Desk - Free Auto-Fixer & Auto-Updater Setup    " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "Git not found. Please run PUBLISH_TO_GITHUB.bat first."
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI (gh) not found. Please run PUBLISH_TO_GITHUB.bat first."
}

# Verify GitHub login
& gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[AUTH] Logging into GitHub..." -ForegroundColor Yellow
    & gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { throw "GitHub login failed." }
}

# Detect current GitHub repo
$repoFull = (& gh repo view --json nameWithOwner -q .nameWithOwner 2>$null).Trim()
if ([string]::IsNullOrWhiteSpace($repoFull)) {
    throw "Could not detect your GitHub repository. Make sure you ran PUBLISH_TO_GITHUB.bat in this folder first."
}
Write-Host "[OK] Connected to repository: $repoFull" -ForegroundColor Green

# Step 1: Ask for FREE Google AI Studio API key
Write-Host ""
Write-Host "Step 1: Get your 100% FREE Gemini API Key (No credit card required)" -ForegroundColor Yellow
Write-Host "  1. Your browser is opening Google AI Studio (aistudio.google.com/apikey)." -ForegroundColor White
Write-Host "  2. Sign in with your Google account and click 'Create API key'." -ForegroundColor White
Write-Host "  3. Copy the key (starts with AIza...) and paste it below." -ForegroundColor White
Write-Host ""

$openBrowser = Read-Host "Press Enter to open Google AI Studio in your browser (or type S to skip if you already copied your key)"
if ($openBrowser -ne "S" -and $openBrowser -ne "s") {
    Start-Process "https://aistudio.google.com/apikey"
}

Write-Host ""
$apiKey = (Read-Host "Paste your FREE Gemini API key here and press Enter").Trim()
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    throw "No API key entered. Please run ENABLE_AUTOPILOT.bat again and paste your key."
}

Write-Host ""
Write-Host "[1/4] Saving GEMINI_API_KEY securely inside GitHub Secrets..." -ForegroundColor Cyan
$apiKey | & gh secret set GEMINI_API_KEY --repo $repoFull
if ($LASTEXITCODE -ne 0) { throw "Failed to save GEMINI_API_KEY secret." }
Write-Host "[OK] Key saved securely (never written to your code)." -ForegroundColor Green

Write-Host "[2/4] Allowing GitHub Actions to open Pull Requests..." -ForegroundColor Cyan
& gh api -X PUT "repos/$repoFull/actions/permissions/workflow" `
    -f default_workflow_permissions=read `
    -F can_approve_pull_request_reviews=true | Out-Null
Write-Host "[OK] Workflow PR permissions enabled." -ForegroundColor Green

Write-Host "[3/4] Creating smart labels (auto-fix, ai-triaged, ai-pr-opened)..." -ForegroundColor Cyan
& gh label create "auto-fix"       --repo $repoFull --color "22C55E" --description "Owner-approved: let the free AI bot fix this issue and open a PR" --force 2>&1 | Out-Null
& gh label create "ai-triaged"     --repo $repoFull --color "3B82F6" --description "Reviewed and replied to by the daily AI assistant" --force 2>&1 | Out-Null
& gh label create "ai-pr-opened"   --repo $repoFull --color "A855F7" --description "Automated Pull Request opened by AI fixer" --force 2>&1 | Out-Null
& gh label create "ai-needs-human" --repo $repoFull --color "F59E0B" --description "Needs manual maintainer review" --force 2>&1 | Out-Null
Write-Host "[OK] Labels ready." -ForegroundColor Green

Write-Host "[4/4] Uploading Auto-Fixer & Auto-Updater workflows to GitHub..." -ForegroundColor Cyan
& git add .github/dependabot.yml .github/workflows/daily-ai-fixer.yml .github/workflows/auto-release.yml scripts/ai_issue_fixer.py scripts/enable_autopilot.ps1 ENABLE_AUTOPILOT.bat
$statusOut = & git status --porcelain
if (-not [string]::IsNullOrWhiteSpace($statusOut)) {
    & git commit -m "Enable free 24-hour AI issue fixer, Dependabot, and automatic Windows installer releases" | Out-Null
    & git push origin main
    Write-Host "[OK] Pushed automation workflows to GitHub!" -ForegroundColor Green
} else {
    Write-Host "[OK] Automation workflows are already up to date on GitHub." -ForegroundColor Green
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  ALL DONE! Your Free AutoPilot is now LIVE on GitHub!    " -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host ""
Write-Host "How it works from now on (100% Free, Zero Coding):" -ForegroundColor Cyan
Write-Host "  1. Every 24h (and on new issues), the AI replies to users automatically." -ForegroundColor White
Write-Host "  2. If you want the AI to fix an issue, click the green 'auto-fix' label on it." -ForegroundColor White
Write-Host "  3. The AI writes the fix, runs tests, and opens a Pull Request." -ForegroundColor White
Write-Host "  4. Click 'Merge pull request' -> GitHub automatically builds & releases the new AnyFileDesk_Setup.exe!" -ForegroundColor White
Write-Host ""
Start-Process "https://github.com/$repoFull/actions"
