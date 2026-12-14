/*
 * Tests Stage 3.1 BSP, axis and manager against GPIO/TIM register substitutes.
 * This model does not measure timing, ISR preemption latency or motor motion.
 */
#include "app.h"
#include "board_config.h"
#include "board_io.h"
#include "board_pins.h"
#include "devices.h"
#include "encoder.h"
#include "motion.h"
#include "motion_config.h"
#include "safety.h"
#include "stepper_axis.h"
#include "tim.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

GPIO_TypeDef gpio_a, gpio_b, gpio_c, gpio_f, gpio_h;
RNG_TypeDef rng_model;
static TIM_TypeDef registers[MOTION_AXIS_COUNT];
TIM_HandleTypeDef htim3 = { &registers[MOTION_X] };
TIM_HandleTypeDef htim4 = { &registers[MOTION_Y] };
TIM_HandleTypeDef htim5 = { &registers[MOTION_Z] };
static TIM_HandleTypeDef *const timers[MOTION_AXIS_COUNT] = { &htim3, &htim4, &htim5 };
static const BoardPin_t pulses[MOTION_AXIS_COUNT] = { BOARD_X_PULSE, BOARD_Y_PULSE, BOARD_Z_PULSE };
static const BoardPin_t directions[MOTION_AXIS_COUNT] = {
  BOARD_X_DIRECTION, BOARD_Y_DIRECTION, BOARD_Z_DIRECTION
};
static const BoardPin_t up_limit = BOARD_Z_LIMIT_UP, down_limit = BOARD_Z_LIMIT_DOWN;
static const BoardPin_t reserved = BOARD_PIN(GPIO_RESERVED), power_sense = BOARD_MOTOR_POWER;
static bool pending[MOTION_AXIS_COUNT];
static uint32_t primask;
static unsigned falling_edges[MOTION_AXIS_COUNT];
static unsigned uart_init, uart_service;
static unsigned devices_safe_calls;
static uint32_t tick_ms;
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
static uint16_t fail_write_pin;
static GPIO_PinState fail_write_level;
static struct { uint16_t pin; GPIO_PinState level; } gpio_writes[256];
static size_t gpio_write_count;
static size_t gpio_config_count;

void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState level)
{
  assert(gpio_write_count < sizeof(gpio_writes) / sizeof(gpio_writes[0]));
  gpio_writes[gpio_write_count].pin = pin;
  gpio_writes[gpio_write_count++].level = level;
  if (port == GPIOB && pin == fail_write_pin && level == fail_write_level) return;
  if (level == GPIO_PIN_SET) port->ODR |= pin;
  else port->ODR &= ~(uint32_t)pin;
}

void HAL_GPIO_Init(GPIO_TypeDef *port, GPIO_InitTypeDef *mode)
{
  unsigned i;
  ++gpio_config_count;
  if (port == GPIOB && (mode->Pin & (WATER_PUMP_MOS_Pin | VALVE_MOS_Pin)) != 0u) {
    assert(mode->Mode == GPIO_MODE_OUTPUT_PP && mode->Pull == GPIO_NOPULL);
    assert((port->ODR & mode->Pin) == 0u);
  }
  for (i = 0u; i < 16u; ++i) {
    uint32_t bit = 1u << i;
    if ((mode->Pin & bit) != 0u) {
      unsigned shift = 2u * i;
      port->MODER = (port->MODER & ~(3u << shift)) | ((mode->Mode & 3u) << shift);
      port->PUPDR = (port->PUPDR & ~(3u << shift)) | (mode->Pull << shift);
      if (mode->Mode == GPIO_MODE_OUTPUT_OD) port->OTYPER |= bit;
      else if (mode->Mode == GPIO_MODE_OUTPUT_PP) port->OTYPER &= ~bit;
    }
  }
}
#else
DevicesResult_t Devices_Init(void) { return DEVICES_OUTPUT_NOT_ENABLED; }
void Devices_Service(uint32_t now_ms) { (void)now_ms; }
void Devices_ClearFluidFault(void) {}
#endif

