/* Device lifecycle and software shutdown. Pump and valve are opt-in. */
#include "devices.h"
#include "fluid_controller.h"
#include "safety.h"

static PumpResult_t pump_init = PUMP_NOT_INITIALIZED;
static ValveResult_t valve_init = VALVE_NOT_INITIALIZED;

DevicesResult_t Devices_Init(void)
{
  FluidResult_t result;
  pump_init = Pump_Init();
  valve_init = Valve_Init();
  result = Fluid_Init();
  if (result == FLUID_OK) return DEVICES_READY;
  if (result == FLUID_NOT_ENABLED) return DEVICES_OUTPUT_NOT_ENABLED;
  return DEVICES_INIT_FAILED;
}

void Devices_Service(uint32_t now_ms) { Fluid_Service(now_ms); }
void Devices_ClearFluidFault(void) { Fluid_ClearFault(); }

DevicesResult_t Devices_AllSafe(void)
{
  /* The only implemented outputs are the fluid pair. Fluid_ForceStop
   * processes both devices under the valve policy and records both results.
   * Air pump, fan and buzzer have no driver to invoke. */
  FluidResult_t result = Fluid_ForceStop(Safety_GetStatus().state == SAFETY_FAULT_LATCHED);
  if (result == FLUID_OK) return DEVICES_SAFE_OUTPUT_APPLIED;
  if (result == FLUID_NOT_ENABLED) return DEVICES_OUTPUT_NOT_ENABLED;
  return DEVICES_SHUTDOWN_FAILED;
}

DevicesStatus_t Devices_GetStatus(void)
{
  DevicesStatus_t status;
  status.pump_init = pump_init;
  status.valve_init = valve_init;
  status.pump = Pump_GetStatus();
  status.valve = Valve_GetStatus();
  status.fluid = Fluid_GetState();
  status.shutdown = Fluid_GetShutdownDetails();
  status.fluid_enabled = Fluid_IsEnabled();
  status.air_pump = DEVICE_FEATURE_NOT_ENABLED;
  status.fan = DEVICE_FEATURE_NOT_ENABLED;
  status.buzzer = DEVICE_FEATURE_NOT_ENABLED;
  status.pressure = PressureFeedback_ReadPa(0);
  return status;
}
