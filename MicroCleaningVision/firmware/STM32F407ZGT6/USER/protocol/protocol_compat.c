#include "protocol_compat.h"
#include "devices.h"
#include "safety.h"
#include <stdarg.h>
#include <stdio.h>

void ProtocolCompat_Write(ProtocolReply *reply, const char *format, ...)
{
  va_list args;
  int size;
  va_start(args, format);
  size = vsnprintf(reply->data, sizeof(reply->data), format, args);
  va_end(args);
  reply->size = (size > 0 && (size_t)size < sizeof(reply->data)) ? (size_t)size : 0u;
}

void ProtocolCompat_Error(const ProtocolRequest *request, ProtocolResult result,
                          const char *detail, ProtocolReply *reply)
{
  const char *code = detail;
  if (code == NULL) {
    switch (result) {
      case PROTOCOL_BUSY: code = "BUSY"; break;
      case PROTOCOL_SAFETY_BLOCKED: code = "ARM_REQUIRED"; break;
      case PROTOCOL_LIMIT_TRIGGERED:
      case PROTOCOL_LIMIT_UNAVAILABLE: code = "Z_LIMIT"; break;
      case PROTOCOL_HARDWARE_FAULT: code = "FAULT"; break;
      case PROTOCOL_DISABLED: code = "NOT_ENABLED"; break;
      default: code = "BAD_CMD"; break;
    }
  }
  if (request->mcv1) {
    ProtocolCompat_Write(reply, "MCV1|ERR|%s|%s\r\n",
                         request->action_id[0] == '\0' ? "SYSTEM" : request->action_id, code);
  } else {
    ProtocolCompat_Write(reply, "ERR: %s\r\n", code);
  }
}

void ProtocolCompat_Status(ProtocolReply *reply)
{
  SafetyStatus_t status = Safety_GetStatus();
  DevicesStatus_t devices = Devices_GetStatus();
  const char *pump = "NOT_ENABLED";
  const char *valve = "NOT_ENABLED";
  const char *fluid;
  const char *state;
  switch (status.state) {
    case SAFETY_DISARMED: state = "DISARMED"; break;
    case SAFETY_AUTHORIZED: state = "AUTHORIZED"; break;
    case SAFETY_EXECUTING: state = "EXECUTING"; break;
    case SAFETY_FAULT_LATCHED: state = "FAULT_LATCHED"; break;
    default: state = "UNINITIALIZED"; break;
  }
  /* No hardware emergency-stop feedback is assigned. */
  if (devices.fluid_enabled) {
    switch (devices.pump) {
      case PUMP_OFF: pump = "OFF"; break;
      case PUMP_ON: pump = "ON"; break;
      case PUMP_FAULT: pump = "FAULT"; break;
      default: pump = "UNKNOWN"; break;
    }
    switch (devices.valve) {
      case VALVE_CLOSED: valve = "CLOSED"; break;
      case VALVE_OPEN: valve = "OPEN"; break;
      case VALVE_FAULT: valve = "FAULT"; break;
      default: valve = "UNKNOWN"; break;
    }
  } else if (devices.pump_init == PUMP_IO_ERROR || devices.valve_init == VALVE_IO_ERROR) {
    pump = "FAULT";
    valve = devices.valve_init == VALVE_IO_ERROR ? "FAULT" : "UNKNOWN";
  }
  switch (devices.fluid) {
    case FLUID_IDLE: fluid = "IDLE"; break;
    case FLUID_PREPARE: fluid = "PREPARE"; break;
    case FLUID_RUNNING: fluid = "RUNNING"; break;
    case FLUID_STOPPING: fluid = "STOPPING"; break;
    default: fluid = "FAULT"; break;
  }
  ProtocolCompat_Write(reply,
                       "MCV1|STATUS|ESTOP=UNKNOWN|PUMP=%s|SAFETY=%s|FAULTS=%08lX|VALVE=%s|FLUID=%s|LAST=%08lX\r\n",
                       pump, state, (unsigned long)status.faults, valve, fluid, (unsigned long)status.last_fault);
}

const char *ProtocolCompat_Direction(MotionDirection_t direction)
{
  switch (direction) {
    case MOTION_UP: return "UP";
    case MOTION_DOWN: return "DOWN";
    case MOTION_REV: return "REV";
    default: return "FWD";
  }
}