void UartApp_Init(void) { ++uart_init; }
void UartApp_Service(void) { ++uart_service; }
uint32_t __get_PRIMASK(void) { return primask; }
void __set_PRIMASK(uint32_t mask) { primask = mask; }
void __disable_irq(void) { primask = 1u; }
void __DMB(void) {}
void HAL_NVIC_ClearPendingIRQ(IRQn_Type irq) { pending[irq] = false; }
uint32_t HAL_GetTick(void) { return tick_ms; }
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
extern DevicesResult_t __real_Devices_AllSafe(void);
DevicesResult_t __wrap_Devices_AllSafe(void)
#else
DevicesResult_t Devices_AllSafe(void)
#endif
{
  assert(primask == 0u);
  ++devices_safe_calls;
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
  return __real_Devices_AllSafe();
#else
  return DEVICES_OUTPUT_NOT_ENABLED;
#endif
}

static void sync_pin(GPIO_TypeDef *port)
{
  port->ODR = (port->ODR | (port->BSRR & 0xFFFFu)) & ~(port->BSRR >> 16u);
  port->BSRR = 0u;
}

static void sync_outputs(void)
{
  unsigned i;
  bool high_before[MOTION_AXIS_COUNT];
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    high_before[i] = (pulses[i].port->ODR & pulses[i].pin) != 0u;
  }
  sync_pin(GPIOA);
  sync_pin(GPIOB);
  sync_pin(GPIOC);
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    if (high_before[i] && (pulses[i].port->ODR & pulses[i].pin) == 0u) {
      ++falling_edges[i];
    }
  }
}

static bool output_high(BoardPin_t pin)
{
  sync_outputs();
  return (pin.port->ODR & pin.pin) != 0u;
}

static void set_input(BoardPin_t pin, bool high)
{
  if (high) {
    pin.port->IDR |= pin.pin;
  } else {
    pin.port->IDR &= ~(uint32_t)pin.pin;
  }
}

static void mx_fixture(void)
{
  unsigned i;
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    registers[i].PSC = 83;
    registers[i].ARR = 999;
    pulses[i].port->OTYPER |= pulses[i].pin;
    directions[i].port->OTYPER |= directions[i].pin;
    pulses[i].port->ODR |= pulses[i].pin;
    directions[i].port->ODR |= directions[i].pin;
  }
  GPIOB->PUPDR = (GPIO_PULLDOWN << 20u) | (GPIO_PULLDOWN << 22u);
  GPIOB->MODER = 3u << 24u;
  GPIOC->PUPDR = GPIO_PULLUP << 6u;
  set_input(power_sense, false);
}

static void step_timer_irq(MotionAxis_t axis)
{
  TIM_TypeDef *tim = &registers[axis];
  if ((tim->CR1 & TIM_CR1_CEN) != 0u) {
    tim->CNT = 0u;
    tim->SR |= TIM_FLAG_UPDATE;
    pending[axis] = true;
  }
  if (!primask && pending[axis]) {
    pending[axis] = false;
    if ((tim->DIER & TIM_DIER_UIE) != 0u && (tim->SR & TIM_FLAG_UPDATE) != 0u) {
      tim->SR &= ~TIM_FLAG_UPDATE;
      HAL_TIM_PeriodElapsedCallback(timers[axis]);
    }
  }
  sync_outputs();
}

static void advance_timer_ticks(MotionAxis_t axis, unsigned ticks)
{
  TIM_TypeDef *tim = &registers[axis];
  while (ticks != 0u && (tim->CR1 & TIM_CR1_CEN) != 0u) {
    --ticks;
    if (tim->CNT == tim->ARR) {
      step_timer_irq(axis);
    } else {
      ++tim->CNT;
    }
  }
}

static MotionStatus_t snapshot(MotionAxis_t axis)
{
  MotionStatus_t status;
  assert(Motion_GetStatus(axis, &status));
  return status;
}

static void idle_axis(MotionAxis_t axis)
{
  const TIM_TypeDef *tim = &registers[axis];
  assert(!Motion_IsBusy(axis));
  assert((tim->CR1 & TIM_CR1_CEN) == 0u);
  assert((tim->DIER & TIM_DIER_UIE) == 0u);
  assert((tim->SR & TIM_FLAG_UPDATE) == 0u && !pending[axis]);
  assert(output_high(pulses[axis]));
}

