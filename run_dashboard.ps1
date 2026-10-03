$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$projectRoot = $PSScriptRoot
$terminalRoot = Join-Path $projectRoot "terminal"
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$envFile = Join-Path $projectRoot ".env"

if (-not (Test-Path -LiteralPath $venvPython)) {
    throw ".venv가 없습니다. 먼저 setup.ps1을 실행하세요."
}
if (-not (Test-Path -LiteralPath (Join-Path $terminalRoot "node_modules"))) {
    throw "terminal/node_modules가 없습니다. 먼저 setup.ps1을 실행하세요."
}

if (Test-Path -LiteralPath $envFile) {
    Get-Content -LiteralPath $envFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            if (-not [Environment]::GetEnvironmentVariable($parts[0], "Process")) {
                [Environment]::SetEnvironmentVariable($parts[0], $parts[1], "Process")
            }
        }
    }
}

$apiHost = if ($env:PYTHON_API_HOST) { $env:PYTHON_API_HOST } else { "127.0.0.1" }
$apiPort = if ($env:PYTHON_API_PORT) { $env:PYTHON_API_PORT } else { "8000" }
$optionalProviders = @(
    @{ Label = "FRED"; Ready = [bool]$env:FRED_API_KEY },
    @{ Label = "EIA"; Ready = [bool]$env:EIA_API_KEY },
    @{ Label = "Finnhub"; Ready = [bool]$env:FINNHUB_API_KEY },
    @{ Label = "Telegram 뉴스"; Ready = ([bool]$env:TELEGRAM_API_ID -and [bool]$env:TELEGRAM_API_HASH) }
)

Write-Host "Python API: http://${apiHost}:${apiPort}/api/v1/health"
Write-Host "Next.js terminal: http://127.0.0.1:3000"
$missingLabels = $optionalProviders | Where-Object { -not $_.Ready } | ForEach-Object { $_.Label }
if ($missingLabels) { Write-Host ("선택 공급자 미설정: " + ($missingLabels -join ", ")) }

$apiArgs = @("-m", "uvicorn", "services.api.app:app", "--host", $apiHost, "--port", $apiPort)
$schedulerArgs = @("-m", "services.runtime.scheduler")
$apiProcess = Start-Process -FilePath $venvPython -ArgumentList $apiArgs -WorkingDirectory $projectRoot -PassThru -NoNewWindow
$schedulerProcess = Start-Process -FilePath $venvPython -ArgumentList $schedulerArgs -WorkingDirectory $projectRoot -PassThru -NoNewWindow
$webProcess = Start-Process -FilePath "npm.cmd" -ArgumentList @("run", "dev") -WorkingDirectory $terminalRoot -PassThru -NoNewWindow

try {
    Write-Host "API PID: $($apiProcess.Id) · Scheduler PID: $($schedulerProcess.Id) · Terminal PID: $($webProcess.Id)"
    Write-Host "종료하려면 Ctrl+C를 누르세요."
    while (-not $apiProcess.HasExited -and -not $webProcess.HasExited) {
        Start-Sleep -Seconds 1
        $apiProcess.Refresh()
        $webProcess.Refresh()
    }
    if ($apiProcess.HasExited) { Write-Warning "Python API가 종료되었습니다. exit=$($apiProcess.ExitCode)" }
    if ($webProcess.HasExited) { Write-Warning "Next.js terminal이 종료되었습니다. exit=$($webProcess.ExitCode)" }
} finally {
    foreach ($process in @($apiProcess, $schedulerProcess, $webProcess)) {
        if ($process -and -not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
    }
    Write-Host "로컬 터미널 프로세스를 종료했습니다."
}
