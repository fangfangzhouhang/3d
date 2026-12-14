/* Execute the production App, parser, dispatcher, Motion and Safety together. */
#define main motion_regression_main
#include "../motion/test_motion.c"
#undef main

#include "command_parser.h"
#include "fluid_controller.h"
#include "fluid_config.h"
#include "gpio.h"
#include "switched_output.h"
#include "uart_rx.h"
#include "uart_tx.h"
#include <stdlib.h>

static const char *const *input;
static unsigned input_count;
static char output[1024];
static size_t output_count;
static bool full_normal;
static bool full_critical;
static unsigned critical_frames;
static UartRxStats rx_stats;
static UartTxStats uart_tx_stats;
static bool rx_ready = true;

void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin) { port->ODR ^= pin; }
void UartTx_Service(void) {}
bool UartRx_IsReady(void) { return rx_ready; }
bool UartTx_IsHealthy(void) { return true; }
const UartRxStats *UartRx_GetStats(void) { return &rx_stats; }
const UartTxStats *UartTx_GetStats(void) { return &uart_tx_stats; }
bool UartTx_CanEnqueue(UartTxPriority priority)
{
  return priority == UART_TX_NORMAL ? !full_normal : !full_critical;
}
UartTxResult UartTx_Enqueue(UartTxPriority priority, const void *data, size_t length)
{
  if (!UartTx_CanEnqueue(priority)) return UART_TX_FULL;
  if (priority == UART_TX_CRITICAL) ++critical_frames;
  assert(output_count + length < sizeof(output));
  memcpy(output + output_count, data, length);
  output_count += length;
  output[output_count] = '\0';
  return UART_TX_QUEUED;
}
void UartRx_Service(void (*on_line)(const char *), void (*on_reject)(UartRxReject))
{
  unsigned i, count = input_count;
  input_count = 0u;
  for (i = 0; i < count; ++i) {
    if (input[i] == NULL) on_reject(UART_RX_TOO_LONG);
    else on_line(input[i]);
  }
}

static void batch(const char *const *lines, unsigned count, const char *expected)
{
  output_count = 0u;
  output[0] = '\0';
  input = lines;
  input_count = count;
  App_Service();
  if (strcmp(output, expected) != 0) {
    fprintf(stderr, "Expected [%s], got [%s]\n", expected, output);
    assert(false);
  }
}
static void expect(const char *line, const char *expected)
{
  batch(&line, 1u, expected);
}

static void wire_peer(void)
{
  char line[256];
  while (fgets(line, sizeof(line), stdin) != NULL) {
    const char *request = line;
    line[strcspn(line, "\r\n")] = '\0';
    output_count = 0u;
    output[0] = '\0';
    if (strncmp(line, "@XY ", 4u) == 0) {
      unsigned ticks = (unsigned)strtoul(line + 4u, NULL, 10);
      while (ticks-- != 0u) {
        step_timer_irq(MOTION_X);
        step_timer_irq(MOTION_Y);
      }
    } else {
      if (strlen(line) >= PROTOCOL_LINE_CAP) request = NULL;
      input = &request;
      input_count = 1u;
      App_Service();
    }
    fputs(output, stdout);
    puts("@END");
  }
}

static void fill_boot_id(uint32_t first_word)
{
  unsigned i;
  for (i = 0u; i < 4u; ++i) {
    RNG->SR = RNG_SR_DRDY;
    RNG->DR = first_word + i;
    App_Service();
  }
  RNG->SR = 0u;
  assert(App_BootIdReady());
}

static void test_boot_id(void)
{
  static const char mcv_info[] =
    "MCV1|INFO|FW=3.3.3|BOOT=10203040102030411020304210203043|CAPS=XYZ,ARM1,DISARM,FLUID_OFF\r\n";
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  expect("MCV1|INFO", "MCV1|INFO|FW=3.3.3|BOOT=PENDING|CAPS=XYZ,ARM1,DISARM,FLUID_OFF\r\n");
  expect("ARM", "ERR: BOOT_UNAVAILABLE\r\n");
  RNG->SR = RNG_SR_SEIS | RNG_SR_DRDY;
  expect("MCV1|INFO", "MCV1|INFO|FW=3.3.3|BOOT=UNAVAILABLE|CAPS=XYZ,ARM1,DISARM,FLUID_OFF\r\n");
  expect("ARM", "ERR: BOOT_UNAVAILABLE\r\n");
  RNG->SR = 0u;
  App_BootIdInit();
  tick_ms += 20u;
  expect("MCV1|INFO", "MCV1|INFO|FW=3.3.3|BOOT=UNAVAILABLE|CAPS=XYZ,ARM1,DISARM,FLUID_OFF\r\n");
  App_BootIdInit();
  fill_boot_id(0x10203040u);
  expect("MCV1|INFO", mcv_info);
  App_BootIdInit();
  fill_boot_id(0xA0B0C0D0u);
  expect("MCV1|INFO",
         "MCV1|INFO|FW=3.3.3|BOOT=A0B0C0D0A0B0C0D1A0B0C0D2A0B0C0D3|CAPS=XYZ,ARM1,DISARM,FLUID_OFF\r\n");
  puts("PASS Boot ID pending, error, timeout, distinct modeled entropy and wire INFO");
}

static void bounded_reject(const char *line, const char *reply)
{
  unsigned before = falling_edges[MOTION_Z];
  expect("ARM", "ARMED\r\n");
  expect(line, reply);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(falling_edges[MOTION_Z] == before);
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
}

static void ascend_two(void)
{
  unsigned i;
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 2 UP", "STEPZ_START N=2 UP\r\n");
  for (i = 0; i < 4u; ++i) step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_TARGET);
}

