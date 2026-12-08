#!/usr/bin/env pwsh
# Creates the contract comparison and finance prompt agents after azd deploy.
# Runs only when CREATE_PROMPT_AGENTS is "true".
$ErrorActionPreference = 'Stop'

if ($env:CREATE_PROMPT_AGENTS -ne 'true') {
    Write-Host 'Skipping prompt agents. Run: azd env set CREATE_PROMPT_AGENTS true'
    exit 0
}

$python = if (Test-Path '.venv/Scripts/python.exe') { '.venv/Scripts/python.exe' }
    elseif (Test-Path '.venv/bin/python') { '.venv/bin/python' }
    else { 'python' }
$env:PYTHONPATH = 'src'

if ($env:DEPLOY_CONTRACTS -ne 'false') {
    & $python -m workshop_lab contracts agent-create
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
if ($env:DEPLOY_FINANCE -ne 'false') {
    & $python -m workshop_lab finance agent-create
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
