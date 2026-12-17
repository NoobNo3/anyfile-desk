$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  AnyFile Desk - Automated Build Pipeline" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# ---------------------------------------------------------------------------
# Step 1/5: Detect Python 3 safely (no single-element array indexing traps)
# ---------------------------------------------------------------------------
$PyExe     = $null
$PyPreArgs = @()

$candidates = @(
    @{ Name = "python";  Args = @() },
    @{ Name = "python3"; Args = @() },
    @{ Name = "py";      Args = @("-3") }
)

foreach ($cand in $candidates) {
    $cmd = Get-Command $cand.Name -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }

    $exePath = $cmd.Source
    $preArgs = @($cand.Args)
    try {
        $global:LASTEXITCODE = 0
        $verRaw = & $exePath @preArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')" 2>$null
        $verStr = (($verRaw | Out-String).Trim())
        if ($LASTEXITCODE -eq 0 -and ($verStr -match '^3\.')) {
            $PyExe     = $exePath
            $PyPreArgs = $preArgs
            Write-Host "[Step 1/5] Python $verStr detected: $PyExe" -ForegroundColor Green
            break
        }
    } catch {
        continue
    }
}

if (-not $PyExe) {
    throw "Python 3 was not found on PATH. Please install Python 3.12+ and try again."
}

# ---------------------------------------------------------------------------
# Step 2/5: Prepare build Python environment
# On GitHub Actions, reuse active Python if PySide6 + PyInstaller are ready;
# otherwise create/update local .venv safely.
# ---------------------------------------------------------------------------
$BuildPyExe  = $null
$BuildPyArgs = @()

$useActiveCI = $false
if ($env:GITHUB_ACTIONS -eq "true") {
    try {
        $global:LASTEXITCODE = 0
        & $PyExe @PyPreArgs -c "import PySide6, PyInstaller" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $useActiveCI = $true
        }
    } catch {
        $useActiveCI = $false
    }
}

if ($useActiveCI) {
    $BuildPyExe  = $PyExe
    $BuildPyArgs = $PyPreArgs
    Write-Host "[Step 2/5] Using pre-configured GitHub Actions Python environment." -ForegroundColor Green
} else {
    $VenvDir = Join-Path $ProjectRoot ".venv"
    $VenvPy  = Join-Path $VenvDir "Scripts\python.exe"

    if (-not (Test-Path $VenvPy)) {
        Write-Host "[Step 2/5] Creating virtual environment (.venv)..." -ForegroundColor Cyan
        $global:LASTEXITCODE = 0
        & $PyExe @PyPreArgs -m venv $VenvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPy)) {
            throw "Failed to create virtual environment at $VenvDir."
        }
    } else {
        Write-Host "[Step 2/5] Reusing existing virtual environment (.venv)..." -ForegroundColor Cyan
    }

    $BuildPyExe  = $VenvPy
    $BuildPyArgs = @()

    Write-Host "           Installing/verifying dependencies in .venv..." -ForegroundColor Gray
    $global:LASTEXITCODE = 0
    & $BuildPyExe -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip in .venv." }

    $global:LASTEXITCODE = 0
    & $BuildPyExe -m pip install -r (Join-Path $ProjectRoot "requirements.txt") pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install Python dependencies in .venv." }

    $global:LASTEXITCODE = 0
    & $BuildPyExe -m pip install --no-deps "pdf2docx>=0.5.13"
    if ($LASTEXITCODE -ne 0) { throw "Failed to install pdf2docx in .venv." }
    Write-Host "[Step 2/5] Virtual environment ready." -ForegroundColor Green
}

# ---------------------------------------------------------------------------
# Step 3/5: Ensure external engines (FFmpeg, FFprobe, qpdf) are present
# ---------------------------------------------------------------------------
Write-Host "[Step 3/5] Verifying external engines (FFmpeg and qpdf)..." -ForegroundColor Cyan
$FetchScript = Join-Path $PSScriptRoot "fetch_engines.ps1"
if (-not (Test-Path $FetchScript)) {
    throw "Missing scripts\fetch_engines.ps1."
}
$global:LASTEXITCODE = 0
& $FetchScript
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {
    throw "fetch_engines.ps1 failed with exit code $LASTEXITCODE."
}

$BinDir = Join-Path $ProjectRoot "vendor\bin"
if (-not (Test-Path (Join-Path $BinDir "ffmpeg.exe"))) {
    throw "Required engine binary missing after fetch: vendor\bin\ffmpeg.exe"
}
if (-not (Test-Path (Join-Path $BinDir "qpdf\qpdf.exe")) -and -not (Test-Path (Join-Path $BinDir "qpdf.exe"))) {
    throw "Required engine binary missing after fetch: vendor\bin\qpdf\qpdf.exe"
}
Write-Host "[Step 3/5] External engines verified in vendor\bin." -ForegroundColor Green

# ---------------------------------------------------------------------------
# Step 4/5: Build AnyFileDesk executable via PyInstaller
# ---------------------------------------------------------------------------
Write-Host "[Step 4/5] Building AnyFileDesk.exe with PyInstaller..." -ForegroundColor Cyan
$SpecFile = Join-Path $ProjectRoot "AnyFileDesk.spec"
if (-not (Test-Path $SpecFile)) {
    throw "Missing AnyFileDesk.spec at project root."
}

$global:LASTEXITCODE = 0
& $BuildPyExe @BuildPyArgs -m PyInstaller --noconfirm --clean AnyFileDesk.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE."
}

$OneDirExe  = Join-Path $ProjectRoot "dist\AnyFileDesk\AnyFileDesk.exe"
$OneFileExe = Join-Path $ProjectRoot "dist\AnyFileDesk.exe"
if (-not (Test-Path $OneDirExe) -and -not (Test-Path $OneFileExe)) {
    throw "PyInstaller finished but AnyFileDesk.exe was not found in dist\."
}
Write-Host "[Step 4/5] PyInstaller build succeeded." -ForegroundColor Green

# ---------------------------------------------------------------------------
# Step 5/5: Build Windows Setup Installer via Inno Setup (ISCC.exe)
# ---------------------------------------------------------------------------
Write-Host "[Step 5/5] Compiling Windows Setup installer with Inno Setup..." -ForegroundColor Cyan
$IssFile = Get-ChildItem -Path (Join-Path $ProjectRoot "installer") -Filter "*.iss" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $IssFile) {
    throw "No Inno Setup (.iss) script found in installer\."
}

$IsccExe = $null
$isccCmd = Get-Command iscc -ErrorAction SilentlyContinue
if ($isccCmd) {
    $IsccExe = $isccCmd.Source
} else {
    $isccPaths = @(
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    foreach ($p in $isccPaths) {
        if ($p -and (Test-Path $p)) {
            $IsccExe = $p
            break
        }
    }
}

if (-not $IsccExe) {
    throw "Inno Setup 6 (ISCC.exe) was not found. Install Inno Setup 6 and retry."
}

Write-Host "           Using ISCC: $IsccExe" -ForegroundColor Gray
Write-Host "           Compiling:  $($IssFile.FullName)" -ForegroundColor Gray
$global:LASTEXITCODE = 0
& $IsccExe $IssFile.FullName
if ($LASTEXITCODE -ne 0) {
    throw "Inno Setup compilation failed with exit code $LASTEXITCODE."
}

Write-Host ""
Write-Host "[DONE] AnyFile Desk build and Windows installer completed successfully!" -ForegroundColor Green
