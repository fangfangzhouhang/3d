/*
 * Software-only fault latch, acknowledgement, CLEAR and motion authorization.
 * Hardware emergency stopping is independent of the MCU.
 */
#ifndef MCV_SAFETY_H
#define MCV_SAFETY_H

#include "safety_inputs.h"

typedef enum {
  SAFETY_UNINITIALIZED,
  SAFETY_DISARMED,
  SAFETY_AUTHORIZED,
  SAFETY_EXECUTING,
  SAFETY_FAULT_LATCHED
} SafetyState_t;

typedef enum {
  SAFETY_PERMIT_BLOCKED,
  SAFETY_PERMIT_GRANTED
} SafetyPermit_t;

#ifndef SAFETY_ARM_TIMEOUT_MS
#define SAFETY_ARM_TIMEOUT_MS 30000u
#endif

enum {
  SAFETY_FAULT_Z_LIMIT_UP     = 1u << 0,
  SAFETY_FAULT_Z_LIMIT_DOWN   = 1u << 1,
  SAFETY_FAULT_DRIVER_ALARM   = 1u << 2,
  SAFETY_FAULT_MOTION         = 1u << 3,
  SAFETY_FAULT_SENSOR        = 1u << 4,
  SAFETY_FAULT_COMMUNICATION = 1u << 5,
  SAFETY_FAULT_INVALID_ACTION = 1u << 6,
  SAFETY_FAULT_INPUT_CONFIG  = 1u << 7,
  SAFETY_FAULT_MOTION_INIT   = 1u << 8,
  SAFETY_FAULT_FLUID         = 1u << 9,
  SAFETY_FAULT_MOTOR_POWER   = 1u << 10
};

enum {
  SAFETY_CLEAR_NO_LATCHED_FAULT = 1u << 0,
  SAFETY_CLEAR_STARTUP_FAULT = 1u << 1,
  SAFETY_CLEAR_ACTIVE_FAULT = 1u << 2,
  SAFETY_CLEAR_MOTION_BUSY = 1u << 3,
  SAFETY_CLEAR_SAFE_ACTIONS_PENDING = 1u << 4,
  SAFETY_CLEAR_NOT_CONFIRMED = 1u << 5
};

typedef struct {
  SafetyState_t state;
  uint32_t faults;
  uint32_t active_faults;
  uint32_t last_fault;
  bool confirmed;
  bool safe_actions_pending;
} SafetyStatus_t;

/** Initialize once after GPIO and Motion_Init. Repeated calls retain the latch. */
void Safety_Init(bool motion_ready);

/** Stop axes and devices when pending; update diagnostics. Foreground only. */
void Safety_Service(uint32_t now_ms);

typedef struct {
  bool present;
  uint32_t losses;
} SafetyMotorPower_t;

/** Snapshot active-low isolated power sense and detected falling power events.
 * Timer ISR or foreground. Recovery is debounced and never grants ARM. */
SafetyMotorPower_t Safety_MotorPower(void);

/** Check the unconsumed, unexpired ARM grant. */
SafetyPermit_t Safety_CheckMotionPermit(void);
/* Consume one grant under the same IRQ lock as motion start. */
bool Safety_BeginMotion(void);
bool Safety_IsExecuting(void);
void Safety_CompleteMotion(void);

/** Latch runtime fault bits. Call from foreground or a motion timer ISR.
 * Higher-priority sources must post to foreground to avoid preempting an edge.
 * Z limit and invalid-action bits are derived input and event faults.
 */
void Safety_ReportFault(uint32_t reported);

/** Mark continuing driver, motion, sensor or communication causes resolved.
 * Foreground only, called by the component that verified recovery.
 */
void Safety_ResolveFault(uint32_t resolved);

/** Acknowledge the current snapshot after causes and pending shutdown are cleared.
 * Foreground only. A later report invalidates an earlier acknowledgement.
 */
bool Safety_ConfirmFaults(void);

/** Return blockers without changing state. Foreground only. */
uint32_t Safety_CheckClear(void);

/** Clear confirmed software faults and enter DISARMED. Foreground only. */
bool Safety_ClearFaults(void);

/** Explicit software ARM from DISARMED. No restart or command binding. */
bool Safety_AuthorizeMotion(void);

/** Withdraw software authorization without changing a latched fault. */
void Safety_DisarmMotion(void);

/** Return a coherent software status snapshot. Foreground only. */
SafetyStatus_t Safety_GetStatus(void);

#endif
