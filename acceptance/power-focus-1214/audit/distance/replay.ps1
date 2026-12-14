param([Parameter(Mandatory=$true)][string]$Project,[string]$Run=('replay-'+[Guid]::NewGuid().ToString('N').Substring(0,10)))
$ErrorActionPreference='Stop'
if ($Run -notmatch '^[a-zA-Z0-9_-]+$'){throw 'Use a fresh direct child directory'}
$Project=(Resolve-Path -LiteralPath $Project).Path
if (-not (Test-Path -LiteralPath (Join-Path $Project 'demo\web_bridge.py'))) {throw 'Point -Project at MicroCleaningVision'}
$out=Join-Path $PSScriptRoot $Run
if(Test-Path -LiteralPath $out){throw 'Do not overwrite prior evidence'}
New-Item -ItemType Directory -Path $out | Out-Null
foreach($item in 'snapshot.py','bridge_probe.py','bridge_distance.py','distance.cjs','races.cjs','verdict.py'){
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $item) -Destination (Join-Path $out $item)
}
Push-Location $out
try {
    $env:PYTHONIOENCODING='utf-8'
    python -B snapshot.py $Project
    if($LASTEXITCODE){throw 'snapshot failed'}
    python -B bridge_distance.py
    if($LASTEXITCODE){throw 'bridge experiment failed'}
    node distance.cjs
    $uiResult=$LASTEXITCODE
    node races.cjs
    $raceResult=$LASTEXITCODE
    python -B verdict.py
    if($LASTEXITCODE -or $uiResult -or $raceResult){throw 'HOLD: inspect out/verdict.json, out/races.json and out/distance-ui.json'}
} finally { Pop-Location }
