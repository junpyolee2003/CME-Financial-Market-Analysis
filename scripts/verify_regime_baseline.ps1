$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$notebookPath = Join-Path $projectRoot "analysis\snapshots\CME_Market_Analysis_macro_regime_v2_2026-09-23.ipynb"
$inventoryPath = Join-Path $projectRoot "analysis\snapshots\inventory_macro_regime_v2_2026-09-23.csv"

$expectedNotebookHash = "36E570CD2463FD4CEFDE86ABAFFB3782A305554D3F0E01C81F18F075C102ABC8"
$expectedInventoryHash = "DDB9C0C2CD379AE371C728CFC022E30D9EED600F992C37DCDF1CF8FFE3A6F56F"
function Get-CanonicalCrlfSha256 {
    param(
        [string]$Path
    )

    $bytes = [System.IO.File]::ReadAllBytes($Path)
    $text = [System.Text.Encoding]::UTF8.GetString($bytes)

    # Normalize all line endings to CRLF.
    $text = $text -replace "`r`n", "`n"
    $text = $text -replace "`r", "`n"
    $text = $text -replace "`n", "`r`n"

    $canonicalBytes = [System.Text.Encoding]::UTF8.GetBytes($text)

    $sha256 = [System.Security.Cryptography.SHA256]::Create()

    try {
        $hashBytes = $sha256.ComputeHash($canonicalBytes)

        return (
            [System.BitConverter]::ToString($hashBytes)
        ).Replace("-", "")
    }
    finally {
        $sha256.Dispose()
    }
}


function Assert-Equal {
    param(
        [string]$Name,
        [string]$Actual,
        [string]$Expected
    )

    if ($Actual -ne $Expected) {
        throw "$Name mismatch. Expected '$Expected', got '$Actual'."
    }

    Write-Host "PASS  $Name"
}

function Assert-Match {
    param(
        [string]$Name,
        [string]$Text,
        [string]$Pattern
    )

    if ($Text -notmatch $Pattern) {
        throw "$Name not found in the frozen notebook."
    }

    Write-Host "PASS  $Name"
}

$notebookHash = Get-CanonicalCrlfSha256 `
    -Path $notebookPath

$inventoryHash = Get-CanonicalCrlfSha256 `
    -Path $inventoryPath

Assert-Equal "notebook SHA-256" $notebookHash $expectedNotebookHash
Assert-Equal "inventory SHA-256" $inventoryHash $expectedInventoryHash

$notebook = Get-Content -LiteralPath $notebookPath -Raw -Encoding UTF8 | ConvertFrom-Json
$code = [string]::Join(
    "`n",
    @(
        $notebook.cells |
            Where-Object { $_.cell_type -eq "code" } |
            ForEach-Object { [string]::Join("", $_.source) }
    )
)
$outputs = [string]::Join(
    "`n",
    @(
        $notebook.cells |
            Where-Object { $_.cell_type -eq "code" } |
            ForEach-Object { $_.outputs | ConvertTo-Json -Depth 20 }
    )
)

Assert-Match "target year 2026" $code '(?m)^TARGET_YEAR\s*=\s*2026\s*$'
Assert-Match "training cutoff policy" $code 'year=TARGET_YEAR\s*-\s*1,\s*\r?\n\s*month=12,\s*\r?\n\s*day=31'
Assert-Match "selected k=4" $code '(?m)^FINAL_K\s*=\s*4\s*$'
Assert-Match "K-means random_state=42" $code 'random_state=42,\s*\r?\n\s*n_init=50'
Assert-Match "Reflation label" $code '0:\s*"Reflation_Recovery"'
Assert-Match "High-inflation slowdown label" $code '1:\s*"High_Inflation_Slowdown"'
Assert-Match "Disinflationary slowdown label" $code '2:\s*"Disinflationary_Slowdown"'
Assert-Match "Overheating label" $code '3:\s*"Overheating_Late_Expansion"'
Assert-Match "50:50 confidence combination" $code '0\.5\s*\r?\n\s*\* regime_2026\[\s*\r?\n\s*"KMeans_Confidence"[\s\S]*?0\.5\s*\r?\n\s*\* regime_2026\[\s*\r?\n\s*"Economic_Confidence"'
Assert-Match "disagreement multiplier 0.70" $code '"Final_Confidence"\s*\r?\n\s*\]\s*\*=\s*0\.70'
Assert-Match "latest snapshot date" $outputs 'Latest Date: 2026-09-23 00:00:00'
Assert-Match "latest final regime" $outputs 'Final Macro Regime: High_Inflation_Slowdown'
Assert-Match "latest confidence" $outputs 'Confidence: 0\.166'
Assert-Match "partial-month status" $outputs 'Status: Partial_Month_Snapshot'

Write-Host ""
Write-Host "Regime baseline macro_regime_v2_2026-09-23 verified."
