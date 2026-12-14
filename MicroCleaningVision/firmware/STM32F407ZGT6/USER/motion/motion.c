/*
 * Coordinates independent Stage 3.1 axes, with all-or-none XY start.
 * Uses CubeMX timers, BSP GPIO and the single-axis state machine.
 * Foreground operations serialize with the timer callbacks using PRIMASK.
 */
#include "motion.h"

#include "board_config.h"
#include "board_pins.h"
#include "motion_config.h"
#include "safety.h"
#include "stepper_axis.h"
#include "tim.h"

static const StepperAxisConfig_t settings[MOTION_AXIS_COUNT] = {
  { &htim3, TIM3_IRQn, BOARD_X_PULSE, BOARD_X_DIRECTION,
    STEPPER_OUTPUT_OPEN_DRAIN, MOTION_MAX_16_BIT_ARR },
  { &htim4, TIM4_IRQn, BOARD_Y_PULSE, BOARD_Y_DIRECTION,
    STEPPER_OUTPUT_OPEN_DRAIN, MOTION_MAX_16_BIT_ARR },
  { &htim5, TIM5_IRQn, BOARD_Z_PULSE, BOARD_Z_DIRECTION,
    STEPPER_OUTPUT_OPEN_DRAIN, UINT32_MAX }
};
static StepperAxis_t axes[MOTION_AXIS_COUNT];
static StepperTiming_t requested_timing;
static MotionResult_t init_result = MOTION_NOT_INITIALIZED;

/* A conservative pulse budget, not a measurement. Only a whole, successful
 * ascent earns credit. Cold boot and interrupted Z motion leave none. */
static volatile uint32_t z_credit;

static uint32_t lock_motion(void)
{
  uint32_t mask = __get_PRIMASK();
  __disable_irq();
  __DMB();
  return mask;
}

static void unlock_motion(uint32_t mask)
{
  __DMB();
  __set_PRIMASK(mask);
}

static bool valid_axis(MotionAxis_t axis)
{
  return (unsigned)axis < MOTION_AXIS_COUNT;
}

static bool valid_direction(MotionAxis_t axis, MotionDirection_t direction)
{
  if (axis == MOTION_Z) {
    return direction == MOTION_UP || direction == MOTION_DOWN;
  }
  return direction == MOTION_FWD || direction == MOTION_REV;
}

static SafetyZLimit_t direction_limit(MotionAxis_t axis, MotionDirection_t direction)
{
  if (axis == MOTION_Z) {
    return direction == MOTION_UP ? SAFETY_Z_LIMIT_UP : SAFETY_Z_LIMIT_DOWN;
  }
  return SAFETY_Z_LIMIT_NONE;
}

static MotionResult_t motion_permit_result(void)
{
  SafetyPermit_t permit = Safety_CheckMotionPermit();
  if (Safety_IsExecuting()) return MOTION_BUSY;
  return permit == SAFETY_PERMIT_GRANTED ? MOTION_OK : MOTION_SAFETY_BLOCKED;
}

static void complete_if_idle(void)
{
  if (!axes[MOTION_X].status.busy && !axes[MOTION_Y].status.busy && !axes[MOTION_Z].status.busy) {
    Safety_CompleteMotion();
  }
}
static void prepare_axis(MotionAxis_t axis, uint32_t pulses, MotionDirection_t direction,
                         SafetyZLimit_t monitored_limit)
{
  bool high;
  if (axis == MOTION_Z) {
    high = direction == MOTION_UP ? BOARD_Z_DIR_UP_HIGH != 0u : BOARD_Z_DIR_DOWN_HIGH != 0u;
  } else if (axis == MOTION_Y) {
    high = direction == MOTION_FWD ? BOARD_Y_DIR_FWD_HIGH != 0u : BOARD_Y_DIR_REV_HIGH != 0u;
  } else {
    high = direction == MOTION_FWD ? BOARD_X_DIR_FWD_HIGH != 0u : BOARD_X_DIR_REV_HIGH != 0u;
  }
  StepperAxis_Prepare(&axes[axis], pulses, direction, high, monitored_limit, requested_timing);
}

MotionResult_t Motion_Init(void)
{
  unsigned i;
  uint32_t mask;
  if (init_result != MOTION_NOT_INITIALIZED) {
    return init_result;
  }

  mask = lock_motion();
  init_result = MOTION_HARDWARE_ERROR;
  if (StepperAxis_MakeTiming(BOARD_MOTION_DEFAULT_HZ, &requested_timing)) {
    for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
      if (!StepperAxis_Init(&axes[i], &settings[i], requested_timing)) {
        unlock_motion(mask);
        return init_result;
      }
    }
    axes[MOTION_Z].status.direction = MOTION_UP;
    init_result = MOTION_OK;
  }
  unlock_motion(mask);
  return init_result;
}

