<#
.SYNOPSIS
    Windows PowerShell task runner mirroring the Makefile targets.
.EXAMPLE
    .\scripts\tasks.ps1 lint
    .\scripts\tasks.ps1 test
    .\scripts\tasks.ps1 inject -Scenario s01
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("test", "lint", "up-core", "down-core", "inject", "revert", "record", "eval-replay", "ui", "demo")]
    [string]$Task,

    [string]$Scenario = "s01"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

Push-Location $RepoRoot
try {
    switch ($Task) {
        "test" {
            & $Python -m pytest -q
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "lint" {
            & $Python -m ruff check .
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "up-core" {
            & $Python scripts\init_config_repo.py
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            docker compose -f docker-compose.core.yml up -d --build
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "down-core" {
            docker compose -f docker-compose.core.yml down
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "inject" {
            & $Python -m fault_injection.injector inject $Scenario
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "revert" {
            & $Python -m fault_injection.injector revert $Scenario
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "record" {
            & $Python -m scripts.record_replay --scenario $Scenario
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "eval-replay" {
            & $Python -m evals.run_eval --systems rule_based --split dev --runs 1
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        "ui" {
            Write-Host "TODO(Phase 6): launch Streamlit UI"
        }
        "demo" {
            Write-Host "TODO(Phase 6): launch replay-mode demo"
        }
    }
}
finally {
    Pop-Location
}
