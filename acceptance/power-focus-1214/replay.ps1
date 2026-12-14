# Offline only. Run with PowerShell 7 from a complete checkout.
[CmdletBinding()]
param([string]$OutputDirectory, [switch]$Precommit, [switch]$VerifyOnly)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if (!$OutputDirectory) { $OutputDirectory = Join-Path ([IO.Path]::GetTempPath()) ('mcv-pf-'+[Guid]::NewGuid().ToString('N').Substring(0,10)) }
$out = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $out) { throw "Choose a new output directory: $out" }
if (!$env:MCV_PLAYWRIGHT_PATH) {
    foreach ($p in @((Join-Path $repo 'MicroCleaningVision/node_modules/playwright'),(Join-Path $HOME '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'))) {
        if (Test-Path -LiteralPath (Join-Path $p 'index.mjs')) { $env:MCV_PLAYWRIGHT_PATH=$p; break }
    }
}
if (!$VerifyOnly -and !$env:MCV_PLAYWRIGHT_PATH) { throw 'Set MCV_PLAYWRIGHT_PATH to the Playwright package directory' }
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
if ($VerifyOnly) {
    $check = @('-B',(Join-Path $PSScriptRoot 'verify.py'))
    if ($Precommit) { $check += '--index' }
    & $python @check
    if ($LASTEXITCODE) { throw 'Verification failed' }
    return
}
$argsForRun = @('-X','utf8','-B',(Join-Path $PSScriptRoot 'replay.py'),'--output',$out)
if ($Precommit) {
    & $python -B (Join-Path $PSScriptRoot 'verify.py') --index
    if ($LASTEXITCODE) { throw 'Staged verification failed' }
    $argsForRun += '--index'
}
& $python @argsForRun
if ($LASTEXITCODE) { throw 'Application acceptance failed' }
& $python -B (Join-Path $PSScriptRoot 'counterexamples.py') $out
if ($LASTEXITCODE) { throw 'Historical counterexample replay failed' }
$fw = Join-Path $repo 'MicroCleaningVision/firmware/STM32F407ZGT6'
$diffArgs = @('-C',$repo,'diff','--quiet')
if (!$Precommit) { $diffArgs += 'HEAD' }
& git @diffArgs -- MicroCleaningVision/firmware
if ($LASTEXITCODE) { throw 'Firmware must match the verified source tree' }
$script = Join-Path $PSScriptRoot 'firmware/host-power-replay.sh'
$scriptLinux = wsl.exe -- wslpath -a ($script.Replace('\','/'))
if ($LASTEXITCODE) { throw 'WSL path resolution failed' }
$log = Join-Path $out 'host-replay.log'
wsl.exe --cd $fw -- bash $scriptLinux > $log 2>&1
if ($LASTEXITCODE -or !(Select-String -LiteralPath $log -SimpleMatch 'HOST SUCCESS 16 scenarios plus UART configuration') -or !(Select-String -LiteralPath $log -SimpleMatch 'PASS 52 matching steps')) { throw "Firmware simulation failed. See $log" }
Write-Output "Offline replay passed. Evidence: $out"