static MotionResult_t start_axis(MotionAxis_t axis, uint32_t pulses, MotionDirection_t direction,
                                 bool bounded_down, uint32_t z_before, uint32_t z_floor, uint32_t z_cap)
{
  uint32_t mask;
  SafetyZLimit_t limit;
  MotionResult_t result = init_result;
  if (result != MOTION_OK) {
    return result;
  }
  if (!valid_axis(axis) || !valid_direction(axis, direction) ||
      pulses == 0u || pulses > BOARD_MOTION_MAX_PULSES) {
    return MOTION_INVALID_ARGUMENT;
  }

  /* Reuse the raw UP interlock at start and on BOTH timer edges, even
   * during descent. Dual-sensor installations retain directional escape. */
  limit = bounded_down ? SAFETY_Z_LIMIT_UP : direction_limit(axis, direction);
  mask = lock_motion();
  result = motion_permit_result();
  if (result == MOTION_OK) {
    if (axes[axis].status.busy) {
      result = MOTION_BUSY;
    } else if ((limit != SAFETY_Z_LIMIT_NONE &&
                SafetyInputs_ZLimitInstallation(limit) != SAFETY_SENSOR_PRESENT) ||
               (bounded_down &&
                SafetyInputs_ZLimitInstallation(SAFETY_Z_LIMIT_DOWN) != SAFETY_SENSOR_ABSENT)) {
      result = MOTION_LIMIT_UNAVAILABLE;
    } else if (SafetyInputs_ZLimitRawActive(limit)) {
      result = MOTION_LIMIT_TRIGGERED;
      SafetyInputs_ReportZLimitFault(limit);
    } else if (bounded_down &&
               (z_before > BOARD_MOTION_MAX_PULSES || z_floor > z_before ||
                pulses > z_before - z_floor || z_cap > BOARD_MOTION_MAX_PULSES || pulses > z_cap)) {
      result = MOTION_LIMIT_UNAVAILABLE;
    } else if (bounded_down && z_before > z_credit) {
      result = MOTION_Z_REFERENCE;
    } else if (Safety_BeginMotion()) {
      /* Reserve before the first edge, discard any surplus over the bridge
       * ledger, and never refund a partial or interrupted transaction. */
      if (bounded_down) z_credit = z_before - pulses;
      prepare_axis(axis, pulses, direction, limit);
      StepperAxis_Start(&axes[axis]);
    } else {
      result = MOTION_SAFETY_BLOCKED;
    }
  }
  unlock_motion(mask);
  return result;
}

MotionResult_t Motion_StartAxis(MotionAxis_t axis, uint32_t pulses, MotionDirection_t direction)
{
  return start_axis(axis, pulses, direction, false, 0u, 0u, 0u);
}

MotionResult_t Motion_StartBoundedDown(uint32_t pulses, uint32_t z_before,
                                       uint32_t z_floor, uint32_t z_cap)
{
  return start_axis(MOTION_Z, pulses, MOTION_DOWN, true, z_before, z_floor, z_cap);
}

MotionResult_t Motion_StartXY(uint32_t x_pulses, MotionDirection_t x_direction,
                              uint32_t y_pulses, MotionDirection_t y_direction)
{
  uint32_t mask;
  MotionResult_t result = init_result;
  if (result != MOTION_OK) {
    return result;
  }
  if (x_pulses > BOARD_MOTION_MAX_PULSES || y_pulses > BOARD_MOTION_MAX_PULSES ||
      (x_pulses == 0u && y_pulses == 0u) ||
      !valid_direction(MOTION_X, x_direction) || !valid_direction(MOTION_Y, y_direction)) {
    return MOTION_INVALID_ARGUMENT;
  }

  mask = lock_motion();
  result = motion_permit_result();
  if (result == MOTION_OK &&
      ((x_pulses != 0u && axes[MOTION_X].status.busy) ||
       (y_pulses != 0u && axes[MOTION_Y].status.busy))) {
    result = MOTION_BUSY;
  }
  if (result == MOTION_OK && !Safety_BeginMotion()) result = MOTION_SAFETY_BLOCKED;
  if (result == MOTION_OK) {
    if (x_pulses != 0u) {
      prepare_axis(MOTION_X, x_pulses, x_direction, SAFETY_Z_LIMIT_NONE);
    }
    if (y_pulses != 0u) {
      prepare_axis(MOTION_Y, y_pulses, y_direction, SAFETY_Z_LIMIT_NONE);
    }
    /* Both directions and counters are set before either counter runs. */
    if (x_pulses != 0u) {
      StepperAxis_Start(&axes[MOTION_X]);
    }
    if (y_pulses != 0u) {
      StepperAxis_Start(&axes[MOTION_Y]);
    }
  }
  unlock_motion(mask);
  return result;
}

