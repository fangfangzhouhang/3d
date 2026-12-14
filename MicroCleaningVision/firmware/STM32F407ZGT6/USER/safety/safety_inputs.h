/*
 * Directional Z limit acquisition.
 * Fast reads use GPIO IDR. Debounced status is foreground diagnostics.
 */
#ifndef MCV_SAFETY_INPUTS_H
#define MCV_SAFETY_INPUTS_H

#include "limit_input.h"
#include "safety_config.h"

typedef enum {
  SAFETY_Z_LIMIT_UP,
  SAFETY_Z_LIMIT_DOWN,
  SAFETY_Z_LIMIT_COUNT,
  SAFETY_Z_LIMIT_NONE = SAFETY_Z_LIMIT_COUNT
} SafetyZLimit_t;

typedef enum {
  SAFETY_SENSOR_UNKNOWN = SAFETY_LIMIT_INSTALL_UNKNOWN,
  SAFETY_SENSOR_ABSENT = SAFETY_LIMIT_NOT_INSTALLED,
  SAFETY_SENSOR_PRESENT = SAFETY_LIMIT_INSTALLED
} SafetySensorInstallation_t;

typedef struct {
  SafetySensorInstallation_t installation;
  bool raw_valid;
  bool raw_high;
  limit_input_state_t debounced_state;
  uint32_t debounced_triggers;
  uint32_t raw_motion_stops;
} SafetyZLimitStatus_t;

/** Verify the generated input modes and pulls and initialize diagnostics.
 * Foreground at boot only, before any axis may start. Returns GPIO validity.
 */
bool SafetyInputs_Init(void);

/** Return the configured physical installation status. ISR-safe. */
SafetySensorInstallation_t SafetyInputs_ZLimitInstallation(SafetyZLimit_t limit);

/** Return the instantaneous high-active limit for UP/DOWN, or false for NONE.
 * ISR-safe. Motion must check installation independently before starting.
 */
bool SafetyInputs_ZLimitRawActive(SafetyZLimit_t limit);

/** Latch a directional software limit fault on a blocked start or raw stop.
 * Callable from foreground or the motion timer ISR.
 */
void SafetyInputs_ReportZLimitFault(SafetyZLimit_t limit);

/** Count and latch a raw stop from a motion timer ISR or masked foreground. */
void SafetyInputs_RecordZLimitStop(SafetyZLimit_t limit);

/** Sample installed Z limit inputs for diagnostics. Foreground only, during motion. */
void SafetyInputs_Service(uint32_t now_ms);

/** Return raw input, installation and debounced diagnostics. Foreground only. */
SafetyZLimitStatus_t SafetyInputs_GetZLimitStatus(SafetyZLimit_t limit);

#endif