static void test_init(void)
{
  MotionStatus_t status;
  unsigned i;
  assert(Motion_StartAxis(MOTION_X, 1, MOTION_FWD) == MOTION_NOT_INITIALIZED);
  assert(Motion_StartXY(1, MOTION_FWD, 1, MOTION_REV) == MOTION_NOT_INITIALIZED);
  assert(Motion_SetSpeed(500) == MOTION_NOT_INITIALIZED);
  assert(!Motion_GetStatus(MOTION_X, &status));
  App_Init();
  tick_ms += 100u;
  App_Service();
  assert(uart_init == 1u && uart_service == 1u);
  assert(Motion_Init() == MOTION_OK);
  assert(devices_safe_calls == 1u);
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_SAFETY_BLOCKED);
  assert(Motion_StartXY(1u, MOTION_FWD, 1u, MOTION_REV) == MOTION_SAFETY_BLOCKED);
  assert(Safety_AuthorizeMotion());
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    idle_axis((MotionAxis_t)i);
    status = snapshot((MotionAxis_t)i);
    assert(status.phase == STEP_PHASE_IDLE && status.frequency_hz == 500u);
    assert(status.auto_reload == 999u && status.stop_reason == MOTION_STOP_NONE);
  }
  puts("PASS initialization, UART service hook, all axes idle");
}

static void test_one_axis_and_phases(void)
{
  MotionStatus_t status;
  registers[MOTION_X].CNT = 10u;
  registers[MOTION_X].SR = TIM_FLAG_UPDATE;
  pending[MOTION_X] = true;
  assert(Motion_StartAxis(MOTION_X, 2u, MOTION_FWD) == MOTION_OK);
  assert(registers[MOTION_X].CNT == 0u && registers[MOTION_X].EGR == TIM_EGR_UG);
  assert(!pending[MOTION_X] && registers[MOTION_X].SR == 0u);
  assert(Motion_IsBusy(MOTION_X));
  assert(!output_high(directions[MOTION_X]));
  assert(output_high(pulses[MOTION_X]));
  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_REV) == MOTION_BUSY);
  assert(!output_high(directions[MOTION_X]));
  HAL_TIM_PeriodElapsedCallback(0);
  assert(snapshot(MOTION_X).phase == STEP_PHASE_IDLE);
  puts("PASS single-axis start and no overwrite of a busy axis");

  step_timer_irq(MOTION_X);
  status = snapshot(MOTION_X);
  assert(!output_high(pulses[MOTION_X]));
  assert(status.phase == STEP_PHASE_LOW && status.completed_pulses == 0u);
  step_timer_irq(MOTION_X);
  status = snapshot(MOTION_X);
  assert(output_high(pulses[MOTION_X]));
  assert(status.phase == STEP_PHASE_IDLE && status.completed_pulses == 1u);
  puts("PASS active-low phase transitions and count only at pulse end");

  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_X);
  idle_axis(MOTION_X);
  assert(snapshot(MOTION_X).completed_pulses == 2u);
  assert(snapshot(MOTION_X).stop_reason == MOTION_STOP_TARGET);
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  puts("PASS exact target count and timer disarm");
}

static void test_frequency_change(void)
{
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_X, 4u, MOTION_REV) == MOTION_OK);
  assert(output_high(directions[MOTION_X]));
  step_timer_irq(MOTION_X);
  registers[MOTION_X].CNT = 950u;
  assert(Motion_SetSpeed(2500u) == MOTION_OK);
  assert(Motion_SetSpeed(2000u) == MOTION_OK);
  assert(registers[MOTION_X].ARR == 999u && registers[MOTION_X].CNT == 950u);
  assert(snapshot(MOTION_X).frequency_hz == 500u && registers[MOTION_Y].ARR == 249u);
  step_timer_irq(MOTION_X);
  assert(snapshot(MOTION_X).completed_pulses == 1u);
  assert(snapshot(MOTION_X).frequency_hz == 2000u && registers[MOTION_X].ARR == 249u);
  assert(registers[MOTION_X].CNT == 0u && Motion_IsBusy(MOTION_X));
  assert(Motion_SetSpeed(20001u) == MOTION_INVALID_ARGUMENT);
  assert(registers[MOTION_Y].ARR == 249u);
  Motion_StopAxis(MOTION_X);
  puts("PASS in-motion frequency change at next complete pulse and latest request wins");
}