void Motion_StopAxis(MotionAxis_t axis)
{
  uint32_t mask;
  if (init_result != MOTION_OK || !valid_axis(axis)) {
    return;
  }
  mask = lock_motion();
  if (axis == MOTION_Z && axes[axis].status.busy) z_credit = 0u;
  StepperAxis_Stop(&axes[axis], MOTION_STOP_REQUEST);
  complete_if_idle();
  unlock_motion(mask);
}

static void stop_all(MotionStopReason_t reason)
{
  unsigned i;
  uint32_t mask;
  if (init_result != MOTION_OK) {
    return;
  }
  mask = lock_motion();
  Safety_DisarmMotion();
  if (axes[MOTION_Z].status.busy || reason == MOTION_STOP_SAFETY_FAULT) z_credit = 0u;
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    StepperAxis_Stop(&axes[i], reason);
  }
  unlock_motion(mask);
}

void Motion_StopAll(void)
{
  stop_all(MOTION_STOP_REQUEST);
}

void Motion_StopAllForSafety(void)
{
  stop_all(MOTION_STOP_SAFETY_FAULT);
}

MotionResult_t Motion_SetSpeed(uint32_t frequency_hz)
{
  StepperTiming_t timing;
  unsigned i;
  uint32_t mask;
  if (init_result != MOTION_OK) {
    return init_result;
  }
  if (!StepperAxis_MakeTiming(frequency_hz, &timing)) {
    return MOTION_INVALID_ARGUMENT;
  }

  mask = lock_motion();
  requested_timing = timing;
  for (i = 0; i < MOTION_AXIS_COUNT; ++i) {
    StepperAxis_SetFrequency(&axes[i], timing);
  }
  unlock_motion(mask);
  return MOTION_OK;
}

bool Motion_IsBusy(MotionAxis_t axis)
{
  uint32_t mask;
  bool busy;
  if (init_result != MOTION_OK || !valid_axis(axis)) {
    return false;
  }
  mask = lock_motion();
  busy = axes[axis].status.busy;
  unlock_motion(mask);
  return busy;
}

bool Motion_GetStatus(MotionAxis_t axis, MotionStatus_t *status)
{
  uint32_t mask;
  if (init_result != MOTION_OK || !valid_axis(axis) || status == 0) {
    return false;
  }
  mask = lock_motion();
  StepperAxis_GetStatus(&axes[axis], status);
  unlock_motion(mask);
  return true;
}

MotionLimits_t Motion_GetLimits(void)
{
  MotionLimits_t limits;
  StepperAxis_t *z = &axes[MOTION_Z];
  uint32_t mask = lock_motion();
  limits.z_up = SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_UP);
  limits.z_down = SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_DOWN);
  /* A foreground sample can see a limit excursion entirely between timer
   * callbacks. Act on the same snapshot we publish, never wait for another
   * edge. With two physical sensors, retain directional escape as before. */
  if (z->status.busy &&
      ((z->leading_limit == SAFETY_Z_LIMIT_UP && limits.z_up) ||
       (z->leading_limit == SAFETY_Z_LIMIT_DOWN && limits.z_down))) {
    SafetyInputs_RecordZLimitStop(z->leading_limit);
    z_credit = 0u;
    StepperAxis_Stop(z, MOTION_STOP_LIMIT);
  }
  unlock_motion(mask);
  return limits;
}

void Motion_OnTimerElapsed(TIM_HandleTypeDef *timer)
{
  StepperAxis_t *axis;
  if (init_result != MOTION_OK) {
    return;
  }
  if (timer == &htim3) {
    axis = &axes[MOTION_X];
  } else if (timer == &htim4) {
    axis = &axes[MOTION_Y];
  } else if (timer == &htim5) {
    axis = &axes[MOTION_Z];
  } else {
    return;
  }
  if (!axis->status.busy) {
    return;
  }
  /* Each timer honors a software fault latched by any axis or the foreground. */
  if (!Safety_MotorPower().present || !Safety_IsExecuting()) {
    if (axis == &axes[MOTION_Z]) z_credit = 0u;
    StepperAxis_Stop(axis, MOTION_STOP_SAFETY_FAULT);
    return;
  }
  StepperAxis_OnTimerUpdate(axis);
  if (!axis->status.busy) {
    if (axis == &axes[MOTION_Z]) {
      if (axis->status.stop_reason != MOTION_STOP_TARGET) {
        z_credit = 0u;
      } else if (axis->status.direction == MOTION_UP) {
        uint32_t total = z_credit + axis->status.completed_pulses;
        z_credit = total > BOARD_MOTION_MAX_PULSES ? BOARD_MOTION_MAX_PULSES : total;
      }
    }
    complete_if_idle();
  }
}