/* Serial text through the production parser, dispatcher, latch and timer. */
static void test_bounded_z(void)
{
  unsigned before;
  expect("PULSEZ 1 DOWN 2 0 1", "ERR: ARM_REQUIRED\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0 1", "ERR: Z_REFERENCE\r\n");
  expect("ARM", "ARMED\r\n");
  tick_ms += SAFETY_ARM_TIMEOUT_MS;
  expect("PULSEZ 1 DOWN 2 0 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS bounded DOWN requires fresh ARM and earns no credit at cold start");

  ascend_two();
  bounded_reject("PULSEZ 1 UP 2 0 1", "ERR: BAD_PULSEZ\r\n");
  bounded_reject("PULSEZ 1 DOWN -1 0 1", "ERR: BAD_PULSEZ\r\n");
  bounded_reject("PULSEZ 1 DOWN 4294967296 0 1", "ERR: BAD_PULSEZ\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0", "ERR: BAD_CMD\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0 1 extra", "ERR: BAD_CMD\r\n");
  bounded_reject("PULSEZ 0 DOWN 2 0 1", "ERR: N=0\r\n");
  bounded_reject("PULSEZ 20001 DOWN 2 0 1", "ERR: N>20000\r\n");
  puts("PASS malformed bounded DOWN and integer overflow consume unused ARM without pulses");
  bounded_reject("PULSEZ 1 DOWN 2 3 1", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 2 DOWN 2 1 2", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0 0", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 2 DOWN 2 0 1", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0 20001", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 1 DOWN 20001 0 1", "ERR: Z_LIMIT\r\n");
  bounded_reject("PULSEZ 1 DOWN 3 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS invalid floor, Z, cap, overshoot, or inflated ledger refused with no edge");

  expect("ARM", "ARMED\r\n");
  full_normal = true;
  expect("PULSEZ 1 DOWN 2 0 1", "");
  full_normal = false;
  batch(NULL, 0u, "ERR: TX_BUSY\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "ERR: ARM_REQUIRED\r\n");
  idle_axis(MOTION_Z);
  puts("PASS bounded DOWN TX backpressure leaves no authorization");

  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN", "ERR: Z_LIMIT\r\n");
  expect("PULSEZ 1 DOWN 2 1 1", "STEPZ_START N=1 DOWN\r\n");
  expect("PULSEZ 1 DOWN 2 1 1", "ERR: BUSY\r\n");
  assert(!output_high(directions[MOTION_Z]));
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  expect("READZ", "Z UP=0 DOWN=0 SENT=1 BUSY=0 POWER=1 LOSS=0\r\n");
  expect("PULSEZ 1 DOWN 1 0 1", "ERR: ARM_REQUIRED\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 1 1", "ERR: Z_REFERENCE\r\n");
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN 1 0 1", "STEPZ_START N=1 DOWN\r\n");
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS legacy DOWN remains blocked; bounded motion reaches floor without replay or overlapping starts");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  set_input(up_limit, true);
  before = falling_edges[MOTION_Z];
  expect("PULSEZ 1 DOWN 2 0 1", "ERR: FAULT\r\n");
  assert(Safety_GetStatus().faults == SAFETY_FAULT_Z_LIMIT_UP);
  assert(falling_edges[MOTION_Z] == before);
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  set_input(up_limit, false);
  expect("CLEAR", "CLEARED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS active upper input blocks bounded start and latches until released and cleared");

  /* A slow timer leaves time for an entire switch event between edges.
   * Sample it once in the foreground, release it before another timer IRQ. */
  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 2 DOWN 2 0 2", "STEPZ_START N=2 DOWN\r\n");
  before = falling_edges[MOTION_Z];
  set_input(up_limit, true);
  App_Service();
  set_input(up_limit, false);
  idle_axis(MOTION_Z);
  step_timer_irq(MOTION_Z);
  assert(falling_edges[MOTION_Z] == before && snapshot(MOTION_Z).completed_pulses == 0u);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  assert(Safety_GetStatus().faults == SAFETY_FAULT_Z_LIMIT_UP);
  expect("ARM", "ERR: FAULT\r\n");
  expect("CLEAR", "CLEARED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS foreground upper sample between timer edges halts bounded descent and latches");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 2 DOWN 2 0 2", "STEPZ_START N=2 DOWN\r\n");
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  before = falling_edges[MOTION_Z];
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(falling_edges[MOTION_Z] == before && snapshot(MOTION_Z).completed_pulses == 1u);
  assert(Safety_GetStatus().faults == SAFETY_FAULT_Z_LIMIT_UP);
  set_input(up_limit, false);
  expect("CLEAR", "CLEARED\r\n");
  puts("PASS upper input prevents the next falling edge on bounded descent");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "STEPZ_START N=1 DOWN\r\n");
  step_timer_irq(MOTION_Z);
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  set_input(up_limit, false);
  expect("READZ", "Z UP=0 DOWN=0 SENT=1 BUSY=0 POWER=1 LOSS=0\r\n");
  expect("MCV1|STATUS", "MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=FAULT_LATCHED|FAULTS=00000001|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000001\r\n");
  expect("ARM", "ERR: FAULT\r\n");
  expect("CLEAR", "CLEARED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS last rising edge latches upper fault even when SENT equals requested count");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "STEPZ_START N=1 DOWN\r\n");
  step_timer_irq(MOTION_Z);
  expect("STOP", "STEP_STOPPED\r\n");
  idle_axis(MOTION_Z);
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 2 UP", "STEPZ_START N=2 UP\r\n");
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  expect("DISARM", "DISARMED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS STOP during descent and aborted ascent cannot leave spendable credit");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "STEPZ_START N=1 DOWN\r\n");
  rx_ready = false;
  ++rx_stats.hardware_faults;
  expect("ARM", "ERR: FAULT\r\n");
  idle_axis(MOTION_Z);
  rx_ready = true;
  expect("CLEAR", "CLEARED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS UART input fault stops bounded descent, clears credit and latches");
}

static void restore_motor_power(void)
{
  set_input(power_sense, false);
  App_Service();
  tick_ms += 99u;
  assert(!Safety_MotorPower().present);
  ++tick_ms;
  assert(Safety_MotorPower().present);
  assert(!Safety_IsExecuting());
}

