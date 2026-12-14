/*
 * Software fault latch shared by the foreground and motion timer callbacks.
 * Only the pending software shutdown invokes the motion and device hooks.
 */
#include "safety.h"

#include "board_io.h"
#include "devices.h"
#include "motion.h"
#include "main.h"

#define STARTUP_FAULTS (SAFETY_FAULT_INPUT_CONFIG | SAFETY_FAULT_MOTION_INIT)
#define CONTINUING_FAULTS (SAFETY_FAULT_DRIVER_ALARM | SAFETY_FAULT_MOTION | \
                           SAFETY_FAULT_SENSOR | SAFETY_FAULT_COMMUNICATION | SAFETY_FAULT_FLUID)
#define RUNTIME_FAULTS (CONTINUING_FAULTS | SAFETY_FAULT_Z_LIMIT_UP | \
                        SAFETY_FAULT_Z_LIMIT_DOWN | SAFETY_FAULT_INVALID_ACTION | \
                        SAFETY_FAULT_MOTOR_POWER)

#define MOTOR_POWER_SETTLE_MS 100u
static SafetyMotorPower_t power;
static bool power_candidate;
static uint32_t power_since;

static volatile SafetyState_t state = SAFETY_UNINITIALIZED;
static uint32_t faults;
static uint32_t continuing_faults;
static uint32_t last_fault;
static uint32_t authorized_at;
static bool confirmed;
static bool safe_actions_pending;

static uint32_t lock_safety(void)
{
  uint32_t mask = __get_PRIMASK();
  __disable_irq();
  __DMB();
  return mask;
}

static void unlock_safety(uint32_t mask)
{
  __DMB();
  __set_PRIMASK(mask);
}

void Safety_Init(bool motion_ready)
{
  uint32_t mask = lock_safety();
  if (state == SAFETY_UNINITIALIZED) {
    if (!SafetyInputs_Init()) {
      faults |= SAFETY_FAULT_INPUT_CONFIG;
    }
    if (!motion_ready) {
      faults |= SAFETY_FAULT_MOTION_INIT;
    }
    state = faults == 0u ? SAFETY_DISARMED : SAFETY_FAULT_LATCHED;
    last_fault = faults;
    safe_actions_pending = true;
  }
  unlock_safety(mask);
}

/* All access is serialized with the motion timers. Loss has no debounce.
 * A short open circuit sampled in an ISR remains visible after recovery.
 * No GPIO writes to PC3; the existing pull-up represents off when open. */
static bool check_power_locked(void)
{
  if (state == SAFETY_UNINITIALIZED ||
      (faults & SAFETY_FAULT_INPUT_CONFIG) != 0u || !BoardIO_MotorPowerRaw()) {
    power_candidate = false;
    if (power.present) {
      power.present = false;
      ++power.losses;
      if (state == SAFETY_EXECUTING || Motion_IsBusy(MOTION_X) ||
          Motion_IsBusy(MOTION_Y) || Motion_IsBusy(MOTION_Z)) {
        if (Motion_IsBusy(MOTION_Z)) {
          if (SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_UP)) {
            SafetyInputs_RecordZLimitStop(SAFETY_Z_LIMIT_UP);
          }
          if (SafetyInputs_ZLimitInstallation(SAFETY_Z_LIMIT_DOWN) == SAFETY_SENSOR_PRESENT &&
              SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_DOWN)) {
            SafetyInputs_RecordZLimitStop(SAFETY_Z_LIMIT_DOWN);
          }
        }
        Safety_ReportFault(SAFETY_FAULT_MOTOR_POWER);
      }
      /* Withdraw an idle grant too. Clear Z credit even if no axis is moving.
       * Stop both XY timers at the first observed edge, not on the next poll. */
      Motion_StopAllForSafety();
    }
  } else if (!power.present) {
    uint32_t now = HAL_GetTick();
    if (!power_candidate) {
      power_since = now;
      power_candidate = true;
    } else if ((uint32_t)(now - power_since) >= MOTOR_POWER_SETTLE_MS) {
      power.present = true;
    }
  }
  return power.present;
}

SafetyMotorPower_t Safety_MotorPower(void)
{
  uint32_t mask = lock_safety();
  SafetyMotorPower_t result;
  check_power_locked();
  result = power;
  unlock_safety(mask);
  return result;
}

static void expire_authorization(uint32_t now_ms)
{
  if (state == SAFETY_AUTHORIZED &&
      (uint32_t)(now_ms - authorized_at) >= SAFETY_ARM_TIMEOUT_MS) state = SAFETY_DISARMED;
}

SafetyPermit_t Safety_CheckMotionPermit(void)
{
  uint32_t mask = lock_safety();
  SafetyPermit_t permit;
  expire_authorization(HAL_GetTick());
  permit = check_power_locked() && state == SAFETY_AUTHORIZED ? SAFETY_PERMIT_GRANTED : SAFETY_PERMIT_BLOCKED;
  unlock_safety(mask);
  return permit;
}

bool Safety_BeginMotion(void)
{
  uint32_t mask = lock_safety();
  bool granted;
  expire_authorization(HAL_GetTick());
  granted = check_power_locked() && state == SAFETY_AUTHORIZED;
  if (granted) state = SAFETY_EXECUTING;
  unlock_safety(mask);
  return granted;
}

bool Safety_IsExecuting(void) { return state == SAFETY_EXECUTING; }

void Safety_CompleteMotion(void)
{
  uint32_t mask = lock_safety();
  if (state == SAFETY_EXECUTING) state = SAFETY_DISARMED;
  unlock_safety(mask);
}

