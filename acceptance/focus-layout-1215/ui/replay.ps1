# PowerShell 7. Run from any directory. All movement in this test is simulated.
param(
  [string]$Out = (Join-Path ([IO.Path]::GetTempPath()) ('mcv-layout-' + [guid]::NewGuid().ToString('N'))),
  [switch]$Baseline
)
$ErrorActionPreference = 'Stop'
$project = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../MicroCleaningVision')).Path
$Out = [IO.Path]::GetFullPath($Out)
if (Test-Path -LiteralPath $Out) {
    if (Get-ChildItem -LiteralPath $Out -Force) { throw "Use a new folder for evidence: $Out" }
} else { New-Item -ItemType Directory -Path $Out | Out-Null }
$old = @{}
foreach ($key in @('PYTHONPATH','PYTHONDONTWRITEBYTECODE','MCV_LAYOUT_DIR','MCV_LAYOUT_BASELINE','MCV_SIX_SCREENS','MCV_FOCUS_SCREEN_DIR','MCV_LIVE_QA_OUTPUT')) {
    $old[$key] = [Environment]::GetEnvironmentVariable($key)
}
function Invoke-LayoutCase([string]$name,[string[]]$arguments) {
    $env:MCV_SIX_SCREENS = Join-Path $Out $name
    & node @arguments 2>&1 | Tee-Object -FilePath (Join-Path $Out "$name.log")
    if ($LASTEXITCODE -ne 0) { throw "Failed $name" }
}
Push-Location $project
try {
    $env:PYTHONPATH = (Resolve-Path -LiteralPath '../acceptance/power-focus-1214').Path
    if (!(Test-Path -LiteralPath (Join-Path $env:PYTHONPATH 'sitecustomize.py'))) { throw 'Missing serial guard' }
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:MCV_LAYOUT_BASELINE = if ($Baseline) { '1' } else { '0' }
    $variant = if ($Baseline) { 'before' } else { 'after' }
    $env:MCV_LAYOUT_DIR = Join-Path $Out $variant
    $env:MCV_FOCUS_SCREEN_DIR = Join-Path $Out 'focus'
    $env:MCV_LIVE_QA_OUTPUT = $Out
    Invoke-LayoutCase fixtures @('--test','--test-concurrency=1','webui/qa/test-autofocus-run.mjs','webui/qa/test-kiosk-loop.mjs','webui/qa/test-live-fullscreen.mjs')
    Invoke-LayoutCase workflow @('webui/qa/six-step.mjs')
    Invoke-LayoutCase calibration @('webui/qa/six-step.mjs','--calibration')
    if (!$Baseline) {
        $env:MCV_LAYOUT_DIR = $null
        Invoke-LayoutCase legacy @('webui/qa/six-step.mjs','--legacy')
    }
    $check = Join-Path $PSScriptRoot 'verify-layout.mjs'
    if (Test-Path -LiteralPath $check) { Invoke-LayoutCase geometry @($check,$Out,$variant) }
} finally {
    Pop-Location
    foreach ($key in $old.Keys) { [Environment]::SetEnvironmentVariable($key,$old[$key]) }
    Write-Output "Evidence $Out"
}
