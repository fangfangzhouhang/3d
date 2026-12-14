param(
    [Parameter(Mandatory=$true)][string]$Project,
    [string]$Run = ('replay-' + [Guid]::NewGuid().ToString('N').Substring(0,10))
)
$ErrorActionPreference='Stop'
if ($Run -notmatch '^[a-zA-Z0-9_-]+$') {throw 'Run must be a fresh child directory name'}
$Project=(Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project 'demo\web_bridge.py'))) {throw 'Project must point to the MicroCleaningVision folder'}
$dest=Join-Path $PSScriptRoot $Run
if (Test-Path -LiteralPath $dest) {throw 'Refusing to overwrite old evidence'}
New-Item -ItemType Directory -Path $dest | Out-Null
foreach ($file in 'snapshot.py','bridge_probe.py','confirm_paths.py','recovery.py','edge_probe.py','counter.c','host.sh','ui.cjs','supplement.py','verdict.py') {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $file) -Destination (Join-Path $dest $file)
}
$hostScript=Join-Path $dest 'host.sh'
[IO.File]::WriteAllText($hostScript, [IO.File]::ReadAllText($hostScript).Replace("`r`n","`n"), [Text.UTF8Encoding]::new($false))
Push-Location $dest
try {
    $env:PYTHONIOENCODING='utf-8'
    python -B snapshot.py $Project
    if ($LASTEXITCODE) {throw 'snapshot failed'}
    wsl.exe -- bash ./host.sh
    if ($LASTEXITCODE) {throw 'host test failed'}
    foreach ($file in 'bridge_probe.py','confirm_paths.py','recovery.py','edge_probe.py','supplement.py') {
        python -B $file
        if ($LASTEXITCODE) {throw "failed $file"}
    }
    node ui.cjs
    if ($LASTEXITCODE) {throw 'offline UI test failed'}
    python -B verdict.py
    if ($LASTEXITCODE) {throw 'independent review failed'}
}
finally {
    Pop-Location
}