static void test_xy_and_stop(void)
{
  unsigned falls;
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_Y, 2u, MOTION_REV) == MOTION_OK);
  assert(!output_high(directions[MOTION_Y]));
  assert(Motion_StartXY(1u, MOTION_FWD, 2u, MOTION_FWD) == MOTION_BUSY);
  assert(!Motion_IsBusy(MOTION_X) && Motion_IsBusy(MOTION_Y));
  Motion_StopAxis(MOTION_Y);
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartXY(1u, MOTION_FWD, 3u, MOTION_REV) == MOTION_OK);
  assert(Motion_IsBusy(MOTION_X) && Motion_IsBusy(MOTION_Y));
  assert(registers[MOTION_X].CNT == 0u && registers[MOTION_Y].CNT == 0u);
  assert(!output_high(directions[MOTION_X]) && !output_high(directions[MOTION_Y]));
  assert(output_high(pulses[MOTION_X]) && output_high(pulses[MOTION_Y]));
  puts("PASS XY joint start and atomic preflight");

  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  idle_axis(MOTION_X);
  assert(Motion_IsBusy(MOTION_Y) && snapshot(MOTION_Y).completed_pulses == 1u);
  assert(Safety_GetStatus().state == SAFETY_EXECUTING);
  puts("PASS shorter axis finishes while the other remains active");

  step_timer_irq(MOTION_Y);
  assert(!output_high(pulses[MOTION_Y]));
  falls = falling_edges[MOTION_Y];
  pending[MOTION_Y] = true;
  registers[MOTION_Y].SR = TIM_FLAG_UPDATE;
  Motion_StopAll();
  idle_axis(MOTION_Y);
  step_timer_irq(MOTION_Y);
  HAL_TIM_PeriodElapsedCallback(&htim4);
  assert(snapshot(MOTION_Y).stop_reason == MOTION_STOP_REQUEST);
  assert(snapshot(MOTION_Y).completed_pulses == 1u);
  assert(falling_edges[MOTION_Y] == falls);
  puts("PASS STOP during LOW releases partial pulse, clears pending event, no extra pulses");

  assert(Safety_AuthorizeMotion());
  assert(Motion_StartXY(0u, MOTION_REV, 2u, MOTION_FWD) == MOTION_OK);
  assert(output_high(directions[MOTION_Y]));
  assert(!Motion_IsBusy(MOTION_X) && Motion_IsBusy(MOTION_Y));
  assert(snapshot(MOTION_X).completed_pulses == 1u);
  Motion_StopAll();
  puts("PASS XY preserves a skipped zero-count axis");
}

static void clear_and_arm(void)
{
  App_Service();
  assert(Safety_ConfirmFaults());
  assert(Safety_ClearFaults());
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  assert(Safety_AuthorizeMotion());
}

