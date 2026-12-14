/*
 * Foreground API for three independent pulse axes. No serial dependency.
 * Motion owns TIM3, TIM4 and TIM5. Callers share one requested rate.
 */
#ifndef MCV_MOTION_H
#define MCV_MOTION_H

#include "main.h"
#include "motion_types.h"

/** Initialize after MX_GPIO_Init and MX_TIM3/4/5_Init. Returns initialization
 * status and is idempotent. Foreground only; first call precedes all motion.
 */
MotionResult_t Motion_Init(void);

/** Start one idle axis for 1..20000 pulses. X/Y accept FWD/REV and Z accepts
 * UP/DOWN. Returns rejection or OK; foreground only, other axes may run.
 */
MotionResult_t Motion_StartAxis(MotionAxis_t axis, uint32_t pulses,
                                MotionDirection_t direction);

/** Only for the upper-only installation. The caller supplies the bridge
 * ledger and its minimum coordinate and single-command cap, all in pulses.
 * Firmware also requires enough completed ascent since boot or interruption.
 */
MotionResult_t Motion_StartBoundedDown(uint32_t pulses, uint32_t z_before,
                                       uint32_t z_floor, uint32_t z_cap);

/** Start X and Y together. One zero count skips that axis, both zero are
 * invalid. Preflight precedes any start. Foreground only; Z may be running.
 */
MotionResult_t Motion_StartXY(uint32_t x_pulses, MotionDirection_t x_direction,
                              uint32_t y_pulses, MotionDirection_t y_direction);

/** Stop one valid axis now; invalid or uninitialized axes are ignored.
 * Foreground only. Running a stop during motion is allowed.
 */
void Motion_StopAxis(MotionAxis_t axis);

/** Stop all active axes now. Foreground only; allowed during motion. */
void Motion_StopAll(void);

/** Synchronously stop all axes on a safety fault or detected power loss (also timer ISR). */
void Motion_StopAllForSafety(void);

/** Request 10..20000 pulses/s for all axes. Returns rejection or OK.
 * Foreground only; an active axis changes after a complete pulse.
 */
MotionResult_t Motion_SetSpeed(uint32_t frequency_hz);

/** Return whether a valid axis is active. Foreground only, also while moving. */
bool Motion_IsBusy(MotionAxis_t axis);

/** Copy a coherent snapshot. Returns false for invalid axis, null output or
 * unavailable motion. Foreground only, including while moving.
 */
bool Motion_GetStatus(MotionAxis_t axis, MotionStatus_t *status);

/** Sample both raw Z limits and stop/latch the monitored limit if active.
 * Foreground only. Check installation separately with SafetyInputs_GetZLimitStatus.
 */
MotionLimits_t Motion_GetLimits(void);

/** Dispatch an elapsed timer handle from HAL. ISR only. Other handles ignored. */
void Motion_OnTimerElapsed(TIM_HandleTypeDef *timer);

#endif
