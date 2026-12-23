$ErrorActionPreference = "Stop"

function Invoke-Check {
    param([string]$Name, [scriptblock]$Command)
    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

Invoke-Check "Python compile" { python -m compileall -q . }
Invoke-Check "Regression tests" { python -m pytest -q }
Invoke-Check "Golden dataset and safety evaluation" { python -m evals.run_evaluation }
Invoke-Check "Frontend JavaScript syntax" { node --check static/app.js }
Invoke-Check "Git whitespace validation" { git diff --check }
Invoke-Check "Docker image build" { docker build --pull --tag multi-agent-travel:verify . }

if ($env:RUN_KEENABLE_LIVE_SMOKE -eq "1") {
    Invoke-Check "Live Keenable Search + Fetch smoke test" { python -m evals.live_provider_smoke }
}

Write-Host "`nAll requested local checks passed." -ForegroundColor Green
Write-Host "The GitHub Actions workflow separately runs the Docker health smoke test."