static void test_z_limits(void)
{
  MotionLimits_t limits;
  unsigned falls;
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_Z, 3u, MOTION_UP) == MOTION_OK);
  assert(output_high(directions[MOTION_Z]));
  step_timer_irq(MOTION_Z);
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).completed_pulses == 1u);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  assert(Safety_GetStatus().faults == SAFETY_FAULT_Z_LIMIT_UP);
  assert(Safety_CheckClear() & SAFETY_CLEAR_ACTIVE_FAULT);
  assert(!Safety_ConfirmFaults());
  puts("PASS Z UP same-direction limit completes LOW before stopping");

  set_input(up_limit, false);
  clear_and_arm();
  set_input(up_limit, true);
  assert(Motion_StartAxis(MOTION_Z, 2u, MOTION_UP) == MOTION_LIMIT_TRIGGERED);
  assert(!Motion_IsBusy(MOTION_Z) && snapshot(MOTION_Z).completed_pulses == 1u);
  set_input(up_limit, false);
  clear_and_arm();
  set_input(up_limit, true);
  assert(Motion_StartBoundedDown(1u, 1u, 0u, 1u) == MOTION_LIMIT_UNAVAILABLE);
  assert(Safety_GetStatus().faults == 0u);
  assert(Motion_StartAxis(MOTION_Z, 2u, MOTION_DOWN) == MOTION_OK);
  assert(!output_high(directions[MOTION_Z]));
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  assert(Motion_IsBusy(MOTION_Z));
  assert(snapshot(MOTION_Z).completed_pulses == 1u);
  set_input(down_limit, true);
  falls = falling_edges[MOTION_Z];
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  assert(snapshot(MOTION_Z).completed_pulses == 1u && falling_edges[MOTION_Z] == falls);
  puts("PASS Z DOWN limit blocks the next falling edge");
  assert(Safety_GetStatus().faults == SAFETY_FAULT_Z_LIMIT_DOWN);
  limits = Motion_GetLimits();
  assert(limits.z_up && limits.z_down);
  set_input(up_limit, false);
  limits = Motion_GetLimits();
  assert(!limits.z_up && limits.z_down);
  set_input(down_limit, false);
  clear_and_arm();
  set_input(down_limit, true);
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_DOWN) == MOTION_LIMIT_TRIGGERED);
  set_input(down_limit, false);
  clear_and_arm();
  puts("PASS both active limits reject matching starts and remain independently readable");

  set_input(down_limit, true);
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_UP) == MOTION_OK);
  step_timer_irq(MOTION_Z);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_TARGET);
  assert(snapshot(MOTION_Z).completed_pulses == 1u);
  set_input(down_limit, false);
  puts("PASS opposite-direction endstop does not block motion");
}

static void test_bounds_and_arm(void)
{
  unsigned i;
  StepperTiming_t timing = {0};
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_X, 0u, MOTION_FWD) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartAxis(MOTION_X, 20001u, MOTION_FWD) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_UP) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_FWD) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartAxis((MotionAxis_t)-1, 1u, MOTION_FWD) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartXY(0u, MOTION_FWD, 0u, MOTION_REV) == MOTION_INVALID_ARGUMENT);
  assert(Motion_StartXY(1u, MOTION_FWD, 20001u, MOTION_REV) == MOTION_INVALID_ARGUMENT);
  assert(!Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y));
  assert(Safety_GetStatus().faults == 0u && Safety_GetStatus().state == SAFETY_AUTHORIZED);
  puts("PASS invalid axis, direction and pulse count boundaries");

  assert(!StepperAxis_MakeTiming(9u, &timing));
  assert(!StepperAxis_MakeTiming(20001u, &timing));
  assert(!StepperAxis_MakeTiming(UINT32_MAX, &timing));
  assert(!StepperAxis_MakeTiming(500u, 0));
  assert(Motion_SetSpeed(10u) == MOTION_OK);
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    assert(registers[i].ARR == 49999u);
  }
  assert(Motion_SetSpeed(20000u) == MOTION_OK);
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    assert(registers[i].ARR == 24u);
  }
  puts("PASS 10..20000 Hz boundaries and ARR extrema 49999/24");

  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_OK);
  assert(!output_high(directions[MOTION_X]));
  advance_timer_ticks(MOTION_X, 24u);
  assert(output_high(pulses[MOTION_X]));
  advance_timer_ticks(MOTION_X, 1u);
  assert(!output_high(pulses[MOTION_X]));
  advance_timer_ticks(MOTION_X, 25u);
  idle_axis(MOTION_X);
  assert(snapshot(MOTION_X).completed_pulses == 1u);
  puts("PASS DIR precedes first PUL edge by a full 25-tick half-period in the model");

  set_input(power_sense, true);
  assert(!BoardIO_MotorPowerRaw() && !Safety_MotorPower().present);
  set_input(power_sense, false);
  assert(BoardIO_MotorPowerRaw() && !Safety_MotorPower().present);
  tick_ms += 100u;
  assert(Safety_MotorPower().present && Safety_GetStatus().state == SAFETY_DISARMED);
  puts("PASS PC3 active-low power recovery alone never authorizes motion");
}

