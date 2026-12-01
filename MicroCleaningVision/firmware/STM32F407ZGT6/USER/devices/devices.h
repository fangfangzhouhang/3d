/*
 * Foreground device shutdown interface for the software interlock.
 * The fluid pair follows its downstream-valve shutdown policy.
 */
#ifndef MCV_DEVICES_H
#define MCV_DEVICES_H

#include "fluid_types.h"
#include "pressure_feedback.h"

typedef enum {
  DEVICES_OUTPUT_NOT_ENABLED,
  DEVICES_READY,
  DEVICES_INIT_FAILED,
  DEVICES_SAFE_OUTPUT_APPLIED,
  DEVICES_SHUTDOWN_FAILED
} DevicesResult_t;

typedef enum { DEVICE_FEATURE_NOT_ENABLED } DeviceFeature;
typedef struct {
  PumpResult_t pump_init;
  ValveResult_t valve_init;
  PumpStatus_t pump;
  ValveStatus_t valve;
  FluidState_t fluid;
  FluidShutdownDetails shutdown; /* Latest independent software OFF outcomes. */
  bool fluid_enabled;
  DeviceFeature air_pump, fan, buzzer;
  PressureResult_t pressure;
} DevicesStatus_t;

DevicesResult_t Devices_Init(void);
void Devices_Service(uint32_t now_ms);
void Devices_ClearFluidFault(void);
/* Aggregate result. Inspect Devices_GetStatus().shutdown for per-output detail. */
DevicesResult_t Devices_AllSafe(void);
DevicesStatus_t Devices_GetStatus(void);

#endif
