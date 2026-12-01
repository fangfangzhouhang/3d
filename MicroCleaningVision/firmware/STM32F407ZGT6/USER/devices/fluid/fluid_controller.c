#include "fluid_controller.h"
#include "fluid_config.h"
#include "main.h"
#include "safety.h"

static FluidState_t state = FLUID_IDLE;
static bool initialized;
static bool profile_enabled;
static bool ready;
static uint32_t phase_at;
static uint32_t duration;
static FluidShutdownDetails shutdown = { PUMP_NOT_ENABLED, VALVE_NOT_ENABLED, false };
static uint32_t prepare_ms;
static uint32_t residual_ms;

static bool pump_off(void)
{
  shutdown.pump = Pump_Stop();
  return (shutdown.pump == PUMP_OK || shutdown.pump == PUMP_ALREADY) &&
         Pump_GetStatus() == PUMP_OFF;
}

static bool close_valve(void)
{
  shutdown.valve = Valve_Close();
  return (shutdown.valve == VALVE_OK || shutdown.valve == VALVE_ALREADY) &&
         Valve_GetStatus() == VALVE_CLOSED;
}

static bool valve_off_after_pump(bool pump_is_off)
{
  /* A downstream valve that may be open must not be driven closed against
   * an unconfirmed pump stop. Still diagnose an already inactive output. */
  shutdown.valve_held_for_pump = !pump_is_off && Valve_GetStatus() != VALVE_CLOSED;
  if (shutdown.valve_held_for_pump) {
    shutdown.valve = VALVE_BLOCKED;
    return false;
  }
  return close_valve();
}

static FluidResult_t stop_outputs(void)
{
  bool off = pump_off();
  bool closed = valve_off_after_pump(off);
  if (!off || !closed) {
    Safety_ReportFault(SAFETY_FAULT_FLUID);
    state = FLUID_FAULT;
    return FLUID_IO_ERROR;
  }
  Safety_ResolveFault(SAFETY_FAULT_FLUID);
  return FLUID_OK;
}

static FluidResult_t fail_cycle(void)
{
  state = FLUID_FAULT;
  (void)stop_outputs();
  /* Even successful shutdown leaves a software fault for explicit CLEAR. */
  Safety_ReportFault(SAFETY_FAULT_FLUID);
  if (Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_CLOSED) {
    Safety_ResolveFault(SAFETY_FAULT_FLUID);
  }
  return FLUID_IO_ERROR;
}

FluidResult_t Fluid_Init(void)
{
  initialized = true;
#if MCV_FLUID_COMMISSIONED
  profile_enabled = true;
  prepare_ms = FLUID_VALVE_PREPARE_MS;
  residual_ms = FLUID_RESIDUAL_WAIT_MS;
  ready = Pump_GetStatus() == PUMP_OFF && Valve_GetStatus() == VALVE_CLOSED;
  if (!ready) return fail_cycle();
  shutdown.pump = PUMP_OK;
  shutdown.valve = VALVE_OK;
  return FLUID_OK;
#else
  return FLUID_NOT_ENABLED;
#endif
}

FluidResult_t Fluid_Start(uint32_t duration_ms)
{
  ValveResult_t opened;
  if (!initialized) return FLUID_NOT_INITIALIZED;
  if (!profile_enabled) return FLUID_NOT_ENABLED;
  if (!ready || state == FLUID_FAULT) return FLUID_IO_ERROR;
  if (state != FLUID_IDLE) return FLUID_BUSY;
  if (duration_ms < FLUID_MIN_DURATION_MS || duration_ms > FLUID_MAX_DURATION_MS) return FLUID_BAD_DURATION;
  if (Safety_CheckMotionPermit() != SAFETY_PERMIT_GRANTED) return FLUID_BLOCKED;
  if (!pump_off()) return fail_cycle();
  opened = Valve_Open();
  if ((opened != VALVE_OK && opened != VALVE_ALREADY) || Valve_GetStatus() != VALVE_OPEN) {
    return fail_cycle();
  }
  duration = duration_ms;
  phase_at = HAL_GetTick();
  state = FLUID_PREPARE;
  return FLUID_OK;
}

static FluidResult_t begin_stop(uint32_t now_ms)
{
  if (!initialized) return FLUID_NOT_INITIALIZED;
  if (!profile_enabled) return FLUID_NOT_ENABLED;
  if (state == FLUID_IDLE || state == FLUID_FAULT) return Fluid_ForceStop(false);
  if (state == FLUID_STOPPING) return FLUID_OK;
  if (!pump_off()) {
    (void)valve_off_after_pump(false);
    state = FLUID_FAULT;
    Safety_ReportFault(SAFETY_FAULT_FLUID);
    return FLUID_IO_ERROR;
  }
  shutdown.valve = VALVE_BLOCKED;
  shutdown.valve_held_for_pump = false;
  phase_at = now_ms;
  state = FLUID_STOPPING;
  return FLUID_OK;
}

FluidResult_t Fluid_Stop(void) { return begin_stop(HAL_GetTick()); }

FluidResult_t Fluid_ForceStop(bool safety_fault)
{
  FluidResult_t result;
  bool was_idle = state == FLUID_IDLE;
  if (!initialized) return FLUID_NOT_INITIALIZED;
  if (!profile_enabled) return FLUID_NOT_ENABLED;
  result = stop_outputs();
  if (result == FLUID_OK && state != FLUID_FAULT) {
    state = safety_fault && !was_idle ? FLUID_FAULT : FLUID_IDLE;
  }
  return result;
}

void Fluid_Service(uint32_t now_ms)
{
  uint32_t elapsed = now_ms - phase_at;
  if (state == FLUID_IDLE || state == FLUID_FAULT) return;
  /* A software STOP disarms motion, but residual waiting still applies. */
  if ((state == FLUID_STOPPING && Safety_GetStatus().state == SAFETY_FAULT_LATCHED) ||
      (state != FLUID_STOPPING && Safety_CheckMotionPermit() != SAFETY_PERMIT_GRANTED)) {
    (void)Fluid_ForceStop(true);
    return;
  }
  if (state == FLUID_PREPARE) {
    if (Pump_GetStatus() != PUMP_OFF || Valve_GetStatus() != VALVE_OPEN) {
      (void)fail_cycle();
      return;
    }
    if (elapsed < prepare_ms) return;
    if (Pump_Start() != PUMP_OK) {
      (void)fail_cycle();
      return;
    }
    phase_at = now_ms;
    state = FLUID_RUNNING;
  } else if (state == FLUID_RUNNING) {
    if (Pump_GetStatus() != PUMP_ON || Valve_GetStatus() != VALVE_OPEN) {
      (void)fail_cycle();
      return;
    }
    if (elapsed >= duration) (void)begin_stop(now_ms);
  } else if (state == FLUID_STOPPING) {
    if (Pump_GetStatus() != PUMP_OFF) {
      (void)fail_cycle();
      return;
    }
    if (elapsed < residual_ms) return;
    if (!close_valve()) {
      state = FLUID_FAULT;
      Safety_ReportFault(SAFETY_FAULT_FLUID);
      return;
    }
    state = FLUID_IDLE;
  }
}

void Fluid_ClearFault(void)
{
  if (state == FLUID_FAULT && ready && Pump_GetStatus() == PUMP_OFF &&
      Valve_GetStatus() == VALVE_CLOSED) state = FLUID_IDLE;
}

FluidState_t Fluid_GetState(void) { return state; }
bool Fluid_IsEnabled(void) { return initialized && profile_enabled && ready; }
FluidShutdownDetails Fluid_GetShutdownDetails(void) { return shutdown; }
