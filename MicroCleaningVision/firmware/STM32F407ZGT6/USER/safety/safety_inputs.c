/*
 * Safety and Z limit input adapter for the Stage 3.2 frozen pinout.
 * A raw low cannot detect an open circuit on an internally pulled-down pin.
 * The software validates GPIO configuration only. Physical wiring is separate.
 */
#include "safety_inputs.h"

#include "board_config.h"
#include "board_io.h"
#include "board_pins.h"
#include "safety.h"

static const BoardPin_t limit_pins[SAFETY_Z_LIMIT_COUNT] = {
  BOARD_Z_LIMIT_UP, BOARD_Z_LIMIT_DOWN
};
static const SafetySensorInstallation_t installations[SAFETY_Z_LIMIT_COUNT] = {
  (SafetySensorInstallation_t)SAFETY_Z_UP_INSTALLATION,
  (SafetySensorInstallation_t)SAFETY_Z_DOWN_INSTALLATION
};

static bool inputs_valid;
static limit_input_t limit_diagnostics[SAFETY_Z_LIMIT_COUNT];
static uint32_t debounced_triggers[SAFETY_Z_LIMIT_COUNT];
static volatile uint32_t raw_motion_stops[SAFETY_Z_LIMIT_COUNT];

static bool valid_limit(SafetyZLimit_t limit)
{
  return (unsigned)limit < SAFETY_Z_LIMIT_COUNT;
}

static bool matches_input_config(BoardPin_t pin, uint32_t pull)
{
  uint16_t mask = pin.pin;
  uint32_t shift = 0u;
  if (pin.port == 0 || mask == 0u || (mask & (mask - 1u)) != 0u) {
    return false;
  }
  while ((mask & 1u) == 0u) {
    mask >>= 1u;
    shift += 2u;
  }
  return ((pin.port->MODER >> shift) & 3u) == 0u &&
         ((pin.port->PUPDR >> shift) & 3u) == pull;
}

bool SafetyInputs_Init(void)
{
  unsigned i;
  const BoardPin_t power = BOARD_MOTOR_POWER;
  inputs_valid = matches_input_config(power, GPIO_PULLUP);
  for (i = 0; i < SAFETY_Z_LIMIT_COUNT; ++i) {
    inputs_valid = matches_input_config(limit_pins[i], GPIO_PULLDOWN) && inputs_valid;
    limit_input_init(&limit_diagnostics[i], BOARD_Z_LIMIT_ACTIVE_HIGH != 0u,
                     SAFETY_Z_LIMIT_DEBOUNCE_MS);
    debounced_triggers[i] = 0u;
    raw_motion_stops[i] = 0u;
  }
  return inputs_valid;
}

SafetySensorInstallation_t SafetyInputs_ZLimitInstallation(SafetyZLimit_t limit)
{
  return valid_limit(limit) ? installations[limit] : SAFETY_SENSOR_UNKNOWN;
}

bool SafetyInputs_ZLimitRawActive(SafetyZLimit_t limit)
{
  return inputs_valid && valid_limit(limit) &&
         BoardIO_IsHigh(limit_pins[limit]) == (BOARD_Z_LIMIT_ACTIVE_HIGH != 0u);
}

void SafetyInputs_ReportZLimitFault(SafetyZLimit_t limit)
{
  if (valid_limit(limit)) {
    Safety_ReportFault(limit == SAFETY_Z_LIMIT_UP ? SAFETY_FAULT_Z_LIMIT_UP : SAFETY_FAULT_Z_LIMIT_DOWN);
  }
}

void SafetyInputs_RecordZLimitStop(SafetyZLimit_t limit)
{
  if (valid_limit(limit)) {
    ++raw_motion_stops[limit];
    SafetyInputs_ReportZLimitFault(limit);
  }
}

void SafetyInputs_Service(uint32_t now_ms)
{
  unsigned i;
  for (i = 0; i < SAFETY_Z_LIMIT_COUNT; ++i) {
    if (installations[i] == SAFETY_SENSOR_PRESENT) {
      if (limit_input_sample(&limit_diagnostics[i], inputs_valid,
                             BoardIO_IsHigh(limit_pins[i]), now_ms) == LIMIT_INPUT_TRIGGER_EDGE) {
        ++debounced_triggers[i];
      }
    }
  }
}

SafetyZLimitStatus_t SafetyInputs_GetZLimitStatus(SafetyZLimit_t limit)
{
  SafetyZLimitStatus_t status = {
    SAFETY_SENSOR_UNKNOWN, false, false, LIMIT_INPUT_UNKNOWN, 0u, 0u
  };
  if (valid_limit(limit)) {
    status.installation = installations[limit];
    status.raw_valid = inputs_valid;
    status.raw_high = inputs_valid && BoardIO_IsHigh(limit_pins[limit]);
    status.debounced_state = limit_diagnostics[limit].state;
    status.debounced_triggers = debounced_triggers[limit];
    status.raw_motion_stops = raw_motion_stops[limit];
  }
  return status;
}
