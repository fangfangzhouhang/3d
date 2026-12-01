/*
 * Active-low two-phase stepper pulse generator, with one timer per axis.
 * Writes BSRR for edges and uses the HAL update callback for dispatch.
 * Timer CH outputs are never used. Motion arbitrates ISR/main access.
 */
#include "stepper_axis.h"

#include "board_config.h"
#include "motion_config.h"

static void disarm_timer(const StepperAxisConfig_t *config)
{
  TIM_HandleTypeDef *timer = config->timer;
  timer->Instance->DIER &= ~TIM_DIER_UIE;
  timer->Instance->CR1 &= ~TIM_CR1_CEN;
  __HAL_TIM_CLEAR_FLAG(timer, TIM_FLAG_UPDATE);
  HAL_NVIC_ClearPendingIRQ(config->irq);
}

static void program_period(const StepperAxisConfig_t *config, uint32_t reload)
{
  TIM_HandleTypeDef *timer = config->timer;
  TIM_TypeDef *registers = timer->Instance;
  registers->CR1 &= ~TIM_CR1_CEN;
  registers->ARR = reload;
  registers->CNT = 0u;
  /* URS prevents this UG from requesting an IRQ. UG also resets the PSC
   * divider, so the first edge follows the complete new half-period. */
  registers->EGR = TIM_EGR_UG;
  __HAL_TIM_CLEAR_FLAG(timer, TIM_FLAG_UPDATE);
  HAL_NVIC_ClearPendingIRQ(config->irq);
}

static void apply_timing(StepperAxis_t *axis, StepperTiming_t timing)
{
  program_period(axis->config, timing.auto_reload);
  axis->status.frequency_hz = timing.frequency_hz;
  axis->status.auto_reload = timing.auto_reload;
}

bool StepperAxis_MakeTiming(uint32_t hz, StepperTiming_t *timing)
{
  uint32_t counts;
  if (timing == 0 || hz < BOARD_MOTION_MIN_HZ || hz > BOARD_MOTION_MAX_HZ) {
    return false;
  }
  counts = MOTION_TIMER_COUNTER_HZ / (2u * hz);
  if (counts == 0u || counts - 1u > MOTION_MAX_16_BIT_ARR) {
    return false;
  }
  timing->frequency_hz = hz;
  timing->auto_reload = counts - 1u;
  return true;
}

bool StepperAxis_Init(StepperAxis_t *axis, const StepperAxisConfig_t *config,
                     StepperTiming_t timing)
{
  TIM_HandleTypeDef *timer = config->timer;
  bool open_drain = config->output_mode == STEPPER_OUTPUT_OPEN_DRAIN;
  if (timer->Instance == 0 || timer->Instance->PSC != MOTION_TIMER_PRESCALER ||
      (timer->Instance->CR1 & (TIM_CR1_DIR | TIM_CR1_CMS | TIM_CR1_ARPE)) != 0u ||
      timing.auto_reload > config->max_reload ||
      ((config->pulse.port->OTYPER & config->pulse.pin) != 0u) != open_drain ||
      ((config->direction.port->OTYPER & config->direction.pin) != 0u) != open_drain) {
    return false;
  }
  axis->config = config;
  axis->leading_limit = SAFETY_Z_LIMIT_NONE;
  disarm_timer(config);
  timer->Instance->CR1 |= TIM_CR1_URS;
  BoardIO_Write(config->pulse, BOARD_PULSE_IDLE_HIGH != 0u);
  BoardIO_Write(config->direction, BOARD_DIR_IDLE_HIGH != 0u);
  axis->status = (MotionStatus_t){0};
  axis->status.direction = MOTION_FWD;
  axis->pending_timing = timing;
  apply_timing(axis, timing);
  return true;
}

void StepperAxis_Prepare(StepperAxis_t *axis, uint32_t pulses,
                         MotionDirection_t direction, bool direction_high,
                         SafetyZLimit_t limit, StepperTiming_t timing)
{
  disarm_timer(axis->config);
  BoardIO_Write(axis->config->pulse, BOARD_PULSE_IDLE_HIGH != 0u);
  BoardIO_Write(axis->config->direction, direction_high);
  axis->leading_limit = limit;
  axis->status.target_pulses = pulses;
  axis->status.completed_pulses = 0u;
  axis->status.direction = direction;
  axis->status.stop_reason = MOTION_STOP_NONE;
  axis->status.phase = STEP_PHASE_IDLE;
  axis->pending_timing = timing;
  apply_timing(axis, timing);
}

void StepperAxis_Start(StepperAxis_t *axis)
{
  TIM_TypeDef *timer = axis->config->timer->Instance;

  axis->status.busy = true;
  timer->DIER |= TIM_DIER_UIE;
  timer->CR1 |= TIM_CR1_CEN;
}

void StepperAxis_Stop(StepperAxis_t *axis, MotionStopReason_t reason)
{
  if (!axis->status.busy) {
    return;
  }
  disarm_timer(axis->config);
  BoardIO_Write(axis->config->pulse, BOARD_PULSE_IDLE_HIGH != 0u);
  axis->status.phase = STEP_PHASE_IDLE;
  axis->status.stop_reason = reason;
  axis->status.busy = false;
}

void StepperAxis_SetFrequency(StepperAxis_t *axis, StepperTiming_t timing)
{
  axis->pending_timing = timing;
  if (!axis->status.busy) {
    apply_timing(axis, timing);
  }
}

static void stop_at_limit(StepperAxis_t *axis)
{
  SafetyInputs_RecordZLimitStop(axis->leading_limit);
  StepperAxis_Stop(axis, MOTION_STOP_LIMIT);
}

void StepperAxis_OnTimerUpdate(StepperAxis_t *axis)
{
  if (!axis->status.busy) {
    return;
  }
  if (axis->status.phase == STEP_PHASE_IDLE) {
    if (SafetyInputs_ZLimitRawActive(axis->leading_limit)) {
      stop_at_limit(axis);
      return;
    }
    BoardIO_Write(axis->config->pulse, BOARD_PULSE_ACTIVE_HIGH != 0u);
    axis->status.phase = STEP_PHASE_LOW;
    return;
  }

  /* Count only after the normal rising edge. A STOP may release a partial
   * pulse immediately; that edge does not pass through this path. */
  BoardIO_Write(axis->config->pulse, BOARD_PULSE_IDLE_HIGH != 0u);
  axis->status.phase = STEP_PHASE_IDLE;
  ++axis->status.completed_pulses;
  if (SafetyInputs_ZLimitRawActive(axis->leading_limit)) {
    stop_at_limit(axis);
  } else if (axis->status.completed_pulses == axis->status.target_pulses) {
    StepperAxis_Stop(axis, MOTION_STOP_TARGET);
  } else if (axis->status.frequency_hz != axis->pending_timing.frequency_hz) {
    /* Only restart the counter at a complete pulse boundary. Writing a
     * smaller ARR mid-count could miss its first update. */
    apply_timing(axis, axis->pending_timing);
    axis->config->timer->Instance->CR1 |= TIM_CR1_CEN;
  }
}

void StepperAxis_GetStatus(const StepperAxis_t *axis, MotionStatus_t *status)
{
  *status = axis->status;
}
