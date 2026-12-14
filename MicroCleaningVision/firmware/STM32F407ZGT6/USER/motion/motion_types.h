/*
 * Public motion request, result and status types for Stage 3.1.
 * Counts are controller-generated pulses; no encoder or position claim.
 */
#ifndef MCV_MOTION_TYPES_H
#define MCV_MOTION_TYPES_H

#include <stdbool.h>
#include <stdint.h>

typedef enum { MOTION_X, MOTION_Y, MOTION_Z, MOTION_AXIS_COUNT } MotionAxis_t;

typedef enum {
  MOTION_FWD,
  MOTION_REV,
  MOTION_UP,
  MOTION_DOWN
} MotionDirection_t;

typedef enum {
  MOTION_OK,
  MOTION_BUSY,
  MOTION_INVALID_ARGUMENT,
  MOTION_LIMIT_TRIGGERED,
  MOTION_NOT_INITIALIZED,
  MOTION_HARDWARE_ERROR,
  MOTION_SAFETY_BLOCKED,
  MOTION_LIMIT_UNAVAILABLE,
  MOTION_Z_REFERENCE
} MotionResult_t;

typedef enum {
  MOTION_STOP_NONE,
  MOTION_STOP_TARGET,
  MOTION_STOP_REQUEST,
  MOTION_STOP_LIMIT,
  MOTION_STOP_SAFETY_FAULT
} MotionStopReason_t;

typedef enum { STEP_PHASE_IDLE, STEP_PHASE_LOW } StepPhase_t;

typedef struct {
  uint32_t target_pulses;
  uint32_t completed_pulses;
  uint32_t frequency_hz;
  uint32_t auto_reload;
  MotionDirection_t direction;
  MotionStopReason_t stop_reason;
  StepPhase_t phase;
  bool busy;
} MotionStatus_t;

typedef struct {
  bool z_up;
  bool z_down;
} MotionLimits_t;

#endif
