#ifndef MCV_PROTOCOL_TYPES_H
#define MCV_PROTOCOL_TYPES_H

#include "motion_types.h"
#include <stddef.h>

#define PROTOCOL_LINE_CAP 64u
#define PROTOCOL_REPLY_CAP 128u
#define PROTOCOL_ID_CAP 33u

typedef enum {
  CMD_NONE, CMD_HELLO, CMD_MOVEXY, CMD_READXY, CMD_PULSE, CMD_READ,
  CMD_SPEED, CMD_STOP, CMD_PULSEZ, CMD_READZ, CMD_ARM, CMD_DISARM, CMD_CLEAR,
  CMD_TO_NEEDLE, CMD_TO_SCOPE, CMD_MOVE, CMD_PUMP_ON, CMD_PUMP_OFF,
  CMD_MCV_PING, CMD_MCV_STATUS, CMD_MCV_PUMP, CMD_MCV_STOP, CMD_MCV_TXSTAT, CMD_MCV_INFO, CMD_MCV_DIAG
} ProtocolCommand;

typedef enum {
  PROTOCOL_OK, PROTOCOL_BAD_COMMAND, PROTOCOL_BAD_ARGUMENT, PROTOCOL_OUT_OF_RANGE,
  PROTOCOL_BUSY, PROTOCOL_SAFETY_BLOCKED, PROTOCOL_LIMIT_TRIGGERED,
  PROTOCOL_LIMIT_UNAVAILABLE, PROTOCOL_HARDWARE_FAULT, PROTOCOL_DISABLED
} ProtocolResult;

typedef struct {
  ProtocolCommand command;
  ProtocolResult result;
  const char *error;
  bool mcv1;
  uint32_t count[2];
  MotionDirection_t direction[2];
  bool software_down;
  uint32_t z_before, z_floor, z_cap;
  char action_id[PROTOCOL_ID_CAP];
} ProtocolRequest;

typedef struct {
  char data[PROTOCOL_REPLY_CAP];
  size_t size;
} ProtocolReply;

#endif
