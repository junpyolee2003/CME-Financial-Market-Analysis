$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$projectRoot = $PSScriptRoot
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$terminalRoot = Join-Path $projectRoot "terminal"

if (-not (Test-Path -LiteralPath $venvPython)) {
    $pythonCommand = Get-Command py -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        & py -3 -m venv (Join-Path $projectRoot ".venv")
    } else {
        & python -m venv (Join-Path $projectRoot ".venv")
    }
}

& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -r (Join-Path $projectRoot "requirements-dashboard.txt") -r (Join-Path $projectRoot "requirements-api.txt")

Push-Location $terminalRoot
try {
    & npm ci
} finally {
    Pop-Location
}

@("data\runtime\terminal", "data\runtime\provider", "data\cache\terminal") | ForEach-Object {
    New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot $_) | Out-Null
}

Write-Host "설치 완료"
Write-Host "다음 단계: Copy-Item .env.example .env"
Write-Host "실행: powershell -ExecutionPolicy Bypass -File .\run_dashboard.ps1"
