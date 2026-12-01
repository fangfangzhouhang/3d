param(
  [Parameter(Mandatory = $true)] [string] $F103Firmware,
  [string] $Gcc = 'gcc',
  [string] $Python = 'python',
  [string] $BuildDir = (Join-Path ([IO.Path]::GetTempPath()) 'mcv-f407-protocol')
)
$ErrorActionPreference = 'Stop'
$firmware = (Resolve-Path $F103Firmware).Path
$null = New-Item -ItemType Directory -Force -Path $BuildDir
$build = (Resolve-Path $BuildDir).Path
$includes = foreach ($dir in @('common/tests/support','common/board','common/safety','common/serial','motion','pump')) {
  '-I'; Join-Path $firmware $dir
}
$sources = foreach ($file in @('pump/pump.c','motion/stepmotor.c','motion/z_axis_config.c','motion/limit_input.c','common/board/stm32f10x_it.c','common/tests/support/fake_board.c','common/safety/control_core.c','common/serial/mcv1_protocol.c','common/tests/protocol_peer.c')) {
  Join-Path $firmware $file
}
$f103 = Join-Path $build 'f103_protocol_peer.exe'
& $Gcc -std=c99 -O0 -Wall -Wextra -Werror @includes @sources -o $f103
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $Python (Join-Path $PSScriptRoot 'check-f103-wire.py') $f103 (Join-Path $build 'test_protocol.exe') (Join-Path $build 'test_fluid_fixture.exe')
exit $LASTEXITCODE
