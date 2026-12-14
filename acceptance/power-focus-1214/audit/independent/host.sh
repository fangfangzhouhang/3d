set -euo pipefail
cd "$(dirname "$0")"
mkdir -p out
export TMPDIR="$PWD/out"
base=src/firmware/STM32F407ZGT6
d=$base/USER
inc=(-I"$base/Tests/motion/mock" -I"$base/Core/Inc")
for folder in motion bsp safety devices devices/{pump,valve,fluid,pressure}; do inc+=(-I"$d/$folder"); done
gcc --version >out/gcc.txt
gcc -std=c11 -O2 -g -Wall -Wextra -Werror -pedantic -fsanitize=undefined -fno-sanitize-recover=all "${inc[@]}" counter.c "$d"/motion/{motion,stepper_axis}.c "$d"/bsp/board_io.c "$d"/safety/{safety,safety_inputs,limit_input}.c -o out/counter
{
  out/counter 0 0 0
  for mode in 1 2 3; do
    for cut in {0..13}; do
      for service in 0 1; do out/counter "$mode" "$cut" "$service"; done
    done
  done
  out/counter 4 0 0
  out/counter 5 0 0
} > out/host.jsonl
wc -l out/host.jsonl
