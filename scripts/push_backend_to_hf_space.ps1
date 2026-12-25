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

# Make sure the Space README declares Docker + port 7860 (UTF-8 without BOM so emojis stay valid)
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$readme = Join-Path $work "README.md"
if (-not (Test-Path $readme)) {
    $leafEmoji = [char]::ConvertFromUtf32(0x1F96C)
    $defaultReadme = "---`ntitle: Sabzi Wala API`nemoji: $leafEmoji`ncolorFrom: green`ncolorTo: green`nsdk: docker`napp_port: 7860`npinned: false`n---`n"
    [System.IO.File]::WriteAllText($readme, $defaultReadme, $utf8NoBom)
} else {
    $existingReadme = [System.IO.File]::ReadAllText($readme, $utf8NoBom)
    if ($existingReadme -notmatch "(?m)^app_port\s*:") {
        $updatedReadme = $existingReadme -replace "(?s)^---\r?\n(.*?)\r?\n---", "---`n`$1`napp_port: 7860`n---"
        [System.IO.File]::WriteAllText($readme, $updatedReadme, $utf8NoBom)
    }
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
