$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$snapshotPath = Join-Path $projectRoot "analysis\snapshots\2026_macro_clock_2026-09-23.csv"

& (Join-Path $PSScriptRoot "verify_regime_baseline.ps1")

$rows = @(Import-Csv -LiteralPath $snapshotPath)

if ($rows.Count -ne 9) {
    throw "Expected 9 clock rows, found $($rows.Count)."
}

$labels = @{
    "G+_I+" = "Reflation"
    "G+_I-" = "Goldilocks_Disinflation"
    "G-_I+" = "Stagflation_Pressure"
    "G-_I-" = "Disinflationary_Slowdown"
}

$expectedInputs = @{
    "2026-01-30" = @(0.124610, -0.304034)
    "2026-02-27" = @(0.389579, -0.334122)
    "2026-03-31" = @(0.426917, -0.043636)
    "2026-04-30" = @(0.057690, 0.507358)
    "2026-05-29" = @(-0.054973, 0.968944)
    "2026-06-30" = @(0.135902, 1.200216)
    "2026-07-31" = @(0.090193, 0.200030)
    "2026-08-31" = @(0.127018, -0.211675)
    "2026-09-23" = @(0.287921, -0.463535)
}

$nearBoundaryCount = 0
foreach ($row in $rows) {
    $growth = [double]::Parse($row.Growth_Momentum, [Globalization.CultureInfo]::InvariantCulture)
    $inflation = [double]::Parse($row.Inflation_Momentum, [Globalization.CultureInfo]::InvariantCulture)
    $growthSign = if ($growth -ge 0) { "+" } else { "-" }
    $inflationSign = if ($inflation -ge 0) { "+" } else { "-" }
    $quadrant = "G${growthSign}_I${inflationSign}"
    $distance = [Math]::Min([Math]::Abs($growth), [Math]::Abs($inflation))
    $nearBoundary = $distance -le 0.10

    $expected = $expectedInputs[$row.date]
    if ($null -eq $expected) {
        throw "$($row.date): date is not present in the frozen notebook snapshot."
    }
    if ([Math]::Abs($growth - $expected[0]) -gt 0.0000005 -or
        [Math]::Abs($inflation - $expected[1]) -gt 0.0000005) {
        throw "$($row.date): momentum inputs differ from the frozen notebook output."
    }

    if ($row.Clock_Quadrant -ne $quadrant) {
        throw "$($row.date): expected quadrant $quadrant, found $($row.Clock_Quadrant)."
    }
    if ($row.Macro_Clock -ne $labels[$quadrant]) {
        throw "$($row.date): clock label does not match $quadrant."
    }
    if ([Math]::Abs(([double]$row.Clock_Boundary_Distance) - $distance) -gt 0.0000005) {
        throw "$($row.date): boundary distance mismatch."
    }
    if ([bool]::Parse($row.Clock_Near_Boundary) -ne $nearBoundary) {
        throw "$($row.date): near-boundary flag mismatch."
    }
    if ($nearBoundary) {
        $nearBoundaryCount += 1
    }
}

$latest = $rows[-1]
if ($latest.date -ne "2026-09-23") {
    throw "Unexpected latest clock date: $($latest.date)."
}
if ($latest.Macro_Clock -ne "Goldilocks_Disinflation") {
    throw "Unexpected latest macro clock: $($latest.Macro_Clock)."
}
if ($latest.Data_Status -ne "Partial_Month_Snapshot") {
    throw "Latest row must remain a partial-month snapshot."
}
if ($nearBoundaryCount -ne 4) {
    throw "Expected 4 near-boundary months, found $nearBoundaryCount."
}

Write-Host "PASS  9 monthly rows"
Write-Host "PASS  frozen notebook momentum inputs"
Write-Host "PASS  all quadrant labels"
Write-Host "PASS  all boundary distances"
Write-Host "PASS  4 near-boundary months"
Write-Host "PASS  2026-09-23 partial-month snapshot"
Write-Host ""
Write-Host "Macro clock growth_inflation_clock_v1 verified."