static void test_diagnostics(void)
{
  uint32_t t = UINT32_MAX - 9u;
  SafetyZLimitStatus_t before;
  set_input(up_limit, false);
  SafetyInputs_Service(t - 20u);
  SafetyInputs_Service(t);
  before = SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP);
  assert(before.installation == SAFETY_SENSOR_PRESENT && before.raw_valid);
  assert(before.debounced_state == LIMIT_INPUT_RELEASED);

  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_Z, 2u, MOTION_UP) == MOTION_OK);
  step_timer_irq(MOTION_Z);
  set_input(up_limit, true);
  SafetyInputs_Service(t);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).completed_pulses == 1u);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).raw_motion_stops == before.raw_motion_stops + 1u);
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).debounced_state == LIMIT_INPUT_RELEASED);
  SafetyInputs_Service(t + 19u);
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).debounced_state == LIMIT_INPUT_RELEASED);
  SafetyInputs_Service(t + 20u);
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).debounced_state == LIMIT_INPUT_TRIGGERED);
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).debounced_triggers == before.debounced_triggers + 1u);
  set_input(up_limit, false);
  clear_and_arm();
  puts("PASS raw Z stop independent of diagnostic debounce, event count and tick wrap");
}

static void test_safety_latch(void)
{
  unsigned prev_safe_calls = devices_safe_calls;
  unsigned y_falls;
  unsigned i;
  GPIO_TypeDef *const ports[] = { GPIOA, GPIOB, GPIOC, GPIOF };
  GPIO_TypeDef saved_gpio[sizeof(ports) / sizeof(ports[0])];
  assert(Motion_StartXY(3u, MOTION_FWD, 3u, MOTION_REV) == MOTION_OK);
  assert(Motion_StartAxis(MOTION_Z, 3u, MOTION_UP) == MOTION_BUSY);
  step_timer_irq(MOTION_X);
  step_timer_irq(MOTION_Y);
  y_falls = falling_edges[MOTION_Y];
  Safety_ReportFault(SAFETY_FAULT_DRIVER_ALARM | SAFETY_FAULT_COMMUNICATION);
  assert(Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
  assert(Safety_GetStatus().faults == (SAFETY_FAULT_DRIVER_ALARM | SAFETY_FAULT_COMMUNICATION));
  assert((Safety_CheckClear() & (SAFETY_CLEAR_ACTIVE_FAULT | SAFETY_CLEAR_MOTION_BUSY |
                                 SAFETY_CLEAR_SAFE_ACTIONS_PENDING)) ==
         (SAFETY_CLEAR_ACTIVE_FAULT | SAFETY_CLEAR_MOTION_BUSY | SAFETY_CLEAR_SAFE_ACTIONS_PENDING));
  step_timer_irq(MOTION_X);
  idle_axis(MOTION_X);
  assert(snapshot(MOTION_X).completed_pulses == 0u);
  assert(snapshot(MOTION_X).stop_reason == MOTION_STOP_SAFETY_FAULT);
  step_timer_irq(MOTION_Y);
  assert(falling_edges[MOTION_Y] == y_falls);
  assert(snapshot(MOTION_Y).stop_reason == MOTION_STOP_SAFETY_FAULT);
  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_SAFETY_BLOCKED);
  assert(Motion_StartXY(1u, MOTION_FWD, 1u, MOTION_REV) == MOTION_SAFETY_BLOCKED);
  assert(!Safety_AuthorizeMotion() && !Safety_ClearFaults());
  puts("PASS software fault latches, rejects new requests and stops active pulses");

  App_Service();
  idle_axis(MOTION_Y);
  idle_axis(MOTION_Z);
  assert(devices_safe_calls == prev_safe_calls + 1u);
  Safety_Init(true);
  App_Service();
  assert(devices_safe_calls == prev_safe_calls + 1u);
  assert(Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
  Safety_ResolveFault(SAFETY_FAULT_DRIVER_ALARM);
  assert(Safety_GetStatus().active_faults == SAFETY_FAULT_COMMUNICATION);
  assert(!Safety_ConfirmFaults() && !Safety_ClearFaults());
  puts("PASS deferred shutdown runs once and unresolved software causes block CLEAR");

  Safety_ResolveFault(SAFETY_FAULT_COMMUNICATION);
  assert(!Safety_ClearFaults());
  assert(Safety_ConfirmFaults());
  Safety_ReportFault(SAFETY_FAULT_SENSOR | SAFETY_FAULT_MOTION);
  Safety_ResolveFault(SAFETY_FAULT_SENSOR | SAFETY_FAULT_MOTION);
  App_Service();
  assert(!Safety_ClearFaults() && !Safety_GetStatus().confirmed);
  assert(Safety_ConfirmFaults());
  assert(Safety_CheckClear() == 0u);
  for (i = 0; i < sizeof(ports) / sizeof(ports[0]); ++i) {
    saved_gpio[i] = *ports[i];
  }
  prev_safe_calls = devices_safe_calls;
  assert(Safety_ClearFaults());
  assert(!Safety_ClearFaults());
  for (i = 0; i < sizeof(ports) / sizeof(ports[0]); ++i) {
    assert(memcmp(&saved_gpio[i], ports[i], sizeof(saved_gpio[i])) == 0);
  }
  assert(devices_safe_calls == prev_safe_calls);
  puts("PASS CLEAR requires fresh confirmation and does not write GPIO or invoke device hooks");

  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  assert(Safety_GetStatus().faults == 0u);
  App_Service();
  step_timer_irq(MOTION_Y);
  idle_axis(MOTION_Y);
  assert(falling_edges[MOTION_Y] == y_falls);
  assert(Motion_StartAxis(MOTION_Y, 1u, MOTION_FWD) == MOTION_SAFETY_BLOCKED);
  puts("PASS CLEAR leaves actions stopped and requires a separate ARM");
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_Y, 1u, MOTION_FWD) == MOTION_OK);
  step_timer_irq(MOTION_Y);
  step_timer_irq(MOTION_Y);
  idle_axis(MOTION_Y);
  assert(snapshot(MOTION_Y).completed_pulses == 1u);
  puts("PASS explicit ARM allows a fresh action only");
}

