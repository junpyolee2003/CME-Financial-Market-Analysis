$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
if ($nodeCommand) {
    $nodePath = $nodeCommand.Source
} else {
    $portable = Get-ChildItem -LiteralPath (Join-Path $env:TEMP 'macro-terminal-node') -Filter node.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $portable) { throw 'Install Node.js 22.12+ or run Start-Terminal.ps1 once to prepare the portable runtime.' }
    $nodePath = $portable.FullName
}
$env:PATH = "$(Split-Path -Parent $nodePath);$env:PATH"
& $nodePath scripts/start-local.mjs
exit $LASTEXITCODE