void Safety_ReportFault(uint32_t reported)
{
  uint32_t mask;
  reported &= RUNTIME_FAULTS;
  if (reported == 0u) {
    return;
  }

  mask = lock_safety();
  safe_actions_pending = safe_actions_pending || (reported & ~faults) != 0u;
  continuing_faults |= reported & CONTINUING_FAULTS;
  faults |= reported;
  last_fault = reported;
  confirmed = false;
  if (state != SAFETY_UNINITIALIZED) {
    state = SAFETY_FAULT_LATCHED;
  }
  unlock_safety(mask);
}

void Safety_ResolveFault(uint32_t resolved)
{
  uint32_t mask = lock_safety();
  continuing_faults &= ~(resolved & CONTINUING_FAULTS);
  unlock_safety(mask);
}

void Safety_Service(uint32_t now_ms)
{
  bool shutdown;
  uint32_t mask = lock_safety();
  if (state == SAFETY_UNINITIALIZED) {
    unlock_safety(mask);
    return;
  }
  check_power_locked();
  (void)Motion_GetLimits(); /* Immediate foreground Z interlock between timer edges. */
  expire_authorization(now_ms);
  shutdown = safe_actions_pending;
  safe_actions_pending = false;
  unlock_safety(mask);

  if (shutdown) {
    Motion_StopAllForSafety();
    if (Devices_AllSafe() == DEVICES_SHUTDOWN_FAILED) {
      Safety_ReportFault(SAFETY_FAULT_FLUID);
    }
  }
  SafetyInputs_Service(now_ms);
}

static uint32_t active_faults_locked(void)
{
  uint32_t active = continuing_faults;
  if ((faults & SAFETY_FAULT_MOTOR_POWER) != 0u && !check_power_locked()) {
    active |= SAFETY_FAULT_MOTOR_POWER;
  }
  if ((faults & SAFETY_FAULT_Z_LIMIT_UP) != 0u &&
      SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_UP)) {
    active |= SAFETY_FAULT_Z_LIMIT_UP;
  }
  if ((faults & SAFETY_FAULT_Z_LIMIT_DOWN) != 0u &&
      SafetyInputs_ZLimitRawActive(SAFETY_Z_LIMIT_DOWN)) {
    active |= SAFETY_FAULT_Z_LIMIT_DOWN;
  }
  return active;
}

static uint32_t clear_blockers_locked(void)
{
  uint32_t blocked = 0u;
  if (state != SAFETY_FAULT_LATCHED) {
    blocked |= SAFETY_CLEAR_NO_LATCHED_FAULT;
  }
  if ((faults & STARTUP_FAULTS) != 0u) {
    blocked |= SAFETY_CLEAR_STARTUP_FAULT;
  }
  if (active_faults_locked() != 0u) {
    blocked |= SAFETY_CLEAR_ACTIVE_FAULT;
  }
  if (Motion_IsBusy(MOTION_X) || Motion_IsBusy(MOTION_Y) || Motion_IsBusy(MOTION_Z)) {
    blocked |= SAFETY_CLEAR_MOTION_BUSY;
  }
  if (safe_actions_pending) {
    blocked |= SAFETY_CLEAR_SAFE_ACTIONS_PENDING;
  }
  if (!confirmed) {
    blocked |= SAFETY_CLEAR_NOT_CONFIRMED;
  }
  return blocked;
}

uint32_t Safety_CheckClear(void)
{
  uint32_t mask = lock_safety();
  uint32_t blocked = clear_blockers_locked();
  unlock_safety(mask);
  return blocked;
}

bool Safety_ConfirmFaults(void)
{
  uint32_t mask = lock_safety();
  confirmed = (clear_blockers_locked() & ~(uint32_t)SAFETY_CLEAR_NOT_CONFIRMED) == 0u;
  unlock_safety(mask);
  return confirmed;
}

bool Safety_ClearFaults(void)
{
  uint32_t mask = lock_safety();
  bool cleared = clear_blockers_locked() == 0u;
  if (cleared) {
    faults = 0u;
    confirmed = false;
    state = SAFETY_DISARMED;
  }
  unlock_safety(mask);
  if (cleared) Devices_ClearFluidFault();
  return cleared;
}

bool Safety_AuthorizeMotion(void)
{
  uint32_t mask = lock_safety();
  uint32_t now_ms = HAL_GetTick();
  bool authorized;
  expire_authorization(now_ms);
  authorized = check_power_locked() && state == SAFETY_DISARMED && !safe_actions_pending &&
               !Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y) && !Motion_IsBusy(MOTION_Z);
  if (authorized) {
    authorized_at = now_ms;
    state = SAFETY_AUTHORIZED;
  }
  unlock_safety(mask);
  return authorized;
}

void Safety_DisarmMotion(void)
{
  uint32_t mask = lock_safety();
  if (state == SAFETY_AUTHORIZED || state == SAFETY_EXECUTING) {
    state = SAFETY_DISARMED;
  }
  unlock_safety(mask);
}

SafetyStatus_t Safety_GetStatus(void)
{
  SafetyStatus_t status;
  uint32_t mask = lock_safety();
  expire_authorization(HAL_GetTick());
  check_power_locked();
  status.state = state;
  status.faults = faults;
  status.active_faults = active_faults_locked();
  status.last_fault = last_fault;
  status.confirmed = confirmed;
  status.safe_actions_pending = safe_actions_pending;
  unlock_safety(mask);
  return status;
}
