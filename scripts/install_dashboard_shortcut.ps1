
$ErrorActionPreference = 'Stop'
$taskProject = Split-Path -Parent $PSScriptRoot
$taskPython = Join-Path $taskProject '.venv\Scripts\pythonw.exe'
$taskLauncher = Join-Path $PSScriptRoot 'launch_competition_dashboard.py'
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Project virtual environment is missing.' }
$taskDesktop = [Environment]::GetFolderPath('Desktop')
$taskShortcutName = 'CME 모의투자 대회용 대시보드.lnk'
$taskShortcutPath = Join-Path $taskDesktop $taskShortcutName
$taskShell = New-Object -ComObject WScript.Shell
$taskShortcut = $taskShell.CreateShortcut($taskShortcutPath)
if ((Test-Path -LiteralPath $taskShortcutPath) -and $taskShortcut.TargetPath -ne $taskPython) {
    throw 'A different shortcut already uses this name; it was left unchanged.'
}
$taskShortcut.TargetPath = $taskPython
$taskShortcut.Arguments = '"' + $taskLauncher + '"'
$taskShortcut.WorkingDirectory = $taskProject
$taskShortcut.Description = 'CME 모의투자 대회용 대시보드'
$taskShortcut.WindowStyle = 7
$taskShortcut.IconLocation = (Join-Path $env:SystemRoot 'System32\shell32.dll') + ',17'
$taskShortcut.Save()
Write-Output $taskShortcutPath
