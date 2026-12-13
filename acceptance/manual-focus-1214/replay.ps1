# Run from a checkout with the project's kiosk test dependencies.
# Intentionally never opens a serial port, physical camera or remote bridge.
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$runRoot = Join-Path ([IO.Path]::GetTempPath()) ('mcv-mf-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $runRoot
Write-Output "Offline results $runRoot"
Set-Location -LiteralPath (Join-Path $repo 'MicroCleaningVision')
$env:PYTHONPATH = "$runRoot;$PWD"
$env:TEMP = $runRoot
$env:TMP = $runRoot
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:MCV_QA_PYTHON = (Get-Command python).Source
if (!$env:MCV_QA_BROWSER) { $env:MCV_QA_BROWSER = 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe' }
if (!$env:MCV_IMAGE_BROWSER) { $env:MCV_IMAGE_BROWSER = 'C:\Program Files\Google\Chrome\Application\chrome.exe' }
if (!$env:MCV_PLAYWRIGHT_PATH) { $env:MCV_PLAYWRIGHT_PATH = (Resolve-Path 'node_modules/playwright').Path }
$env:MCV_MANUAL_OUTPUT = Join-Path $runRoot 'manual'
$env:MCV_LIVE_QA_OUTPUT = Join-Path $runRoot 'live'
@'
import serial, serial.tools.list_ports
def blocked(*a, **kw):
    raise AssertionError("Serial devices are disabled during offline acceptance")
serial.Serial.open = blocked
serial.tools.list_ports.comports = lambda *a,**kw: []
'@ | Set-Content -LiteralPath (Join-Path $runRoot 'sitecustomize.py') -Encoding ascii
python -X utf8 -B -c "import serial,sitecustomize; assert serial.Serial.open is sitecustomize.blocked"
if ($LASTEXITCODE) { throw 'Serial guard inactive' }
# Run the suites serially. Mock ports also acquire a lease in the checkout.
python -X utf8 -B -m pytest -q --disable-warnings -p no:cacheprovider --tb=short test/test_scan_origin_focus.py test/test_scan_workflow.py test/test_web_bridge_capture.py test/test_mv_camera.py::test_real_capture_rejects_fallback_after_disconnect test/test_kiosk_workflow_arm.py test/test_workflow_focus.py test/test_workflow_end_to_end.py test/test_workflow_archive.py test/test_focus_guardrails.py test/test_kiosk_six.py --junitxml="$runRoot\python.xml"
if ($LASTEXITCODE) { throw 'Python suite failed' }
node --test --test-reporter=tap --test-concurrency=1 webui/qa/test-live-fullscreen.mjs webui/qa/test-real-jog-console.mjs webui/qa/test-scale-scan-nav.mjs webui/qa/test-ui-merge-live.mjs webui/qa/test-light-capture.mjs webui/qa/test-light-controls.mjs
if ($LASTEXITCODE) { throw 'UI suite failed' }
foreach ($caseName in @('six-step','legacy','ux-touch','ux-guide-restart','ux-visit')) {
    $env:MCV_SIX_SCREENS = Join-Path $runRoot $caseName
    if ($caseName -eq 'legacy') {
        node webui/qa/six-step.mjs --legacy
    } else {
        node "webui/qa/$caseName.mjs"
    }
    if ($LASTEXITCODE) { throw "$caseName failed" }
}
Write-Output "Offline PASS $runRoot"
