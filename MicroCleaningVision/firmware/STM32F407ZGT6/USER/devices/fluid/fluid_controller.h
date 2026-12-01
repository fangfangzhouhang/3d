#ifndef MCV_FLUID_CONTROLLER_H
#define MCV_FLUID_CONTROLLER_H

#include <stdint.h>
#include "fluid_types.h"

/* Foreground-only. Devices initializes both drivers before Fluid_Init. */
FluidResult_t Fluid_Init(void);
FluidResult_t Fluid_Start(uint32_t duration_ms);
FluidResult_t Fluid_Stop(void);
FluidResult_t Fluid_ForceStop(bool safety_fault);
void Fluid_Service(uint32_t now_ms);
void Fluid_ClearFault(void);
FluidState_t Fluid_GetState(void);
bool Fluid_IsEnabled(void);
FluidShutdownDetails Fluid_GetShutdownDetails(void);

#endif
