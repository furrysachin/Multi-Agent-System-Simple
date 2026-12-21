param(
    [string]$DataDir = ""
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($DataDir)) {
    if (Test-Path "D:\") {
        $DataDir = "D:\TravelData"
    } else {
        $DataDir = Join-Path $RepoRoot "data"
        Write-Warning "No D: drive found. Using repository data folder. Pass -DataDir to choose another drive."
    }
}

New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$env:TRAVEL_DATA_DIR = (Resolve-Path $DataDir).Path

Write-Host "Dataset storage: $env:TRAVEL_DATA_DIR" -ForegroundColor Cyan
Write-Host "Installing offline ML and dataset download dependencies..." -ForegroundColor Cyan
python -m pip install -r (Join-Path $RepoRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Base dependency installation failed." }
python -m pip install -r (Join-Path $RepoRoot "requirements-dataset.txt")
if ($LASTEXITCODE -ne 0) { throw "Dataset dependency installation failed." }

Write-Host "Downloading public Indian travel datasets..." -ForegroundColor Cyan
python (Join-Path $RepoRoot "scripts/download_datasets.py")
if ($LASTEXITCODE -ne 0) { throw "Dataset download failed. Review messages above before training." }

Write-Host "Cleaning data and training all category models..." -ForegroundColor Cyan
python (Join-Path $RepoRoot "scripts/train_datasets.py")
if ($LASTEXITCODE -ne 0) { throw "Dataset model training failed." }

Write-Host "Completed. Keep this PowerShell window open so TRAVEL_DATA_DIR remains set." -ForegroundColor Green
Write-Host "Start the app with: python -m uvicorn app:app --reload" -ForegroundColor Green
