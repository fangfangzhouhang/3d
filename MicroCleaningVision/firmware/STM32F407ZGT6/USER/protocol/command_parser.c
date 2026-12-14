#include "command_parser.h"
#include <string.h>

static bool number(const char *s, uint32_t *out)
{
  uint32_t n = 0u;
  if (*s == '\0') return false;
  for (; *s != '\0'; ++s) {
    uint32_t digit;
    if (*s < '0' || *s > '9') return false;
    digit = (uint32_t)(*s - '0');
    if (n > (UINT32_MAX - digit) / 10u) return false;
    n = n * 10u + digit;
  }
  *out = n;
  return true;
}

static bool direction(const char *s, bool z, MotionDirection_t *out)
{
  if (strcmp(s, z ? "UP" : "FWD") == 0) {
    *out = z ? MOTION_UP : MOTION_FWD;
  } else if (strcmp(s, z ? "DOWN" : "REV") == 0) {
    *out = z ? MOTION_DOWN : MOTION_REV;
  } else {
    return false;
  }
  return true;
}

static bool valid_id(const char *s)
{
  size_t i, n = strlen(s);
  if (n == 0u || n >= PROTOCOL_ID_CAP) return false;
  for (i = 0u; i < n; ++i) {
    char c = s[i];
    if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
          (c >= '0' && c <= '9') || c == '-' || c == '_')) return false;
  }
  return true;
}

static void parse_mcv(char *line, ProtocolRequest *r)
{
  char *fields[4];
  char *next = line;
  unsigned n = 0u;
  r->mcv1 = true;
  r->error = "BAD_FORMAT";
  while (next != NULL && n < 4u) {
    fields[n++] = next;
    next = strchr(next, '|');
    if (next != NULL) *next++ = '\0';
  }
  if (next != NULL) return;
  if (n == 2u) {
    if (strcmp(fields[1], "PING") == 0) r->command = CMD_MCV_PING;
    else if (strcmp(fields[1], "STATUS") == 0) r->command = CMD_MCV_STATUS;
    else if (strcmp(fields[1], "STOP") == 0) r->command = CMD_MCV_STOP;
    else if (strcmp(fields[1], "TXSTAT") == 0) r->command = CMD_MCV_TXSTAT;
    else if (strcmp(fields[1], "INFO") == 0) r->command = CMD_MCV_INFO;
    else if (strcmp(fields[1], "DIAG") == 0) r->command = CMD_MCV_DIAG;
    else return;
  } else if (n == 4u && strcmp(fields[1], "PUMP") == 0 && valid_id(fields[2])) {
    r->command = CMD_MCV_PUMP;
    strcpy(r->action_id, fields[2]);
    if (!number(fields[3], &r->count[0])) {
      r->result = PROTOCOL_BAD_ARGUMENT;
      r->error = "BAD_DURATION";
      return;
    }
    if (r->count[0] < 100u || r->count[0] > 2000u) {
      r->result = PROTOCOL_OUT_OF_RANGE;
      r->error = "BAD_DURATION";
      return;
    }
  } else {
    return;
  }
  r->result = PROTOCOL_OK;
}

static void bad_argument(ProtocolRequest *r, const char *error)
{
  r->result = PROTOCOL_BAD_ARGUMENT;
  r->error = error;
}