static void test_site_limits(void)
{
  SafetyZLimitStatus_t lower;
  App_Init();
  tick_ms += 100u;
  assert(Safety_AuthorizeMotion());
  assert(SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_UP).installation == SAFETY_SENSOR_PRESENT);
  lower = SafetyInputs_GetZLimitStatus(SAFETY_Z_LIMIT_DOWN);
  assert(lower.installation == SAFETY_SENSOR_ABSENT);
  assert(lower.raw_valid && !lower.raw_high && lower.debounced_state == LIMIT_INPUT_UNKNOWN);
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_DOWN) == MOTION_LIMIT_UNAVAILABLE);
  set_input(down_limit, true);
  assert(Motion_StartAxis(MOTION_Z, 1u, MOTION_DOWN) == MOTION_LIMIT_UNAVAILABLE);
  assert(Motion_StartAxis(MOTION_Z, 2u, MOTION_UP) == MOTION_OK);
  step_timer_irq(MOTION_Z);
  set_input(up_limit, true);
  step_timer_irq(MOTION_Z);
  idle_axis(MOTION_Z);
  assert(snapshot(MOTION_Z).stop_reason == MOTION_STOP_LIMIT);
  assert(snapshot(MOTION_Z).completed_pulses == 1u);
  puts("PASS site profile marks lower Z limit absent and forbids DOWN independently of its raw level");
}

static void test_reserved_pin(void)
{
  unsigned safe_calls;
  set_input(reserved, true);
  App_Init();
  tick_ms += 100u;
  assert(Safety_GetStatus().state == SAFETY_DISARMED);
  assert(Safety_AuthorizeMotion());
  safe_calls = devices_safe_calls;
  assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_OK);
  step_timer_irq(MOTION_X);
  set_input(reserved, false);
  App_Service();
  set_input(reserved, true);
  step_timer_irq(MOTION_X);
  assert(snapshot(MOTION_X).completed_pulses == 1u);
  assert(Safety_GetStatus().state == SAFETY_DISARMED && Safety_GetStatus().faults == 0u);
  assert(devices_safe_calls == safe_calls);
  Safety_ReportFault(SAFETY_FAULT_INVALID_ACTION);
  App_Service();
  assert(Safety_ConfirmFaults());
  assert(Safety_CheckClear() == 0u);
  set_input(reserved, false);
  assert(Safety_CheckClear() == 0u && Safety_ClearFaults());
  puts("PASS reserved PB12 is independent of initialization, pulses, faults and CLEAR");
}