static void test_power(void)
{
  unsigned before;
  expect("READZ", "Z UP=0 DOWN=0 SENT=0 BUSY=0 POWER=0 LOSS=0\r\n");
  expect("ARM", "ERR: POWER_OFF\r\n");
  expect("PULSE 1", "ERR: POWER_OFF\r\n");
  expect("MOVEXY 1 FWD 1 REV", "ERR: POWER_OFF\r\n");
  expect("MOVE 1", "ERR: POWER_OFF\r\n");
  expect("TO_SCOPE", "ERR: POWER_OFF\r\n");
  expect("TO_NEEDLE", "ERR: POWER_OFF\r\n");
  expect("PULSEZ 1 UP", "ERR: POWER_OFF\r\n");
  expect("PULSEZ 1 DOWN", "ERR: POWER_OFF\r\n");
  expect("PULSEZ 1 DOWN 1 0 1", "ERR: POWER_OFF\r\n");
  assert(!Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y) && !Motion_IsBusy(MOTION_Z));
  assert(!Safety_AuthorizeMotion() && !Safety_BeginMotion());
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_UP) == MOTION_SAFETY_BLOCKED);
  assert(Motion_StartXY(1u, MOTION_FWD, 1u, MOTION_REV) == MOTION_SAFETY_BLOCKED);
  puts("PASS open PC3 reports power off and denies ARM, XY and Z without movement");

  tick_ms = UINT32_MAX - 105u;
  set_input(power_sense, false);
  App_Service();
  tick_ms += 99u;
  expect("ARM", "ERR: POWER_OFF\r\n");
  set_input(power_sense, true);
  expect("READZ", "Z UP=0 DOWN=0 SENT=0 BUSY=0 POWER=0 LOSS=0\r\n");
  restore_motor_power();
  expect("READZ", "Z UP=0 DOWN=0 SENT=0 BUSY=0 POWER=1 LOSS=0\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS power bounce restarts the full 100 ms wait across tick wrap without auto ARM");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  set_input(power_sense, true);
  assert(!Safety_BeginMotion());
  expect("READZ", "Z UP=0 DOWN=0 SENT=2 BUSY=0 POWER=0 LOSS=1\r\n");
  expect("READZ", "Z UP=0 DOWN=0 SENT=2 BUSY=0 POWER=0 LOSS=1\r\n");
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  restore_motor_power();
  expect("READZ", "Z UP=0 DOWN=0 SENT=2 BUSY=0 POWER=1 LOSS=1\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "ERR: ARM_REQUIRED\r\n");
  bounded_reject("PULSEZ 1 DOWN 2 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS idle drop revokes ARM at commit, clears Z credit and counts once across recovery");

  expect("ARM", "ARMED\r\n");
  expect("MOVEXY 2 FWD 2 REV", "STEP2_START X=2 FWD Y=2 REV\r\n");
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  set_input(power_sense, true);
  step_timer_irq(MOTION_X);
  idle_axis(MOTION_X);
  idle_axis(MOTION_Y);
  assert(snapshot(MOTION_X).completed_pulses == 0u && snapshot(MOTION_Y).completed_pulses == 0u);
  assert(Safety_GetStatus().faults == SAFETY_FAULT_MOTOR_POWER);
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  expect("ARM", "ERR: FAULT\r\n");
  restore_motor_power();
  expect("READZ", "Z UP=0 DOWN=0 SENT=2 BUSY=0 POWER=1 LOSS=2\r\n");
  expect("ARM", "ERR: FAULT\r\n");
  expect("CLEAR", "CLEARED\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS first XY timer observation of lost power stops both axes, latches and requires CLEAR then ARM");

  ascend_two();
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN 2 0 1", "STEPZ_START N=1 DOWN\r\n");
  before = falling_edges[MOTION_Z];
  set_input(power_sense, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(falling_edges[MOTION_Z] == before);
  assert(Safety_GetStatus().faults == SAFETY_FAULT_MOTOR_POWER);
  restore_motor_power();
  expect("CLEAR", "CLEARED\r\n");
  bounded_reject("PULSEZ 1 DOWN 1 0 1", "ERR: Z_REFERENCE\r\n");
  puts("PASS falling-edge check blocks descent immediately and invalidates remaining pulses");

  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 UP", "STEPZ_START N=1 UP\r\n");
  step_timer_irq(MOTION_Z);
  set_input(power_sense, true);
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).completed_pulses == 0u);
  assert(Safety_GetStatus().faults == (SAFETY_FAULT_MOTOR_POWER | SAFETY_FAULT_Z_LIMIT_UP));
  restore_motor_power();
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  set_input(up_limit, false);
  expect("CLEAR", "CLEARED\r\n");
  puts("PASS Z rising-edge loss leaves partial pulse uncredited and preserves concurrent upper fault");

  expect("ARM", "ARMED\r\n");
  expect("PULSE 1", "STEP_START N=1 FWD\r\n");
  before = falling_edges[MOTION_X];
  set_input(power_sense, true);
  App_Service();
  idle_axis(MOTION_X);
  step_timer_irq(MOTION_X);
  assert(falling_edges[MOTION_X] == before);
  expect("READZ", "Z UP=0 DOWN=0 SENT=0 BUSY=0 POWER=0 LOSS=5\r\n");
  restore_motor_power();
  expect("CLEAR", "CLEARED\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS foreground detects loss before next edge; repeated OFF samples do not double count");
}

