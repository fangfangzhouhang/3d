#include "valve.h"
#include "valve_config.h"
#include "board_pins.h"
#include "switched_output.h"

static SwitchedOutput output;

static ValveResult_t valve_result(SwitchedOutputResult_t result)
{
  switch (result) {
    case SWITCH_OUTPUT_OK: return VALVE_OK;
    case SWITCH_OUTPUT_ALREADY: return VALVE_ALREADY;
    case SWITCH_OUTPUT_NOT_INITIALIZED: return VALVE_NOT_INITIALIZED;
    case SWITCH_OUTPUT_BLOCKED: return VALVE_BLOCKED;
    default: return VALVE_IO_ERROR;
  }
}

ValveResult_t Valve_Init(void)
{
#if MCV_FLUID_COMMISSIONED
  const BoardPin_t pin = BOARD_VALVE;
  return valve_result(SwitchedOutput_Init(&output, pin, VALVE_ACTIVE_HIGH != 0));
#else
  return VALVE_NOT_ENABLED;
#endif
}

ValveResult_t Valve_Open(void)
{
  return valve_result(SwitchedOutput_Set(&output, true));
}

ValveResult_t Valve_Close(void)
{
#if MCV_FLUID_COMMISSIONED
  SwitchedOutputResult_t result = SwitchedOutput_Set(&output, false);
  if (result == SWITCH_OUTPUT_NOT_INITIALIZED && Valve_GetStatus() == VALVE_FAULT) return VALVE_IO_ERROR;
  return valve_result(result);
#else
  return VALVE_NOT_ENABLED;
#endif
}

ValveStatus_t Valve_GetStatus(void)
{
  switch (SwitchedOutput_GetState(&output)) {
    case SWITCH_OUTPUT_OFF: return VALVE_CLOSED;
    case SWITCH_OUTPUT_ON: return VALVE_OPEN;
    case SWITCH_OUTPUT_FAULT: return VALVE_FAULT;
    default: return VALVE_UNKNOWN;
  }
}
