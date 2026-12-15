# Requires PowerShell 7. Isolated Mock bridge and intercepted fixtures only.
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path (Join-Path $PSScriptRoot '../../../MicroCleaningVision')).Path
$out = Join-Path ([IO.Path]::GetTempPath()) ("mcv-loop-ui-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $out | Out-Null
$old = @{}
foreach ($key in @('PYTHONPATH','PYTHONDONTWRITEBYTECODE','MCV_FOCUS_SCREEN_DIR','MCV_SIX_SCREENS')) {
    $old[$key] = [Environment]::GetEnvironmentVariable($key)
}
function Invoke-McvTouchCheck([string] $name, [string[]] $nodeArgs) {
    $env:MCV_SIX_SCREENS = Join-Path $out $name
    & node @nodeArgs 2>&1 | Tee-Object -FilePath (Join-Path $out "$name.log")
    if ($LASTEXITCODE -ne 0) { throw "Failed $name" }
}
Push-Location $project
try {
    $env:PYTHONPATH = (Resolve-Path ../acceptance/power-focus-1214).Path
    if (!(Test-Path (Join-Path $env:PYTHONPATH 'sitecustomize.py'))) { throw 'Missing serial guard' }
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:MCV_FOCUS_SCREEN_DIR = Join-Path $out 'fixture'
    Invoke-McvTouchCheck fixture @('--test','--test-concurrency=1','webui/qa/test-autofocus-run.mjs','webui/qa/test-kiosk-loop.mjs')
    Invoke-McvTouchCheck calibration @('webui/qa/six-step.mjs','--calibration')
    Invoke-McvTouchCheck workflow @('webui/qa/six-step.mjs')
    Invoke-McvTouchCheck legacy @('webui/qa/six-step.mjs','--legacy')
} finally {
    Pop-Location
    foreach ($key in $old.Keys) { [Environment]::SetEnvironmentVariable($key,$old[$key]) }
    Write-Output "Output directory $out"
}
