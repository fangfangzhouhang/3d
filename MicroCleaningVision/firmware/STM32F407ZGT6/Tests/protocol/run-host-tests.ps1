param(
  [string] $Gcc = 'gcc',
  [string] $BuildDir = (Join-Path ([IO.Path]::GetTempPath()) 'mcv-f407-protocol')
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$null = New-Item -ItemType Directory -Force -Path $BuildDir
$exe = Join-Path (Resolve-Path $BuildDir).Path 'test_protocol.exe'
$includes = foreach ($dir in @('Tests/motion/mock','Core/Inc','USER/app','USER/bsp','USER/motion','USER/protocol','USER/safety','USER/devices','USER/devices/pump','USER/devices/valve','USER/devices/fluid','USER/devices/pressure','USER/uart')) {
  '-I'; Join-Path $root $dir
}
$sources = foreach ($file in @('Tests/protocol/test_protocol.c','Core/Src/gpio.c','USER/app/app.c','USER/bsp/board_io.c','USER/motion/stepper_axis.c','USER/motion/motion.c','USER/motion/encoder.c','USER/safety/limit_input.c','USER/safety/safety_inputs.c','USER/safety/safety.c','USER/devices/devices.c','USER/devices/switched_output.c','USER/devices/pump/pump.c','USER/devices/valve/valve.c','USER/devices/fluid/fluid_controller.c','USER/devices/pressure/pressure_feedback.c','USER/protocol/command_parser.c','USER/protocol/command_dispatch.c','USER/protocol/protocol_compat.c')) {
  Join-Path $root $file
}
& $Gcc -std=c99 -O2 -Wall -Wextra -Werror -pedantic '-DMCV_PROTOCOL_ENABLE=1' @includes @sources '-Wl,--wrap=Devices_AllSafe' -o $exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $exe
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
foreach ($scenario in @('--boot', '--arm-cycle', '--bounded-z', '--power')) {
  & $exe $scenario
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
$fixture = Join-Path (Resolve-Path $BuildDir).Path 'test_fluid_fixture.exe'
$defines = @('-DMCV_FLUID_COMMISSIONED=1',
             '-DFLUID_VALVE_PREPARE_MS=10','-DFLUID_RESIDUAL_WAIT_MS=15','-DFLUID_FAULT_CLOSE_CONFIRMED=1')
& $Gcc -std=c99 -O2 -Wall -Wextra -Werror -pedantic '-DMCV_PROTOCOL_ENABLE=1' @defines @includes @sources '-Wl,--wrap=Devices_AllSafe' -o $fixture
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $fixture --fluid
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $fixture --fluid-init-fault
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $fixture --fluid-off-write-fault
exit $LASTEXITCODE
