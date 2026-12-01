#include "pump.h"
#include "pump_config.h"
#include "board_pins.h"
#include "switched_output.h"

static SwitchedOutput output;

static PumpResult_t pump_result(SwitchedOutputResult_t result)
{
  switch (result) {
    case SWITCH_OUTPUT_OK: return PUMP_OK;
    case SWITCH_OUTPUT_ALREADY: return PUMP_ALREADY;
    case SWITCH_OUTPUT_NOT_INITIALIZED: return PUMP_NOT_INITIALIZED;
    case SWITCH_OUTPUT_BLOCKED: return PUMP_BLOCKED;
    default: return PUMP_IO_ERROR;
  }
}

PumpResult_t Pump_Init(void)
{
#if MCV_FLUID_COMMISSIONED
  const BoardPin_t pin = BOARD_WATER_PUMP;
  return pump_result(SwitchedOutput_Init(&output, pin, PUMP_ACTIVE_HIGH != 0));
#else
  return PUMP_NOT_ENABLED;
#endif
}

PumpResult_t Pump_Start(void)
{
  return pump_result(SwitchedOutput_Set(&output, true));
}

PumpResult_t Pump_Stop(void)
{
#if MCV_FLUID_COMMISSIONED
  SwitchedOutputResult_t result = SwitchedOutput_Set(&output, false);
  if (result == SWITCH_OUTPUT_NOT_INITIALIZED && Pump_GetStatus() == PUMP_FAULT) return PUMP_IO_ERROR;
  return pump_result(result);
#else
  return PUMP_NOT_ENABLED;
#endif
}

PumpStatus_t Pump_GetStatus(void)
{
  switch (SwitchedOutput_GetState(&output)) {
    case SWITCH_OUTPUT_OFF: return PUMP_OFF;
    case SWITCH_OUTPUT_ON: return PUMP_ON;
    case SWITCH_OUTPUT_FAULT: return PUMP_FAULT;
    default: return PUMP_UNKNOWN;
  }
}

PumpCapability_t Pump_GetCapability(void) { return PUMP_CAP_ON_OFF; }
