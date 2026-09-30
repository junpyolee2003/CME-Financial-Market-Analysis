$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

# Portable Node is isolated in TEMP; the system installation and user PATH are untouched.
$nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
if ($nodeCommand) {
    $nodeDirectory = Split-Path -Parent $nodeCommand.Source
} else {
    $runtimeDirectory = Join-Path $env:TEMP 'macro-terminal-node'
    $portable = Get-ChildItem -LiteralPath $runtimeDirectory -Filter node.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $portable) {
        Write-Host 'Downloading official Node.js 22 LTS (portable runtime)...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $baseUrl = 'https://nodejs.org/dist/latest-v22.x/'
        $checksums = (Invoke-WebRequest -UseBasicParsing ($baseUrl + 'SHASUMS256.txt')).Content
        $entry = ($checksums -split "`n" | Where-Object { $_ -match 'win-x64.zip$' } | Select-Object -First 1).Trim() -split '\s+'
        if ($entry.Count -ne 2) { throw 'Could not resolve the official Node.js archive.' }
        New-Item -ItemType Directory -Path $runtimeDirectory -Force | Out-Null
        $archivePath = Join-Path $runtimeDirectory $entry[1]
        Invoke-WebRequest -UseBasicParsing ($baseUrl + $entry[1]) -OutFile $archivePath
        if ((Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry[0]) { throw 'Node.js checksum verification failed.' }
        Expand-Archive -LiteralPath $archivePath -DestinationPath $runtimeDirectory -Force
        $portable = Get-ChildItem -LiteralPath $runtimeDirectory -Filter node.exe -Recurse | Select-Object -First 1
    }
    $nodeDirectory = $portable.DirectoryName
}
$env:PATH = "$nodeDirectory;$env:PATH"
$nodeVersion = & (Join-Path $nodeDirectory 'node.exe') -p 'process.versions.node'
if ([version]$nodeVersion -lt [version]'22.12.0') { throw 'Node.js 22.12 or newer is required.' }
$npmPath = Join-Path $nodeDirectory 'npm.cmd'
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
if (-not (Test-Path -LiteralPath 'node_modules/next/package.json')) {
    & $npmPath ci
    if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
}
Write-Host 'Macro Terminal: http://localhost:3000'
Write-Host 'Press Ctrl+C to stop.'
& $npmPath run dev
exit $LASTEXITCODE
