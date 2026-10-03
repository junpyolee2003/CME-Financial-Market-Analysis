$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$taskRoot = $PSScriptRoot
$taskPython = Join-Path $taskRoot '.venv\Scripts\python.exe'
function Check-Exit { if ($LASTEXITCODE -ne 0) { throw '설치 명령이 실패했습니다. 위 오류를 확인하세요.' } }
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw 'Node.js 22.12 이상을 설치하세요.' }
& node -e "const [a,b]=process.versions.node.split('.').map(Number);process.exit(a>22 || a===22 && b>=12 ? 0 : 1)"
Check-Exit
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'npm을 찾을 수 없습니다.' }
# Never use the launcher's default Python: 3.13/3.14 are unsupported.
function Test-Python312([string]$Executable, [string[]]$PrefixArgs = @()) {
    try {
        & $Executable @PrefixArgs -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}
$taskPython312 = $null
$taskPythonArgs = @()
if ((Get-Command py -ErrorAction SilentlyContinue) -and (Test-Python312 'py' @('-3.12'))) {
    $taskPython312 = 'py'; $taskPythonArgs = @('-3.12')
} elseif ((Get-Command python3.12 -ErrorAction SilentlyContinue) -and (Test-Python312 'python3.12')) {
    $taskPython312 = 'python3.12'
} elseif ($env:LOCALAPPDATA) {
    $taskCandidate = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    if ((Test-Path -LiteralPath $taskCandidate) -and (Test-Python312 $taskCandidate)) { $taskPython312 = $taskCandidate }
}
$taskVenvValid = (Test-Path -LiteralPath $taskPython) -and (Test-Python312 $taskPython)
if (-not $taskVenvValid) {
    if (-not $taskPython312) {
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Write-Host 'Python 3.12 설치 후 setup.ps1을 다시 실행하세요:'
            Write-Host 'winget install --exact --id Python.Python.3.12 --source winget'
        } else {
            Write-Host 'https://www.python.org/downloads/windows/ 에서 Python 3.12.x Windows installer (64-bit)를 설치하세요.'
            Write-Host 'Python Launcher 옵션을 포함하고 설치 후 새 PowerShell에서 py -3.12 --version을 확인하세요.'
        }
        throw '지원되는 Python 3.12가 없습니다. 기존 .venv와 .env 및 데이터는 그대로 보존합니다.'
    }
    $taskVenv = Join-Path $taskRoot '.venv'
    if (Test-Path -LiteralPath $taskVenv) {
        $taskVenvItem = Get-Item -LiteralPath $taskVenv -Force
        if (($taskVenvItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -or -not (Test-Path -LiteralPath (Join-Path $taskVenv 'pyvenv.cfg'))) {
            throw '.venv가 일반 가상환경 폴더가 아닙니다. 안전한 자동 교체를 중단합니다.'
        }
        # Stop the dashboard with stop_dashboard.bat first. A locked folder fails safely.
        $taskBackup = Join-Path $taskRoot ('data\runtime\venv_backups\python-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Force -Path (Split-Path $taskBackup) | Out-Null
        Move-Item -LiteralPath $taskVenv -Destination $taskBackup
        Write-Host '지원되지 않는 가상환경은 data/runtime/venv_backups에 보존했습니다.'
    }
    & $taskPython312 @taskPythonArgs -m venv $taskVenv
    Check-Exit
}
if (-not (Test-Python312 $taskPython)) { throw '가상환경 Python 3.12 검증 실패' }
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
@('data\runtime\terminal','data\runtime\providers','data\runtime\user-data','data\cache\terminal') | ForEach-Object { New-Item -ItemType Directory -Force -Path (Join-Path $taskRoot $_) | Out-Null }
Write-Host 'CME 모의투자 대회용 대시보드 설치 완료. 기존 .env는 보존되었습니다.'
Write-Host '바로가기 설치: powershell -ExecutionPolicy Bypass -File .\scripts\install_dashboard_shortcut.ps1'
Write-Host '실행: .\run_dashboard.bat / 종료: .\stop_dashboard.bat'