static void test_three_axes_and_encoder(void)
{
  unsigned i;
  int32_t count = 71;
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartXY(20000u, MOTION_FWD, 20000u, MOTION_REV) == MOTION_OK);
  assert(Motion_StartAxis(MOTION_Z, 20000u, MOTION_UP) == MOTION_BUSY);
  for (i = 0; i < 40000u; ++i) {
    step_timer_irq(MOTION_X);
    step_timer_irq(MOTION_Y);
  }
  assert(Safety_AuthorizeMotion());
  assert(Motion_StartAxis(MOTION_Z, 20000u, MOTION_UP) == MOTION_OK);
  for (i = 0; i < 40000u; ++i) step_timer_irq(MOTION_Z);
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    idle_axis((MotionAxis_t)i);
    assert(snapshot((MotionAxis_t)i).completed_pulses == 20000u);
  }
  puts("PASS XY and Z in separate transactions each complete the 20000-pulse limit");

  assert(!Encoder_GetCount(MOTION_X, &count) && count == 71);
  assert(!Encoder_Reset(MOTION_X));
  __disable_irq();
  assert(Motion_SetSpeed(500u) == MOTION_OK && __get_PRIMASK() == 1u);
  __set_PRIMASK(0u);
  puts("PASS encoder unavailable and saved interrupt mask restored");
}

int main(int argc, char *argv[])
{
  mx_fixture();
  if (argc == 2) {
    if (strcmp(argv[1], "--bad-hardware") == 0) {
      registers[MOTION_Y].PSC = 0u;
      App_Init();
      assert(Motion_Init() == MOTION_HARDWARE_ERROR);
      assert(Safety_GetStatus().faults == SAFETY_FAULT_MOTION_INIT);
      assert(!Safety_AuthorizeMotion() && devices_safe_calls == 1u);
      assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_HARDWARE_ERROR);
      assert(Motion_StartXY(1u, MOTION_FWD, 1u, MOTION_REV) == MOTION_HARDWARE_ERROR);
      assert(Motion_SetSpeed(500u) == MOTION_HARDWARE_ERROR);
      assert(!Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y));
      assert(!Safety_ConfirmFaults() && !Safety_ClearFaults());
      puts("PASS motion initialization mismatch rejects all motion APIs");
    } else if (strcmp(argv[1], "--bad-input") == 0) {
      GPIOB->PUPDR &= ~(3u << 22u);
      App_Init();
      assert(Safety_GetStatus().faults == SAFETY_FAULT_INPUT_CONFIG);
      assert(Motion_StartAxis(MOTION_X, 1u, MOTION_FWD) == MOTION_SAFETY_BLOCKED);
      assert(!Safety_AuthorizeMotion() && devices_safe_calls == 1u);
      assert((Safety_CheckClear() & SAFETY_CLEAR_STARTUP_FAULT) != 0u);
      assert(!Safety_ConfirmFaults() && !Safety_ClearFaults());
      puts("PASS invalid Z input GPIO configuration latches a non-clearable startup failure");
    } else if (strcmp(argv[1], "--bad-power") == 0) {
      GPIOC->PUPDR &= ~(3u << 6u);
      App_Init();
      tick_ms += 100u;
      assert(!Safety_MotorPower().present && !Safety_AuthorizeMotion());
      assert(Safety_GetStatus().faults == SAFETY_FAULT_INPUT_CONFIG);
      assert(Safety_CheckClear() & SAFETY_CLEAR_STARTUP_FAULT);
      puts("PASS missing PC3 pull-up latches an input configuration fault");
    } else if (strcmp(argv[1], "--site-limits") == 0) {
      test_site_limits();
    } else if (strcmp(argv[1], "--reserved-pin") == 0) {
      test_reserved_pin();
    } else {
      return 1;
    }
    return 0;
  }
  test_init();
  test_one_axis_and_phases();
  test_frequency_change();
  test_xy_and_stop();
  test_z_limits();
  test_bounds_and_arm();
  test_three_axes_and_encoder();
  test_diagnostics();
  test_safety_latch();
  return 0;
}
