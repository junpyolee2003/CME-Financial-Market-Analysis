param([switch]$Viewer)
$ErrorActionPreference = 'Stop'
$taskProject = Split-Path -Parent $PSScriptRoot
$taskPython = Join-Path $taskProject '.venv\Scripts\pythonw.exe'
$taskLauncher = Join-Path $PSScriptRoot 'launch_dashboard.py'
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Project virtual environment is missing.' }
$taskDesktop = [Environment]::GetFolderPath('Desktop')
$taskShortcutName = if ($Viewer) { 'CME 팀원 대시보드.lnk' } else { 'CME 시장 대시보드.lnk' }
$taskShortcutPath = Join-Path $taskDesktop $taskShortcutName
$taskShell = New-Object -ComObject WScript.Shell
$taskShortcut = $taskShell.CreateShortcut($taskShortcutPath)
if ((Test-Path -LiteralPath $taskShortcutPath) -and $taskShortcut.TargetPath -ne $taskPython) {
    throw 'A different shortcut already uses this name; it was left unchanged.'
}
$taskShortcut.TargetPath = $taskPython
$taskShortcut.Arguments = '"' + $taskLauncher + '"' + $(if ($Viewer) { ' --viewer' } else { '' })
$taskShortcut.WorkingDirectory = $taskProject
$taskShortcut.Description = 'CME local market and macro regime dashboard'
$taskShortcut.WindowStyle = 7
$taskShortcut.IconLocation = (Join-Path $env:SystemRoot 'System32\shell32.dll') + ',17'
$taskShortcut.Save()
Write-Output $taskShortcutPath
