#ifndef MCV_FLUID_TYPES_H
#define MCV_FLUID_TYPES_H

#include <stdbool.h>
#include "pump.h"
#include "valve.h"

typedef enum { FLUID_IDLE, FLUID_PREPARE, FLUID_RUNNING, FLUID_STOPPING, FLUID_FAULT } FluidState_t;
typedef enum { FLUID_OK, FLUID_NOT_INITIALIZED, FLUID_NOT_ENABLED, FLUID_BUSY,
               FLUID_BLOCKED, FLUID_BAD_DURATION, FLUID_IO_ERROR } FluidResult_t;

typedef struct {
  /* Individually reported even when overall shutdown fails. */
  PumpResult_t pump;
  ValveResult_t valve;
  /* VALVE_BLOCKED with this flag means no close command was issued. */
  bool valve_held_for_pump;
} FluidShutdownDetails;

#endif