static void test_arm_cycle(void)
{
  unsigned before;
  tick_ms = UINT32_MAX - 40u;
  expect("ARM", "ARMED\r\n");
  tick_ms += SAFETY_ARM_TIMEOUT_MS - 1u;
  expect("ARM", "ERR: ARM_REJECTED\r\n");
  ++tick_ms;
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 UP", "STEPZ_START N=1 UP\r\n");
  assert(Safety_GetStatus().state == SAFETY_EXECUTING);
  expect("ARM", "ERR: ARM_REJECTED\r\n");
  tick_ms += SAFETY_ARM_TIMEOUT_MS;
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  expect("PULSEZ 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS ARM expires across tick wrap; a running Z transaction finishes and consumes its grant");

  expect("ARM", "ARMED\r\n");
  expect("PULSE 3", "STEP_START N=3 FWD\r\n");
  before = falling_edges[MOTION_X];
  full_normal = true;
  expect("DISARM", "DISARMED\r\n");
  full_normal = false;
  step_timer_irq(MOTION_X);
  assert(falling_edges[MOTION_X] == before && !Motion_IsBusy(MOTION_X));
  expect("DISARM", "DISARMED\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  puts("PASS DISARM is idempotent, critical under backpressure and stops the executing transaction");

  expect("ARM", "ARMED\r\n");
  expect("PULSE 2", "STEP_START N=2 FWD\r\n");
  rx_ready = false;
  ++rx_stats.hardware_faults;
  expect("ARM", "ERR: FAULT\r\n");
  assert(!Motion_IsBusy(MOTION_X));
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  rx_ready = true;
  expect("MCV1|DIAG", "MCV1|DIAG|RXF=1|RXO=0|RXS=0|TXF=0\r\n");
  expect("CLEAR", "CLEARED\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  assert(Safety_GetStatus().last_fault == SAFETY_FAULT_COMMUNICATION);
  puts("PASS UART receive fault revokes motion; recovery and CLEAR require a fresh ARM");

  expect("ARM", "ARMED\r\n");
  ++uart_tx_stats.transfer_faults;
  expect("PULSE 1", "ERR: FAULT\r\n");
  expect("MCV1|DIAG", "MCV1|DIAG|RXF=1|RXO=0|RXS=0|TXF=1\r\n");
  assert(!Motion_IsBusy(MOTION_X) && Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
  puts("PASS TX DMA error counter revokes an unused ARM before the next command");
}

static void test_switched_output(void)
{
  GPIO_TypeDef port = {0};
  const BoardPin_t pin = { &port, GPIO_PIN_0 };
  SwitchedOutput output = {0};
  size_t before = gpio_write_count;
  assert(SwitchedOutput_GetState(&output) == SWITCH_OUTPUT_UNKNOWN);
  assert(SwitchedOutput_Set(&output, true) == SWITCH_OUTPUT_NOT_INITIALIZED);
  assert(SwitchedOutput_Set(&output, false) == SWITCH_OUTPUT_NOT_INITIALIZED);
  assert(SwitchedOutput_Init(&output, pin, true) == SWITCH_OUTPUT_BAD_CONFIG);
  assert(SwitchedOutput_GetState(&output) == SWITCH_OUTPUT_FAULT && gpio_write_count == before);
  port.MODER = 1u;
  assert(SwitchedOutput_Init(&output, pin, true) == SWITCH_OUTPUT_OK);
  assert(SwitchedOutput_GetState(&output) == SWITCH_OUTPUT_OFF);
  assert(SwitchedOutput_Set(&output, false) == SWITCH_OUTPUT_ALREADY);
  assert(SwitchedOutput_Set(&output, true) == SWITCH_OUTPUT_BLOCKED);
  assert(gpio_write_count == before + 1u);
  port.ODR |= GPIO_PIN_0;
  assert(SwitchedOutput_GetState(&output) == SWITCH_OUTPUT_FAULT);
  assert(SwitchedOutput_Set(&output, true) == SWITCH_OUTPUT_READBACK_ERROR);
  assert(SwitchedOutput_Set(&output, false) == SWITCH_OUTPUT_OK);
  assert(SwitchedOutput_GetState(&output) == SWITCH_OUTPUT_OFF);
  assert(gpio_write_count == before + 2u);
  gpio_write_count = before;
  puts("PASS shared driver distinguishes init, configuration, permission and latch errors");
}

#if MCV_FLUID_COMMISSIONED
static void advance_fluid(uint32_t elapsed, const char *expected)
{
  tick_ms += elapsed;
  batch(NULL, 0u, expected);
}

static void test_fluid_profile(void)
{
  int32_t pressure = 12345;
  size_t before;
  DevicesStatus_t status;
  assert(Pump_GetCapability() == PUMP_CAP_ON_OFF && Pump_GetStatus() == PUMP_OFF);
  assert(Devices_GetStatus().pump == PUMP_OFF && Devices_GetStatus().valve == VALVE_CLOSED);
  assert(PressureFeedback_ReadPa(&pressure) == PRESSURE_NOT_INSTALLED && pressure == 12345);
  expect("PUMP ON", "ERR: ARM_REQUIRED\r\n");
  expect("ARM", "ARMED\r\n");
  puts("PASS fluid driver initialization and absent pressure feedback");

  before = gpio_write_count;
  assert(Valve_Open() == VALVE_OK && Valve_Open() == VALVE_ALREADY);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == GPIO_PIN_6);
  assert(gpio_write_count == before + 1u && gpio_writes[before].pin == GPIO_PIN_6);
  before = gpio_write_count;
  assert(Pump_Start() == PUMP_OK && Pump_Start() == PUMP_ALREADY);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == (GPIO_PIN_0 | GPIO_PIN_6));
  assert(gpio_write_count == before + 1u && gpio_writes[before].pin == GPIO_PIN_0);
  before = gpio_write_count;
  assert(Valve_Close() == VALVE_OK && Valve_Close() == VALVE_ALREADY);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == GPIO_PIN_0);
  assert(gpio_write_count == before + 1u && gpio_writes[before].pin == GPIO_PIN_6);
  assert(Valve_Open() == VALVE_OK);
  before = gpio_write_count;
  assert(Pump_Stop() == PUMP_OK && Pump_Stop() == PUMP_ALREADY);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == GPIO_PIN_6);
  assert(gpio_write_count == before + 1u && gpio_writes[before].pin == GPIO_PIN_0);
  assert(Valve_Close() == VALVE_OK);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == 0u);
  puts("PASS independent pump and valve pins, repeated start and stop");

  gpio_write_count = 0u;
  expect("PUMP ON", "");
  assert(Fluid_GetState() == FLUID_PREPARE && Valve_GetStatus() == VALVE_OPEN);
  assert(Pump_GetStatus() == PUMP_OFF && gpio_write_count == 1u);
  assert(gpio_writes[0].pin == GPIO_PIN_6 && gpio_writes[0].level == GPIO_PIN_SET);
  expect("PUMP ON", "ERR: BUSY\r\n");
  advance_fluid(9u, "");
  assert(Pump_GetStatus() == PUMP_OFF);
  advance_fluid(1u, "PUMP_ON\r\n");
  assert(gpio_writes[1].pin == GPIO_PIN_0 && gpio_writes[1].level == GPIO_PIN_SET);
  expect("PUMP OFF", "");
  assert(Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_OPEN);
  assert(gpio_writes[2].pin == GPIO_PIN_0 && gpio_writes[2].level == GPIO_PIN_RESET);
  advance_fluid(14u, "");
  assert(Valve_GetStatus() == VALVE_OPEN);
  advance_fluid(1u, "PUMP_OFF\r\n");
  assert(gpio_writes[3].pin == GPIO_PIN_6 && gpio_writes[3].level == GPIO_PIN_RESET);
  puts("PASS legacy commands respect valve preparation and off-before-close timing");

  expect("DISARM", "DISARMED\r\n");
  tick_ms = UINT32_MAX - 5u;
  expect("ARM", "ARMED\r\n");
  expect("MCV1|PUMP|run-1|100", "MCV1|ACK|run-1\r\n");
  expect("MCV1|PUMP|run-1|100", "MCV1|ACK|run-1\r\n");
  expect("MCV1|PUMP|run-2|100", "MCV1|ERR|run-2|BUSY\r\n");
  advance_fluid(10u, "");
  assert(Pump_GetStatus() == PUMP_ON);
  advance_fluid(99u, "");
  assert(Pump_GetStatus() == PUMP_ON);
  advance_fluid(1u, "");
  assert(Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_OPEN);
  advance_fluid(15u, "MCV1|DONE|run-1\r\n");
  expect("MCV1|PUMP|run-1|100", "MCV1|DONE|run-1\r\n");
  assert(Fluid_GetState() == FLUID_IDLE);
  puts("PASS timeout across tick wrap, MCV1 ACK/DONE and duplicate ID behavior");

  expect("MCV1|PUMP|manual-stop|100", "MCV1|ACK|manual-stop\r\n");
  advance_fluid(10u, "");
  expect("MCV1|STOP", "MCV1|ACK|STOP\r\n");
  assert(Fluid_GetState() == FLUID_STOPPING && Pump_GetStatus() == PUMP_OFF);
  assert(Valve_GetStatus() == VALVE_OPEN && Safety_GetStatus().state == SAFETY_DISARMED);
  advance_fluid(14u, "");
  advance_fluid(1u, "MCV1|ERR|manual-stop|STOPPED\r\nMCV1|DONE|STOP\r\n");
  expect("ARM", "ARMED\r\n");
  puts("PASS MCV1 STOP disarms immediately and defers DONE until valve close");

  expect("MCV1|PUMP|fault-1|100", "MCV1|ACK|fault-1\r\n");
  advance_fluid(10u, "");
  fail_write_pin = GPIO_PIN_0;
  fail_write_level = GPIO_PIN_RESET;
  expect("MCV1|STOP", "MCV1|ERR|fault-1|INTERNAL\r\nMCV1|ERR|STOP|INTERNAL\r\n");
  before = gpio_write_count;
  assert(Devices_AllSafe() == DEVICES_SHUTDOWN_FAILED);
  status = Devices_GetStatus();
  assert(status.pump == PUMP_FAULT && status.shutdown.pump == PUMP_IO_ERROR);
  assert(status.valve == VALVE_OPEN && status.shutdown.valve_held_for_pump);
  assert(status.shutdown.valve == VALVE_BLOCKED);
  assert(gpio_write_count == before + 1u && gpio_writes[before].pin == GPIO_PIN_0);
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  fail_write_pin = 0u;
  expect("MCV1|STOP", "MCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\n");
  expect("CLEAR", "CLEARED\r\n");
  assert(Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_CLOSED);
  expect("ARM", "ARMED\r\n");
  assert(Fluid_GetState() == FLUID_IDLE && Pump_GetStatus() == PUMP_OFF);
  puts("PASS pump OFF failure holds the valve, rejects false DONE and requires recovery");

  expect("MCV1|PUMP|fault-2|100", "MCV1|ACK|fault-2\r\n");
  advance_fluid(10u, "");
  expect("PUMP OFF", "");
  fail_write_pin = GPIO_PIN_6;
  fail_write_level = GPIO_PIN_RESET;
  advance_fluid(15u, "ERR: FAULT\r\n");
  assert(Devices_AllSafe() == DEVICES_SHUTDOWN_FAILED);
  status = Devices_GetStatus();
  assert(status.shutdown.pump == PUMP_ALREADY && status.shutdown.valve == VALVE_IO_ERROR);
  assert(!status.shutdown.valve_held_for_pump);
  advance_fluid(0u, "MCV1|ERR|fault-2|INTERNAL\r\n");
  assert(Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_FAULT);
  fail_write_pin = 0u;
  expect("MCV1|STOP", "MCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\n");
  expect("CLEAR", "CLEARED\r\n");
  expect("ARM", "ARMED\r\n");
  puts("PASS valve close failure records a fault without PUMP_OFF or DONE");

  expect("MCV1|PUMP|fault-3|100", "MCV1|ACK|fault-3\r\n");
  advance_fluid(10u, "");
  before = gpio_write_count;
  Safety_ReportFault(SAFETY_FAULT_SENSOR);
  advance_fluid(0u, "MCV1|ERR|fault-3|INTERNAL\r\n");
  assert(gpio_writes[before].pin == GPIO_PIN_0 && gpio_writes[before].level == GPIO_PIN_RESET);
  assert(gpio_writes[before + 1u].pin == GPIO_PIN_6 && gpio_writes[before + 1u].level == GPIO_PIN_RESET);
  assert(Fluid_GetState() == FLUID_FAULT);
  assert(Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_CLOSED);
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  Safety_ResolveFault(SAFETY_FAULT_SENSOR);
  before = gpio_write_count;
  expect("CLEAR", "CLEARED\r\n");
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == 0u);
  expect("ARM", "ARMED\r\n");
  advance_fluid(2000u, "");
  assert(Fluid_GetState() == FLUID_IDLE && Pump_GetStatus() == PUMP_OFF && gpio_write_count == before);
  puts("PASS Safety fault shutdown and no action restart after CLEAR or ARM");

  expect("MCV1|PUMP|drift|100", "MCV1|ACK|drift\r\n");
  advance_fluid(10u, "");
  expect("PUMP OFF", "");
  GPIOB->ODR |= GPIO_PIN_0;
  fail_write_pin = GPIO_PIN_0;
  fail_write_level = GPIO_PIN_RESET;
  assert(Pump_GetStatus() == PUMP_FAULT);
  advance_fluid(1u, "ERR: FAULT\r\n");
  status = Devices_GetStatus();
  assert(status.fluid == FLUID_FAULT && status.shutdown.pump == PUMP_IO_ERROR);
  assert(status.shutdown.valve == VALVE_BLOCKED && status.shutdown.valve_held_for_pump);
  assert(status.valve == VALVE_OPEN);
  puts("PASS unexpected pump latch during residual wait requests shutdown and holds the open valve");
}
#endif

