param(
  [string]$OutputRoot = ("data/runtime/competition2026/work2_" + (Get-Date -Format "yyyyMMdd_HHmmss")),
  [ValidateRange(1,100)][int]$NqPages = 20,
  [ValidateRange(1,2)][int]$MnqPages = 2,
  [string]$ExistingNqProbe = "",
  [switch]$Resume
)
$ErrorActionPreference = "Stop"
# Run from the existing authorized project. Keys stay in its existing .env.
# Only OAuth + read-only o3103 are reachable; never import a broker/account UI.
if (!(Test-Path "scripts/work2_capture_history.py")) { throw "Run from the updated CME project root." }
New-Item -ItemType Directory -Force -Path $OutputRoot | Out-Null
if ($ExistingNqProbe) {
  python scripts/work2_capture_history.py --symbol NQZ26 --out "$OutputRoot/nq" --probe-json $ExistingNqProbe
  if ($LASTEXITCODE -ne 0) { throw "Existing NQ projection rejected; no retry." }
}
$resumeArgs = @()
if ($Resume) { $resumeArgs += "--resume" }
python scripts/work2_capture_history.py --symbol NQZ26 --out "$OutputRoot/nq" --pages $NqPages @resumeArgs
if ($LASTEXITCODE -ne 0) { throw "NQ capture stopped; keep archive for review." }
# Only up to two recent MNQ pages for the overlap check, never the 54K archive.
python scripts/work2_capture_history.py --symbol MNQZ26 --out "$OutputRoot/mnq" --pages $MnqPages @resumeArgs
if ($LASTEXITCODE -ne 0) { throw "MNQ overlap capture stopped; no retry." }
$nq = Get-ChildItem "$OutputRoot/nq/sanitized_*.json" | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
$mnq = Get-ChildItem "$OutputRoot/mnq/sanitized_*.json" | Sort-Object LastWriteTimeUtc | Select-Object -Last 1
python scripts/work2_compare_history.py --nq $nq.FullName --mnq $mnq.FullName --out "$OutputRoot/alignment_$([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()).json"
if ($LASTEXITCODE -ne 0) { throw "Alignment rejected; do not certify clock or roll." }
Write-Output "Local historical capture finished. Review sanitized JSON only; never transfer .env, tokens or sessions."
