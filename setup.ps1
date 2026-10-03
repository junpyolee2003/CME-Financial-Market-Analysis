$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$taskRoot = $PSScriptRoot
$taskPython = Join-Path $taskRoot '.venv\Scripts\python.exe'
function Check-Exit { if ($LASTEXITCODE -ne 0) { throw '설치 명령이 실패했습니다. 위 오류를 확인하세요.' } }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js 22.12 이상을 설치하세요.' }
& node -e "const [a,b]=process.versions.node.split('.').map(Number);process.exit(a>22 || a===22 && b>=12 ? 0 : 1)"
Check-Exit
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'npm을 찾을 수 없습니다.' }
if (-not (Test-Path -LiteralPath $taskPython)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv (Join-Path $taskRoot '.venv') } else { & python -m venv (Join-Path $taskRoot '.venv') }
    Check-Exit
}
& $taskPython -m pip install --upgrade pip
Check-Exit
& $taskPython -m pip install -r (Join-Path $taskRoot 'requirements-dashboard.txt') -r (Join-Path $taskRoot 'requirements-api.txt')
Check-Exit
$taskEnv = Join-Path $taskRoot '.env'
if (-not (Test-Path -LiteralPath $taskEnv)) { Copy-Item -LiteralPath (Join-Path $taskRoot '.env.example') -Destination $taskEnv }
Push-Location (Join-Path $taskRoot 'terminal')
try {
    & npm.cmd ci
    Check-Exit
    & npm.cmd run build
    Check-Exit
} finally { Pop-Location }
@('data\runtime\terminal','data\runtime\providers','data\cache\terminal') | ForEach-Object { New-Item -ItemType Directory -Force -Path (Join-Path $taskRoot $_) | Out-Null }
Write-Host 'CME 모의투자 대회용 대시보드 설치 완료. 기존 .env는 보존되었습니다.'
Write-Host '바로가기 설치: powershell -ExecutionPolicy Bypass -File .\scripts\install_dashboard_shortcut.ps1'
Write-Host '실행: .\run_dashboard.bat / 종료: .\stop_dashboard.bat'
