# uecheck bootstrap installer - fetches the tool through jsDelivr (works where github.com is blocked)
# usage:  powershell -ExecutionPolicy Bypass -File install.ps1 [-Dir uecheck] [-Version v1.0.1] [-WithSkill]
param(
    [string]$Dir = "uecheck",
    [string]$Version = "v1.0.1",
    [switch]$WithSkill
)

$ErrorActionPreference = "Stop"
$base = "https://cdn.jsdelivr.net/gh/EricDasha/uecheck@$Version"

$files = @(
    "LICENSE",
    "README.md",
    "README.zh-CN.md",
    "pyproject.toml",
    "uecheck.example.json",
    "uecheck/__init__.py",
    "uecheck/__main__.py",
    "uecheck/cli.py",
    "uecheck/config.py",
    "uecheck/inventory.py",
    "uecheck/engine.py",
    "uecheck/campaign.py",
    "uecheck/report.py",
    "uecheck/runner.ps1"
)
if ($WithSkill) {
    $files += "skill/SKILL.md"
    $files += "skill/references/pitfalls.md"
    $files += "skill/references/game-setup.md"
}

Write-Host "fetching uecheck $Version from jsDelivr into .\$Dir"
foreach ($f in $files) {
    $dest = Join-Path $Dir $f
    $parent = Split-Path $dest -Parent
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    Invoke-WebRequest -Uri "$base/$f" -OutFile $dest -UseBasicParsing
    Write-Host "  ok  $f"
}

if ($WithSkill) {
    $skillDir = Join-Path $env:USERPROFILE ".claude\skills\testing-ue-mods"
    Write-Host "installing skill into $skillDir"
    New-Item -ItemType Directory -Path (Join-Path $skillDir "references") -Force | Out-Null
    Copy-Item (Join-Path $Dir "skill\*") $skillDir -Recurse -Force
}

Write-Host ""
Write-Host "done. next:"
Write-Host "  cd $Dir"
Write-Host "  python -m uecheck init"
