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

$pyCmd = Find-Python
if (-not $pyCmd) {
    Write-Host "Python 3.12 not found. Installing Python 3.12 via winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $pyCmd = Find-Python
    if (-not $pyCmd) {
        throw "Python was installed, but please close and re-run scripts\run_dev.ps1 so Windows updates PATH."
    }
}

$venvPy = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    Write-Host "Creating virtual environment (.venv)..." -ForegroundColor Cyan
    if ($pyCmd.Count -eq 2) { & $pyCmd[0] $pyCmd[1] -m venv .venv } else { & $pyCmd[0] -m venv .venv }
    & $venvPy -m pip install --upgrade pip
    & $venvPy -m pip install -r requirements.txt
    & $venvPy -m pip install --no-deps "pdf2docx>=0.5.13"
}

# Ensure FFmpeg & qpdf are downloaded once
if (-not (Test-Path (Join-Path $ProjectRoot "vendor\bin\ffmpeg.exe"))) {
    & (Join-Path $PSScriptRoot "fetch_engines.ps1")
}

Write-Host "Launching AnyFile Desk..." -ForegroundColor Green
$venvPyw = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
if (Test-Path $venvPyw) {
    Start-Process -FilePath $venvPyw -ArgumentList "-m", "src.main" -WorkingDirectory $ProjectRoot
} else {
    & $venvPy -m src.main
}