int main(int argc, char **argv)
{
  static const char *const burst[] = { "HELLO", "READXY", "MCV1|PING" };
  static const char *const overflow[] = { "PULSE 6", "READ", "MCV1|STOP" };
  static const char *const both_full[] = { "MCV1|PUMP|p-2|100", "STOP", "MCV1|STOP", "PULSEZ 1 UP" };
  unsigned x_falls, safe_before, critical_before;
  uint32_t previous_target;
  size_t generated_config_writes;
  mx_fixture();
  /* Seed the latches high while both pins are inputs to catch bad init order. */
  GPIOB->ODR |= GPIO_PIN_0 | GPIO_PIN_6;
  MX_GPIO_Init();
  assert((GPIOB->MODER & ((3u << 12u) | 3u)) == ((1u << 12u) | 1u));
  assert((GPIOB->OTYPER & (GPIO_PIN_0 | GPIO_PIN_6)) == 0u);
  assert((GPIOB->ODR & GPIO_PIN_0) == 0u);
  assert((GPIOB->ODR & GPIO_PIN_6) == 0u);
  assert((GPIOB->MODER & ((3u << 24u) | (3u << 14u) | (3u << 2u))) ==
         ((3u << 24u) | (3u << 14u) | (3u << 2u)));
  assert((GPIOA->MODER & ((3u << 8u) | (3u << 2u))) == ((3u << 8u) | (3u << 2u)));
  if (argc == 1) {
    puts("PASS generated PB0 startup preloads low before push-pull");
    puts("PASS generated PB6 startup preloads low before push-pull and reserved inputs stay analog");
  }
  gpio_write_count = 0u;
  generated_config_writes = gpio_config_count;
#if MCV_FLUID_COMMISSIONED
  assert(Pump_Start() == PUMP_NOT_INITIALIZED);
  assert(Valve_Open() == VALVE_NOT_INITIALIZED);
  assert(gpio_write_count == 0u);
  if (argc == 2 && strcmp(argv[1], "--fluid-init-fault") == 0) {
    GPIOB->OTYPER |= GPIO_PIN_0;
    App_Init();
    assert(Devices_GetStatus().pump_init == PUMP_IO_ERROR);
    assert((GPIOB->OTYPER & GPIO_PIN_0) != 0u);
    assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == 0u);
    assert(gpio_config_count == generated_config_writes);
    assert(Devices_GetStatus().valve_init == VALVE_OK);
    assert(Devices_GetStatus().shutdown.pump == PUMP_IO_ERROR);
    assert(Devices_GetStatus().shutdown.valve == VALVE_ALREADY);
    assert(!Devices_GetStatus().shutdown.valve_held_for_pump);
    assert(Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
    assert(Pump_Start() == PUMP_NOT_INITIALIZED);
    expect("PUMP ON", "ERR: FAULT\r\n");
    puts("PASS wrong GPIO mode rejects initialization without reconfiguration or a high output");
    return 0;
  }
  if (argc == 2 && strcmp(argv[1], "--fluid-off-write-fault") == 0) {
    GPIOB->ODR |= GPIO_PIN_0;
    fail_write_pin = GPIO_PIN_0;
    fail_write_level = GPIO_PIN_RESET;
    App_Init();
    assert(Devices_GetStatus().pump_init == PUMP_IO_ERROR);
    assert(Devices_GetStatus().valve_init == VALVE_OK);
    assert((GPIOB->ODR & GPIO_PIN_6) == 0u);
    assert(gpio_config_count == generated_config_writes);
    assert(Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
    assert(Pump_Start() == PUMP_NOT_INITIALIZED);
    expect("PUMP ON", "ERR: FAULT\r\n");
    puts("PASS initialization OFF readback failure blocks starts and preserves independent valve initialization");
    return 0;
  }
#endif
  if (argc == 2 && strcmp(argv[1], "--power") == 0) set_input(power_sense, true);
  App_Init();
  if (argc == 2 && strcmp(argv[1], "--boot") == 0) {
    test_boot_id();
    return 0;
  }
  fill_boot_id(argc == 2 && strcmp(argv[1], "--peer-next") == 0 ? 0x50607080u : 0x10203040u);
  if (argc == 2 && strcmp(argv[1], "--power") == 0) {
    test_power();
    return 0;
  }
  tick_ms += 100u;
  assert(Safety_MotorPower().present);
  if (argc == 2 && strcmp(argv[1], "--bounded-z") == 0) {
    test_bounded_z();
    return 0;
  }
  if (argc == 2 && strcmp(argv[1], "--arm-cycle") == 0) {
    test_arm_cycle();
    return 0;
  }
  assert(gpio_config_count == generated_config_writes);
#if MCV_FLUID_COMMISSIONED
  if (argc == 2 && strcmp(argv[1], "--fluid") == 0) {
    puts("PASS uninitialized pump and valve reject activation without a write");
    test_fluid_profile();
    return 0;
  }
#endif
  if (argc == 2 && (strcmp(argv[1], "--peer") == 0 || strcmp(argv[1], "--peer-next") == 0)) {
    wire_peer();
    return 0;
  }
  test_switched_output();
#if !MCV_FLUID_COMMISSIONED
  {
    size_t before = gpio_write_count;
    DevicesStatus_t status;
    assert(Devices_AllSafe() == DEVICES_OUTPUT_NOT_ENABLED);
    status = Devices_GetStatus();
    assert(status.shutdown.pump == PUMP_NOT_ENABLED && status.shutdown.valve == VALVE_NOT_ENABLED);
    assert(status.air_pump == DEVICE_FEATURE_NOT_ENABLED && status.fan == DEVICE_FEATURE_NOT_ENABLED);
    assert(status.buzzer == DEVICE_FEATURE_NOT_ENABLED);
    assert(gpio_write_count == before);
    puts("PASS production shutdown reports each disabled output without command writes");
  }
#endif
  expect("HELLO", "STEP_OK v0.3\r\n");
  expect("HELLO ", "ERR: BAD_CMD\r\n");
  puts("PASS HELLO and exact match");
  expect("MCV1|PING", "MCV1|PONG\r\n");
  expect("MCV1|STATUS", "MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=DISARMED|FAULTS=00000000|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000000\r\n");
  puts("PASS MCV1 PING and revised truthful STATUS");

  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  assert(Safety_MotorPower().present);
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  expect("ARM", "ARMED\r\n");
  assert(BoardIO_MotorPowerRaw());
  expect("MCV1|STATUS", "MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=AUTHORIZED|FAULTS=00000000|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000000\r\n");
  assert(Safety_MotorPower().present);
  expect("ARM", "ERR: ARM_REJECTED\r\n");
  puts("PASS stable PC3 is required but does not replace explicit ARM");

  expect("SPEED 0", "SPEED=10Hz OK\r\n");
  expect("SPEED 4294967295", "SPEED=20000Hz OK\r\n");
  expect("SPEED 500", "SPEED=500Hz OK\r\n");
  expect("SPEED 4294967296", "ERR: BAD_SPEED\r\n");
  puts("PASS SPEED clamping and unsigned overflow");
  expect("MOVEXY 1 FWD 2 REV", "STEP2_START X=1 FWD Y=2 REV\r\n");
  expect("READXY", "STEP2 X=0 BX=1 Y=0 BY=1\r\n");
  expect("PULSE 2", "ERR: BUSY\r\n");
  expect("PULSEZ 1", "ERR: BUSY\r\n");
  expect("PULSEZ 1 DOWN", "ERR: BUSY\r\n");
  assert(Safety_GetStatus().faults == 0u);
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  expect("READXY", "STEP2 X=1 BX=0 Y=1 BY=1\r\n");
  step_timer_irq(MOTION_Y);
  step_timer_irq(MOTION_Y);
  expect("READXY", "STEP2 X=1 BX=0 Y=2 BY=0\r\n");
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  expect("ARM", "ARMED\r\n");
  expect("MOVEXY 0 FWD 0 REV", "STEP2_START X=0 FWD Y=0 REV\r\n");
  expect("READXY", "STEP2 X=1 BX=0 Y=2 BY=0\r\n");
  puts("PASS MOVEXY, READXY, counts, zero and busy");
  expect(" PULSE\t2 REV ", "STEP_START N=2 REV\r\n");
  expect("PULSEZ 1 UP", "ERR: BUSY\r\n");
  expect("PULSEZ 1 DOWN", "ERR: BUSY\r\n");
  expect("READ", "STEP_SENT=0 BUSY=1\r\n");
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_X);
  expect("READ", "STEP_SENT=1 BUSY=1\r\n");
  expect("STOP", "STEP_STOPPED\r\n");
  expect("READ", "STEP_SENT=1 BUSY=0\r\n");
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  puts("PASS PULSE, READ and STOP with preserved completed counts");
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 0 UP", "ERR: N=0\r\n");
  expect("PULSEZ 20001 UP", "ERR: N>20000\r\n");
  expect("PULSEZ 2 REV", "ERR: BAD_PULSEZ\r\n");
  expect("PULSE -2", "ERR: BAD_PULSE\r\n");
  expect("MOVEXY 1 UP 1 FWD", "ERR: BAD_MOVEXY\r\n");
  expect("PULSE 1 FWD garbage", "ERR: BAD_CMD\r\n");
  expect("TO_UNKNOWN", "ERR: BAD_CMD\r\n");
  assert(Safety_GetStatus().state == SAFETY_AUTHORIZED && Safety_GetStatus().faults == 0u);
  puts("PASS bad arguments, range and malformed commands never latch");
  expect("MOVEXY 0 FWD 1 REV", "STEP2_START X=0 FWD Y=1 REV\r\n");
  expect("PULSE 1 FWD", "ERR: BUSY\r\n");
  expect("PULSEZ 1 UP", "ERR: BUSY\r\n");
  expect("PULSEZ 1 DOWN", "ERR: BUSY\r\n");
  assert(!Motion_IsBusy(MOTION_X) && Motion_IsBusy(MOTION_Y) && !Motion_IsBusy(MOTION_Z));
  step_timer_irq(MOTION_Y);
  step_timer_irq(MOTION_Y);
  puts("PASS X-only, Y-only and XY busy reject Z in both directions");
  expect("ARM", "ARMED\r\n");
  expect("PULSEZ 1 DOWN", "ERR: Z_LIMIT\r\n");
  assert(!Motion_IsBusy(MOTION_Z) && Safety_GetStatus().faults == 0u);
  expect("PULSEZ 2", "STEPZ_START N=2 UP\r\n");
  expect("READZ", "Z UP=0 DOWN=0 SENT=0 BUSY=1 POWER=1 LOSS=0\r\n");
  expect("PULSE 1", "ERR: BUSY\r\n");
  expect("MOVE 1", "ERR: BUSY\r\n");
  expect("MOVEXY 1 REV 2 FWD", "ERR: BUSY\r\n");
  expect("TO_NEEDLE", "ERR: BUSY\r\n");
  expect("TO_SCOPE", "ERR: BUSY\r\n");
  expect("PULSEZ 1 UP", "ERR: BUSY\r\n");
  assert(!Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y) && Motion_IsBusy(MOTION_Z));
  assert(snapshot(MOTION_Z).target_pulses == 2u && Safety_GetStatus().faults == 0u);
  puts("PASS Z busy blocks every XY entry point and a replacement Z move");
  step_timer_irq(MOTION_Z);
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  expect("READZ", "Z UP=1 DOWN=0 SENT=1 BUSY=0 POWER=1 LOSS=0\r\n");
  expect("ARM", "ERR: FAULT\r\n");
  expect("PULSE 1", "ERR: FAULT\r\n");
  expect("CLEAR", "ERR: CLEAR_REJECTED\r\n");
  expect("MCV1|STATUS", "MCV1|STATUS|ESTOP=UNKNOWN|PUMP=NOT_ENABLED|SAFETY=FAULT_LATCHED|FAULTS=00000001|VALVE=NOT_ENABLED|FLUID=IDLE|LAST=00000001\r\n");
  set_input(up_limit, false);
  x_falls = falling_edges[MOTION_X];
  expect("CLEAR", "CLEARED\r\n");
  step_timer_irq(MOTION_X);
  expect("PULSE 1", "ERR: ARM_REQUIRED\r\n");
  assert(falling_edges[MOTION_X] == x_falls && !Motion_IsBusy(MOTION_Z));
  puts("PASS PULSEZ, READZ, Z fault, CLEAR and no automatic resume");
  expect("ARM", "ARMED\r\n");
  expect("TO_NEEDLE", "STEP2_START X=0 FWD Y=7680 FWD\r\n");
  expect("MCV1|STOP", "MCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\n");
  assert(!Motion_IsBusy(MOTION_Y) && Safety_GetStatus().state == SAFETY_DISARMED);
  expect("ARM", "ARMED\r\n");
  expect("TO_SCOPE", "STEP2_START X=0 FWD Y=7680 REV\r\n");
  expect(NULL, "ERR: LINE_TOO_LONG\r\n");
  assert(!Motion_IsBusy(MOTION_Y) && Safety_GetStatus().state == SAFETY_DISARMED);
  puts("PASS offset commands, MCV1 STOP and overlong-line stop");
  safe_before = devices_safe_calls;
  expect("MCV1|PUMP|sample_1|99", "MCV1|ERR|sample_1|BAD_DURATION\r\n");
  expect("MCV1|PUMP|sample_1|2001", "MCV1|ERR|sample_1|BAD_DURATION\r\n");
  expect("MCV1|PUMP|bad id|100", "MCV1|ERR|SYSTEM|BAD_FORMAT\r\n");
  expect("MCV1|PUMP|sample_1|100|", "MCV1|ERR|SYSTEM|BAD_FORMAT\r\n");
  expect("MCV1|PUMP|sample_1|100", "MCV1|ERR|sample_1|NOT_ENABLED\r\n");
  expect("MCV1|PUMP|sample_1|2000", "MCV1|ERR|sample_1|NOT_ENABLED\r\n");
  expect("PUMP ON", "ERR: NOT_ENABLED\r\n");
  assert(devices_safe_calls == safe_before);
  expect("PUMP OFF", "ERR: NOT_ENABLED\r\n");
  assert(devices_safe_calls == safe_before && gpio_write_count == 0u);
  assert((GPIOB->ODR & (GPIO_PIN_0 | GPIO_PIN_6)) == 0u);
  puts("PASS pump validation, real disabled device hook and no success ACK");
  batch(burst, 3u, "STEP_OK v0.3\r\nSTEP2 X=1 BX=0 Y=0 BY=0\r\nMCV1|PONG\r\n");
  puts("PASS multiple complete lines in a single RX callback batch");
  expect("ARM", "ARMED\r\n");
  previous_target = snapshot(MOTION_X).target_pulses;
  critical_before = critical_frames;
  full_normal = true;
  batch(overflow, 3u, "MCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\n");
  assert(critical_frames == critical_before + 1u && !Motion_IsBusy(MOTION_X));
  assert(snapshot(MOTION_X).target_pulses == previous_target);
  full_normal = false;
  batch(NULL, 0u, "ERR: TX_BUSY\r\n");
  expect("MCV1|TXSTAT", "MCV1|TXSTAT|REJECTED=2|NORMAL_FULL=2|CRITICAL_FULL=0|DROPPED=1\r\n");
  puts("PASS normal backpressure rejects the first action, reports TX_BUSY and prioritizes STOP");

  expect("ARM", "ARMED\r\n");
  expect("PULSE 2", "STEP_START N=2 FWD\r\n");
  step_timer_irq(MOTION_X);
  x_falls = falling_edges[MOTION_X];
  full_normal = true;
  full_critical = true;
  batch(both_full, 4u, "");
  idle_axis(MOTION_X);
  assert(falling_edges[MOTION_X] == x_falls && !Motion_IsBusy(MOTION_Z));
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  full_normal = false;
  batch(NULL, 0u, "MCV1|ERR|p-2|TX_BUSY\r\n");
  expect("ARM", "");
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  full_critical = false;
  batch(NULL, 0u, "STEP_STOPPED\r\nERR: TX_BUSY\r\n");
  expect("MCV1|TXSTAT", "MCV1|TXSTAT|REJECTED=5|NORMAL_FULL=4|CRITICAL_FULL=2|DROPPED=3\r\n");
  puts("PASS both queues full: STOP still acts, retained replies are never overwritten and losses are counted");
  return 0;
}
