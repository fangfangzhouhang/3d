#!/usr/bin/env bash
# Run from STM32F407ZGT6/. Equivalent GCC options, profiles and scenarios to
# Tests/{motion,uart,protocol}/run-host-tests.ps1 plus generated UART checks.
set -euo pipefail
export LC_ALL=C.UTF-8
out=$(mktemp -d)
echo "HOST-BUILD $out"
gcc --version | head -1
n=0
run(){ echo "CASE $*"; "$out/$@"; n=$((n+1)); }
cflags=(-std=c99 -O2 -Wall -Wextra -Werror -pedantic)
inc=(-ITests/motion/mock -ICore/Inc -IUSER/app -IUSER/bsp -IUSER/motion -IUSER/uart -IUSER/safety -IUSER/devices -IUSER/devices/pump -IUSER/devices/valve -IUSER/devices/fluid -IUSER/devices/pressure)
common=(USER/app/app.c USER/bsp/board_io.c USER/motion/stepper_axis.c USER/motion/motion.c USER/motion/encoder.c USER/safety/limit_input.c USER/safety/safety_inputs.c USER/safety/safety.c)
gcc "${cflags[@]}" "${inc[@]}" -DSAFETY_Z_DOWN_INSTALLATION=2 Tests/motion/test_motion.c "${common[@]}" -o "$out/motion-dual"
run motion-dual
run motion-dual --bad-hardware
run motion-dual --bad-input
run motion-dual --bad-power
gcc "${cflags[@]}" "${inc[@]}" Tests/motion/test_motion.c "${common[@]}" -o "$out/motion-site"
run motion-site --site-limits
run motion-site --reserved-pin
for bench in 1 0; do
 gcc -std=c99 -Wall -Wextra -Werror -DMCV_UART_BENCH_ENABLE="$bench" -ITests/uart -IUSER/uart Tests/uart/test_uart.c USER/uart/uart_{rx,tx,app,port}.c -o "$out/uart-$bench"
 run "uart-$bench"
done
python3 -B Tests/uart/check-generated-config.py
inc=(-ITests/motion/mock -ICore/Inc -IUSER/app -IUSER/bsp -IUSER/motion -IUSER/protocol -IUSER/safety -IUSER/devices -IUSER/devices/pump -IUSER/devices/valve -IUSER/devices/fluid -IUSER/devices/pressure -IUSER/uart)
proto=(Tests/protocol/test_protocol.c Core/Src/gpio.c "${common[@]}" USER/devices/devices.c USER/devices/switched_output.c USER/devices/pump/pump.c USER/devices/valve/valve.c USER/devices/fluid/fluid_controller.c USER/devices/pressure/pressure_feedback.c USER/protocol/command_parser.c USER/protocol/command_dispatch.c USER/protocol/protocol_compat.c)
gcc "${cflags[@]}" -DMCV_PROTOCOL_ENABLE=1 "${inc[@]}" "${proto[@]}" -Wl,--wrap=Devices_AllSafe -o "$out/protocol"
run protocol
run protocol --boot
run protocol --arm-cycle
run protocol --bounded-z
run protocol --power
gcc "${cflags[@]}" -DMCV_PROTOCOL_ENABLE=1 -DMCV_FLUID_COMMISSIONED=1 -DFLUID_VALVE_PREPARE_MS=10 -DFLUID_RESIDUAL_WAIT_MS=15 -DFLUID_FAULT_CLOSE_CONFIRMED=1 "${inc[@]}" "${proto[@]}" -Wl,--wrap=Devices_AllSafe -o "$out/fluid"
run fluid --fluid
run fluid --fluid-init-fault
run fluid --fluid-off-write-fault
echo "HOST SUCCESS $n scenarios plus UART configuration"
f103=../STM32F103C8T6
(
 cd "$f103"
 gcc -std=c99 -O0 -Wall -Wextra -Werror -Icommon/tests/support -Icommon/board -Icommon/safety -Icommon/serial -Imotion -Ipump pump/pump.c motion/stepmotor.c motion/z_axis_config.c motion/limit_input.c common/board/stm32f10x_it.c common/tests/support/fake_board.c common/safety/control_core.c common/serial/mcv1_protocol.c common/tests/protocol_peer.c -o "$out/f103"
)
python3 -B Tests/protocol/check-f103-wire.py "$out/f103" "$out/protocol" "$out/fluid"
