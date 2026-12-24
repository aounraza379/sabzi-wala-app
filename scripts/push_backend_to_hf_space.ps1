<#
Pushes ONLY the backend runtime files to your Hugging Face Space (no .env, no tests, no secrets).

Usage (PowerShell, from the repo root):
  .\scripts\push_backend_to_hf_space.ps1 -HfUsername YOUR_HF_USERNAME [-SpaceName sabzi-wala-api]

When git asks for credentials:
  Username = your Hugging Face username
  Password = a Hugging Face ACCESS TOKEN with "Write" permission (NOT your account password)
  Create one at https://huggingface.co/settings/tokens
#>
param(
    [Parameter(Mandatory = $true)][string]$HfUsername,
    [string]$SpaceName = "sabzi-wala-api"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $repoRoot "backend"
$work = Join-Path $env:TEMP "hf_space_$SpaceName"
$spaceUrl = "https://huggingface.co/spaces/$HfUsername/$SpaceName"

foreach ($f in @("Dockerfile", "start.sh", "requirements.txt", "app")) {
    if (-not (Test-Path (Join-Path $backend $f))) { throw "Missing backend\$f - run this from the sabzi-wala-app repo." }
}

if (Test-Path $work) { Remove-Item -Recurse -Force $work }
Write-Host "Cloning your empty Space (login prompt may appear)..."
git clone $spaceUrl $work
if ($LASTEXITCODE -ne 0) { throw "git clone failed. Check the username/Space name and use a Write access token as the password." }

# Keep the Space's own README.md (it holds the 'sdk: docker' settings). Remove everything else.
Get-ChildItem $work -Force | Where-Object { $_.Name -notin @(".git", "README.md", ".gitattributes") } | Remove-Item -Recurse -Force

Copy-Item (Join-Path $backend "Dockerfile") $work
Copy-Item (Join-Path $backend "start.sh") $work
Copy-Item (Join-Path $backend "requirements.txt") $work
Copy-Item (Join-Path $backend "app") (Join-Path $work "app") -Recurse
Get-ChildItem (Join-Path $work "app") -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# Make sure the Space README declares Docker + port 7860
$readme = Join-Path $work "README.md"
if (-not (Test-Path $readme)) {
    @"
---
title: Sabzi Wala API
emoji: 🥬
colorFrom: green
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---
"@ | Set-Content -Encoding UTF8 $readme
} elseif (-not (Select-String -Path $readme -Pattern "app_port" -Quiet)) {
    (Get-Content $readme -Raw) -replace "(?s)^---\r?\n(.*?)\r?\n---", "---`n`$1`napp_port: 7860`n---" | Set-Content -Encoding UTF8 $readme
}

Push-Location $work
try {
    git config core.autocrlf false
    git add -A
    git commit -m "Deploy Sabzi Wala backend + worker"
    git push origin HEAD:main
    if ($LASTEXITCODE -ne 0) { throw "git push failed." }
} finally { Pop-Location }

Write-Host ""
Write-Host "Done. Watch the build at: $spaceUrl  (tab: App / Logs)"
Write-Host "Health check (after it says Running): https://$($HfUsername.ToLower())-$($SpaceName.ToLower()).hf.space/health/db"
