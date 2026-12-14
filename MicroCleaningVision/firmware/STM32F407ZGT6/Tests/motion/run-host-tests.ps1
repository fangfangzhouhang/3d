param(
  [string] $Gcc = 'gcc',
  [string] $BuildDir = (Join-Path ([IO.Path]::GetTempPath()) 'mcv-f407-stage3-motion')
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$null = New-Item -ItemType Directory -Force -Path $BuildDir
$buildPath = (Resolve-Path $BuildDir).Path
$sources = @(
  (Join-Path $PSScriptRoot 'test_motion.c'),
  (Join-Path $root 'USER/app/app.c'),
  (Join-Path $root 'USER/bsp/board_io.c'),
  (Join-Path $root 'USER/motion/stepper_axis.c'),
  (Join-Path $root 'USER/motion/motion.c'),
  (Join-Path $root 'USER/motion/encoder.c'),
  (Join-Path $root 'USER/safety/limit_input.c'),
  (Join-Path $root 'USER/safety/safety_inputs.c'),
  (Join-Path $root 'USER/safety/safety.c')
)
$includeDirs = @(
  (Join-Path $PSScriptRoot 'mock'),
  (Join-Path $root 'Core/Inc'),
  (Join-Path $root 'USER/app'),
  (Join-Path $root 'USER/bsp'),
  (Join-Path $root 'USER/motion'),
  (Join-Path $root 'USER/uart'),
  (Join-Path $root 'USER/safety'),
  (Join-Path $root 'USER/devices')
  (Join-Path $root 'USER/devices/pump')
  (Join-Path $root 'USER/devices/valve')
  (Join-Path $root 'USER/devices/fluid')
  (Join-Path $root 'USER/devices/pressure')
)
$includeArgs = foreach ($directory in $includeDirs) { '-I'; $directory }

function Build-Tests([string] $Executable, [string[]] $Defines) {
  & $Gcc -std=c99 -O2 -Wall -Wextra -Werror -pedantic @includeArgs @Defines @sources -o $Executable
  if ($LASTEXITCODE -ne 0) { throw "Host test compilation failed: $Executable" }
}

function Run-Tests([string] $Executable, [string[]] $Arguments = @()) {
  & $Executable @Arguments
  if ($LASTEXITCODE -ne 0) { throw "Host tests failed: $Executable $Arguments" }
}

$fixture = Join-Path $buildPath 'test_motion_dual_limit_fixture.exe'
Write-Output 'Host profile: two simulated Z sensors'
Build-Tests $fixture @('-DSAFETY_Z_DOWN_INSTALLATION=2')
Run-Tests $fixture
foreach ($scenario in @('--bad-hardware', '--bad-input', '--bad-power')) {
  Run-Tests $fixture @($scenario)
}

$site = Join-Path $buildPath 'test_motion_site_profile.exe'
Write-Output 'Host profile: one installed Z limit and reserved PB12'
Build-Tests $site @()
Run-Tests $site @('--site-limits')
Run-Tests $site @('--reserved-pin')
