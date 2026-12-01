# agent four-repo family installer (route A "guided bundle").
# See installer/README.md (Chinese) for full context.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File install.ps1 -ReposRoot E:\projects\repos
#
# Steps: verify wheel hashes -> create clean venv (refuse overwrite, keep old
# env for rollback) -> offline install with hash-checking -> self-check
# (agent check must be green, else install failed).
#
# NOTE: kept ASCII-only on purpose. Windows PowerShell 5.1 misreads UTF-8
# scripts without BOM; do not add non-ASCII characters here.

param(
  [Parameter(Mandatory = $true)][string]$ReposRoot,
  [string]$VenvDir = "",
  [string]$Python = "python",
  [switch]$SetUserEnv,
  [switch]$Force
)
$ErrorActionPreference = "Stop"
$bundle = $PSScriptRoot

# 0. source anchors: the four repos must exist (the data face lives there,
#    never in wheels -- capabilities.yml / facts / trust / rules / docs).
$anchors = @("agent", "allin", "allin-governance", "govrule")
foreach ($r in $anchors) {
  $p = Join-Path $ReposRoot "$r\agent.contract.yml"
  if (-not (Test-Path $p)) { throw "source anchor missing: $p (clone the repos into -ReposRoot first)" }
}
Write-Host "[0/4] source anchors ok: $ReposRoot (agent/allin/allin-governance/govrule)"

# 0.5. interpreter guard: the closure is resolved for the BUILD interpreter
#      (platform/version tags in wheels\, e.g. cffi cp313). A different
#      interpreter would fail offline. Fail loud with a clear hint.
$manifestPython = ""
foreach ($line in Get-Content (Join-Path $bundle "installer-manifest.yml")) {
  if ($line -match '^python:\s*(.+)$') { $manifestPython = $Matches[1].Trim() }
}
$hostVer = (& $Python --version 2>&1).ToString() -replace '^Python\s+', ''
if ($manifestPython -and ($hostVer -ne $manifestPython)) {
  throw "interpreter mismatch: bundle closed under Python $manifestPython, got $hostVer. Pass matching -Python <path> or rebuild the bundle."
}
Write-Host "[0.5/4] interpreter ok: $hostVer (bundle built under $manifestPython)"

# 1. verify wheel hashes against SHA256SUMS
$sumsFile = Join-Path $bundle "SHA256SUMS"
foreach ($line in Get-Content $sumsFile) {
  if ([string]::IsNullOrWhiteSpace($line)) { continue }
  $parts = $line.Trim() -split "\s+", 2
  $expected = $parts[0].ToLower()
  $rel = $parts[1].Trim()
  $f = Join-Path $bundle ($rel -replace "/", "\")
  $actual = (Get-FileHash -Algorithm SHA256 $f).Hash.ToLower()
  if ($actual -ne $expected) { throw "hash mismatch: $f" }
}
Write-Host "[1/4] wheel hashes verified (SHA256SUMS)"

# 2. clean venv: refuse to overwrite without -Force (rollback pattern)
if (-not $VenvDir) { $VenvDir = Join-Path $ReposRoot ".agent-netroom" }
if (Test-Path $VenvDir) {
  if (-not $Force) { throw "venv already exists: $VenvDir (use -Force to rebuild, or pick another -VenvDir)" }
  Remove-Item -Recurse -Force $VenvDir
}
& $Python -m venv $VenvDir
if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }
$vp = Join-Path $VenvDir "Scripts\python.exe"
Write-Host "[2/4] clean venv ready: $VenvDir"

# 3. offline install, every wheel hash-checked
$req = Join-Path $bundle "requirements-lock.txt"
$wheels = Join-Path $bundle "wheels"
& $vp -m pip install --no-index --find-links $wheels --require-hashes -r $req --quiet
if ($LASTEXITCODE -ne 0) { throw "offline install failed" }
& $vp -m pip check
if ($LASTEXITCODE -ne 0) { throw "pip check failed" }
Write-Host "[3/4] packages installed (offline, hash-checked) + pip check ok"

# 4. self-check: agent check must be green, else install failed (fail-loud)
$env:AGENT_REPOS_ROOT = $ReposRoot
$agent = Join-Path $VenvDir "Scripts\agent.exe"
& $agent check
if ($LASTEXITCODE -ne 0) { throw "self-check failed: agent check not green" }
Write-Host "[4/4] self-check passed: check all green"

if ($SetUserEnv) {
  setx AGENT_REPOS_ROOT $ReposRoot | Out-Null
  Write-Host "AGENT_REPOS_ROOT persisted (user scope; new shells only)"
}

Write-Host ""
Write-Host "done. usage:"
Write-Host "  `$env:AGENT_REPOS_ROOT = '$ReposRoot'   # or rerun with -SetUserEnv to persist"
Write-Host "  & '$agent' check | entry --list | wiring | capabilities --check"
