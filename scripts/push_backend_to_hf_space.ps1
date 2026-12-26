<#
Uploads ONLY the backend runtime files to your Hugging Face Space (Gradio + ZeroGPU free tier).
Never uploads .env, tests, or secrets.

Usage (PowerShell, from the repo root):
  .\scripts\push_backend_to_hf_space.ps1 -HfUsername aounraza379 [-SpaceName sabzi-wala-api]

Prerequisite:
  Log in once with: .\.venv\Scripts\hf.exe auth login
#>
param(
    [Parameter(Mandatory = $true)][string]$HfUsername,
    [string]$SpaceName = "sabzi-wala-api"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $repoRoot "backend"
$stage = Join-Path $env:TEMP "hf_space_stage_$SpaceName"
$hfCli = Join-Path $repoRoot ".venv\Scripts\hf.exe"
if (-not (Test-Path $hfCli)) { $hfCli = "hf" }
$repoId = "$HfUsername/$SpaceName"
$spaceUrl = "https://huggingface.co/spaces/$repoId"

foreach ($f in @("space_app.py", "app")) {
    if (-not (Test-Path (Join-Path $backend $f))) {
        throw "Missing backend\$f - run this from the sabzi-wala-app repo."
    }
}

if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Path $stage | Out-Null

Copy-Item (Join-Path $backend "space_app.py") (Join-Path $stage "space_app.py")
Copy-Item (Join-Path $backend "app") (Join-Path $stage "app") -Recurse
Get-ChildItem (Join-Path $stage "app") -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$leafEmoji = [char]::ConvertFromUtf32(0x1F96C)
$spaceReadme = @"
---
title: Sabzi Wala API
emoji: $leafEmoji
colorFrom: green
colorTo: green
sdk: gradio
sdk_version: 6.34.0
python_version: '3.12'
app_file: space_app.py
pinned: false
---

# Sabzi Wala Backend API + Background Worker

Production FastAPI backend and single background worker for Sabzi Wala.
"@
[System.IO.File]::WriteAllText((Join-Path $stage "README.md"), ($spaceReadme -replace "`r`n", "`n"), $utf8NoBom)

$spaceReqs = @"
sqlalchemy[asyncio]>=2.0.30
psycopg[binary]>=3.2.0
PyJWT[crypto]>=2.8.0
slowapi>=0.1.9
pydantic-settings>=2.2.0
"@
[System.IO.File]::WriteAllText((Join-Path $stage "requirements.txt"), ($spaceReqs -replace "`r`n", "`n"), $utf8NoBom)

Write-Host "Uploading backend runtime files to Hugging Face Space $repoId..."
& $hfCli upload $repoId $stage . --repo-type space --exclude "**/__pycache__/**" --commit-message "Deploy Sabzi Wala backend + worker"
if ($LASTEXITCODE -ne 0) { throw "hf upload failed. Run '.\.venv\Scripts\hf.exe auth login' first." }

Write-Host ""
Write-Host "Done. Watch the build at: $spaceUrl"
Write-Host "Health check: https://$($HfUsername.ToLower())-$($SpaceName.ToLower()).hf.space/health/db"
