/*
 * One GPIO PUL/DIR axis driven by update events from a dedicated timer.
 * Depends on BSP GPIO and the HAL timer handle. Use via Motion, which
 * serializes foreground accesses against timer IRQs.
 */
#ifndef MCV_STEPPER_AXIS_H
#define MCV_STEPPER_AXIS_H

#include "board_io.h"
#include "motion_types.h"
#include "safety_inputs.h"

typedef enum {
  STEPPER_OUTPUT_PUSH_PULL,
  STEPPER_OUTPUT_OPEN_DRAIN
} StepperOutputMode_t;

typedef struct {
  uint32_t frequency_hz;
  uint32_t auto_reload;
} StepperTiming_t;

typedef struct {
  TIM_HandleTypeDef *timer;
  IRQn_Type irq;
  BoardPin_t pulse;
  BoardPin_t direction;
  StepperOutputMode_t output_mode;
  uint32_t max_reload;
} StepperAxisConfig_t;

typedef struct {
  const StepperAxisConfig_t *config;
  SafetyZLimit_t leading_limit;
  MotionStatus_t status;
  StepperTiming_t pending_timing;
} StepperAxis_t;

/** Fill timing for a requested Hz in the configured range; false leaves output
 * untouched. Foreground-only (division), safe to calculate during motion.
 */
bool StepperAxis_MakeTiming(uint32_t hz, StepperTiming_t *timing);

/** Bind one axis to initialized hardware and reset to idle, or return false on
 * a timer or output configuration mismatch. Call once, outside ISR/motion.
 */
bool StepperAxis_Init(StepperAxis_t *axis, const StepperAxisConfig_t *config,
                     StepperTiming_t timing);

/** Set direction, timer and target for an idle axis. pulses is in [1, max],
 * direction is validated by Motion, direction_high selects GPIO SET, limit
 * may be SAFETY_Z_LIMIT_NONE. No output pulses until Start. Foreground, IRQs masked.
 */
void StepperAxis_Prepare(StepperAxis_t *axis, uint32_t pulses,
                         MotionDirection_t direction, bool direction_high,
                         SafetyZLimit_t limit, StepperTiming_t timing);

/** Start a prepared axis from CNT=0. Foreground, IRQs masked; no return. */
void StepperAxis_Start(StepperAxis_t *axis);

/** Stop immediately with reason, release PUL and preserve completed count.
 * Valid in timer ISR or masked foreground, including during a low pulse.
 */
void StepperAxis_Stop(StepperAxis_t *axis, MotionStopReason_t reason);

/** Set the next pulse timing. While running the change applies at completion
 * of the current or next full pulse; new requests replace the pending one.
 * Foreground, IRQs masked. timing must have passed MakeTiming.
 */
void StepperAxis_SetFrequency(StepperAxis_t *axis, StepperTiming_t timing);

/** Execute one update for a configured axis. Call only from its timer ISR. */
void StepperAxis_OnTimerUpdate(StepperAxis_t *axis);

/** Copy a coherent snapshot to status. Foreground, timer IRQs masked. */
void StepperAxis_GetStatus(const StepperAxis_t *axis, MotionStatus_t *status);

#endif
