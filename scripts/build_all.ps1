$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Refresh-Path {
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User")
}

function Find-Python {
    foreach ($cmd in @("py", "python", "python3")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found) {
            try {
                if ($cmd -eq "py") {
                    $ver = & py -3 --version 2>&1
                    if ($LASTEXITCODE -eq 0 -and $ver -match "Python 3\.(1[1-4])") { return @("py", "-3") }
                } else {
                    $ver = & $cmd --version 2>&1
                    if ($LASTEXITCODE -eq 0 -and $ver -match "Python 3\.(1[1-4])") { return @($cmd) }
                }
            } catch {}
        }
    }
    return $null
}

function Find-ISCC {
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $roots = @(
        ${env:ProgramFiles(x86)},
        $env:ProgramFiles,
        (Join-Path $env:LOCALAPPDATA "Programs")
    )
    foreach ($r in $roots) {
        if (-not $r) { continue }
        foreach ($ver in @("Inno Setup 7", "Inno Setup 6", "Inno Setup 5")) {
            $cand = Join-Path $r "$ver\ISCC.exe"
            if (Test-Path $cand) { return $cand }
        }
    }
    return $null
}

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "   AnyFile Desk - Automated Build Pipeline   " -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan
Write-Host ""

# Step 1: Ensure Python 3.11-3.14
$pyCmd = Find-Python
if (-not $pyCmd) {
    Write-Host "[Step 1/5] Python not found. Installing Python 3.12 via winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $pyCmd = Find-Python
    if (-not $pyCmd) {
        throw "Python 3.12 installed! Please close this window and double-click BUILD_INSTALLER.bat once more."
    }
}
Write-Host "[Step 1/5] Python detected." -ForegroundColor Green

# Step 2: Create .venv & install requirements
$venvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "[Step 2/5] Creating virtual environment (.venv)..." -ForegroundColor Cyan
    if ($pyCmd.Count -eq 2) { & $pyCmd[0] $pyCmd[1] -m venv .venv } else { & $pyCmd[0] -m venv .venv }
}
Write-Host "[Step 2/5] Installing Python dependencies..." -ForegroundColor Cyan
& $venvPy -m pip install --upgrade pip --quiet
& $venvPy -m pip install -r requirements.txt

# Step 3: Fetch FFmpeg & qpdf
Write-Host "[Step 3/5] Checking external open-source engines (FFmpeg & qpdf)..." -ForegroundColor Cyan
& (Join-Path $PSScriptRoot "fetch_engines.ps1")

# Run quick self-tests before compiling
Write-Host "           Running engine self-tests..." -ForegroundColor Cyan
& $venvPy -m unittest discover -s tests -v

# Step 4: Compile AnyFileDesk.exe via PyInstaller
Write-Host "[Step 4/5] Compiling AnyFileDesk.exe with PyInstaller..." -ForegroundColor Cyan
& $venvPy -m PyInstaller --clean --noconfirm AnyFileDesk.spec

$builtExe = Join-Path $ProjectRoot "dist\AnyFileDesk\AnyFileDesk.exe"
if (-not (Test-Path $builtExe)) {
    throw "PyInstaller did not produce dist\AnyFileDesk\AnyFileDesk.exe."
}
Write-Host "[OK] Standalone app built at dist\AnyFileDesk\AnyFileDesk.exe" -ForegroundColor Green

# Step 5: Build Windows Setup Installer via Inno Setup
$iscc = Find-ISCC
if (-not $iscc) {
    Write-Host "[Step 5/5] Inno Setup not found. Installing Inno Setup via winget..." -ForegroundColor Yellow
    winget install -e --id JRSoftware.InnoSetup --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $iscc = Find-ISCC
}

if ($iscc) {
    Write-Host "[Step 5/5] Compiling AnyFileDesk_Setup.exe with Inno Setup..." -ForegroundColor Cyan
    & $iscc (Join-Path $ProjectRoot "installer\AnyFileDesk.iss")
    $setupExe = Join-Path $ProjectRoot "Output\AnyFileDesk_Setup.exe"
    if (Test-Path $setupExe) {
        $mb = [math]::Round((Get-Item $setupExe).Length / 1MB, 1)
        Write-Host ""
        Write-Host "SUCCESS! Installer ready ($mb MB): $setupExe" -ForegroundColor Green
        Start-Process explorer.exe "/select,`"$setupExe`""
    }
} else {
    Write-Host "[WARN] Inno Setup could not be located automatically." -ForegroundColor Yellow
    Write-Host "       Install Inno Setup from https://jrsoftware.org/isdl.php and re-run BUILD_INSTALLER.bat." -ForegroundColor Yellow
    Write-Host "       Meanwhile, your standalone app is ready at: $builtExe" -ForegroundColor Green
}
