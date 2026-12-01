#ifndef MCV_SWITCHED_OUTPUT_H
#define MCV_SWITCHED_OUTPUT_H

#include "board_io.h"

typedef enum {
  SWITCH_OUTPUT_OK,
  SWITCH_OUTPUT_ALREADY,
  SWITCH_OUTPUT_NOT_INITIALIZED,
  SWITCH_OUTPUT_BAD_CONFIG,
  SWITCH_OUTPUT_READBACK_ERROR,
  SWITCH_OUTPUT_BLOCKED
} SwitchedOutputResult_t;

typedef enum {
  SWITCH_OUTPUT_UNKNOWN,
  SWITCH_OUTPUT_OFF,
  SWITCH_OUTPUT_ON,
  SWITCH_OUTPUT_FAULT
} SwitchedOutputState_t;

typedef struct {
  BoardPin_t pin;
  bool active_high;
  bool initialized;
  SwitchedOutputState_t state;
} SwitchedOutput;

/* Foreground API. CubeMX supplies the GPIO mode and inactive startup level. */
SwitchedOutputResult_t SwitchedOutput_Init(SwitchedOutput *output, BoardPin_t pin, bool active_high);
SwitchedOutputResult_t SwitchedOutput_Set(SwitchedOutput *output, bool active);
/* State reflects the command and its ODR readback. */
SwitchedOutputState_t SwitchedOutput_GetState(const SwitchedOutput *output);

#endif