ProtocolRequest CommandParser_Parse(const char *line)
{
  static const struct { const char *name; ProtocolCommand command; } exact[] = {
    { "HELLO", CMD_HELLO }, { "READXY", CMD_READXY }, { "READ", CMD_READ },
    { "STOP", CMD_STOP }, { "READZ", CMD_READZ }, { "ARM", CMD_ARM },
    { "DISARM", CMD_DISARM }, { "CLEAR", CMD_CLEAR },
    { "TO_NEEDLE", CMD_TO_NEEDLE }, { "TO_SCOPE", CMD_TO_SCOPE },
    { "PUMP ON", CMD_PUMP_ON }, { "PUMP OFF", CMD_PUMP_OFF }
  };
  ProtocolRequest r = { .command = CMD_NONE, .result = PROTOCOL_BAD_COMMAND, .error = "BAD_CMD" };
  char copy[PROTOCOL_LINE_CAP];
  char *arg[6], *s;
  unsigned n = 0u;
  size_t i, length = strlen(line);
  if (length >= sizeof(copy)) {
    r.error = "LINE_TOO_LONG";
    return r;
  }
  for (i = 0u; i < sizeof(exact) / sizeof(exact[0]); ++i) {
    if (strcmp(line, exact[i].name) == 0) {
      r.command = exact[i].command;
      r.result = PROTOCOL_OK;
      return r;
    }
  }
  memcpy(copy, line, length + 1u);
  if (strncmp(copy, "MCV1|", 5u) == 0) {
    parse_mcv(copy, &r);
    return r;
  }
  s = copy;
  while (*s != '\0') {
    while (*s == ' ' || *s == '\t') ++s;
    if (*s == '\0') break;
    /* A malformed extension must not leave an unused grant behind. */
    if (n == 3u && strcmp(arg[0], "PULSEZ") == 0) r.software_down = true;
    if (n == 6u) return r;
    arg[n++] = s;
    while (*s != '\0' && *s != ' ' && *s != '\t') ++s;
    if (*s != '\0') *s++ = '\0';
  }
  if (n == 0u) return r;

  if (strcmp(arg[0], "MOVEXY") == 0) {
    r.command = CMD_MOVEXY;
    if (n != 5u || !number(arg[1], &r.count[0]) || !direction(arg[2], false, &r.direction[0]) ||
        !number(arg[3], &r.count[1]) || !direction(arg[4], false, &r.direction[1])) {
      bad_argument(&r, "BAD_MOVEXY");
      return r;
    }
  } else if (strcmp(arg[0], "SPEED") == 0 && n == 2u) {
    r.command = CMD_SPEED;
    if (!number(arg[1], &r.count[0])) {
      bad_argument(&r, "BAD_SPEED");
      return r;
    }
    if (r.count[0] < 10u) r.count[0] = 10u;
    if (r.count[0] > 20000u) r.count[0] = 20000u;
    r.result = PROTOCOL_OK;
    return r;
  } else if (strcmp(arg[0], "PULSEZ") == 0 && n == 6u) {
    /* PULSEZ N DOWN Z FLOOR CAP. Never infer permission from a legacy line. */
    r.command = CMD_PULSEZ;
    if (strcmp(arg[2], "DOWN") != 0 || !number(arg[1], &r.count[0]) ||
        !number(arg[3], &r.z_before) || !number(arg[4], &r.z_floor) || !number(arg[5], &r.z_cap)) {
      bad_argument(&r, "BAD_PULSEZ");
      return r;
    }
    r.direction[0] = MOTION_DOWN;
  } else if ((strcmp(arg[0], "PULSE") == 0 || strcmp(arg[0], "PULSEZ") == 0) &&
             (n == 2u || n == 3u)) {
    bool z = strcmp(arg[0], "PULSEZ") == 0;
    r.command = z ? CMD_PULSEZ : CMD_PULSE;
    r.direction[0] = z ? MOTION_UP : MOTION_FWD;
    if (!number(arg[1], &r.count[0]) || (n == 3u && !direction(arg[2], z, &r.direction[0]))) {
      bad_argument(&r, z ? "BAD_PULSEZ" : "BAD_PULSE");
      return r;
    }
  } else if (strcmp(arg[0], "MOVE") == 0 && n == 2u) {
    r.command = CMD_MOVE;
    r.direction[0] = MOTION_FWD;
    if (!number(arg[1], &r.count[0])) {
      bad_argument(&r, "BAD_MOVE");
      return r;
    }
  } else {
    return r;
  }

  if (r.command != CMD_MOVEXY && r.count[0] == 0u) bad_argument(&r, "N=0");
  else if (r.count[0] > 20000u || r.count[1] > 20000u) {
    r.result = PROTOCOL_OUT_OF_RANGE;
    r.error = "N>20000";
  } else {
    r.result = PROTOCOL_OK;
  }
  return r;
}
