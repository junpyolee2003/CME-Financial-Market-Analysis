param([switch]$Stop)
$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) { throw '먼저 setup.ps1을 실행하세요.' }
$taskLauncher = Join-Path $PSScriptRoot 'scripts\launch_competition_dashboard.py'
if ($Stop) { & $taskPython $taskLauncher --stop } else { & $taskPython $taskLauncher }
exit $LASTEXITCODE
