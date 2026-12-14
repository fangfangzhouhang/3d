#include "command_dispatch.h"
#include "app.h"
#include "uart_rx.h"
#include "uart_tx.h"

#include "devices.h"
#include "fluid_controller.h"
#include "fluid_config.h"
#include "motion.h"
#include "protocol_compat.h"
#include "safety.h"
#include <string.h>

#define NEEDLE_OFFSET_STEPS 7680u
#define COMPLETED_CAP 8u

static char active_id[PROTOCOL_ID_CAP];
static char completed[COMPLETED_CAP][PROTOCOL_ID_CAP];
static unsigned completed_next;
static bool legacy_start_wait, legacy_stop_wait, mcv_cancelled;
static bool step_stop_wait, mcv_stop_wait;

void CommandDispatch_Init(void)
{
  active_id[0] = '\0';
  memset(completed, 0, sizeof(completed));
  completed_next = 0u;
  legacy_start_wait = false;
  legacy_stop_wait = false;
  mcv_cancelled = false;
  step_stop_wait = false;
  mcv_stop_wait = false;
}

static void fluid_error(const ProtocolRequest *r, FluidResult_t result, ProtocolReply *reply)
{
  ProtocolResult code = PROTOCOL_HARDWARE_FAULT;
  const char *detail = r->mcv1 ? "INTERNAL" : NULL;
  if (result == FLUID_NOT_ENABLED) {
    code = PROTOCOL_DISABLED;
    detail = NULL;
  } else if (result == FLUID_BUSY) {
    code = PROTOCOL_BUSY;
    detail = NULL;
  } else if (result == FLUID_BLOCKED) {
    code = PROTOCOL_SAFETY_BLOCKED;
    detail = Safety_GetStatus().state == SAFETY_FAULT_LATCHED ?
             (r->mcv1 ? "INTERNAL" : "FAULT") : "ARM_REQUIRED";
  } else if (result == FLUID_BAD_DURATION) {
    code = PROTOCOL_BAD_ARGUMENT;
    detail = "BAD_DURATION";
  }
  ProtocolCompat_Error(r, code, detail, reply);
}

static void start_fluid(const ProtocolRequest *r, ProtocolReply *reply)
{
  FluidResult_t result;
  if (r->mcv1) {
    unsigned i;
    if (strcmp(r->action_id, active_id) == 0 && !mcv_cancelled &&
        Fluid_GetState() != FLUID_FAULT) {
      ProtocolCompat_Write(reply, "MCV1|ACK|%s\r\n", active_id);
      return;
    }
    for (i = 0u; i < COMPLETED_CAP; ++i) {
      if (strcmp(r->action_id, completed[i]) == 0) {
        ProtocolCompat_Write(reply, "MCV1|DONE|%s\r\n", r->action_id);
        return;
      }
    }
  }
  if (active_id[0] != '\0' || legacy_start_wait || legacy_stop_wait) {
    fluid_error(r, FLUID_BUSY, reply);
    return;
  }
  result = Fluid_Start(r->mcv1 ? r->count[0] : FLUID_LEGACY_DURATION_MS);
  if (result != FLUID_OK) {
    fluid_error(r, result, reply);
  } else if (r->mcv1) {
    strcpy(active_id, r->action_id);
    mcv_cancelled = false;
    ProtocolCompat_Write(reply, "MCV1|ACK|%s\r\n", active_id);
  } else {
    legacy_start_wait = true;
  }
}

static void stop_fluid(const ProtocolRequest *r, ProtocolReply *reply)
{
  FluidResult_t result;
  if (legacy_stop_wait) {
    fluid_error(r, FLUID_BUSY, reply);
    return;
  }
  result = Fluid_Stop();
  if (result != FLUID_OK) {
    fluid_error(r, result, reply);
  } else {
    mcv_cancelled = active_id[0] != '\0';
    if (Fluid_GetState() == FLUID_STOPPING) legacy_stop_wait = true;
    else ProtocolCompat_Write(reply, "PUMP_OFF\r\n");
  }
}

bool CommandDispatch_TakeFluidReply(ProtocolReply *reply)
{
  FluidState_t state = Fluid_GetState();
  if (mcv_stop_wait || step_stop_wait) return false;
  if (legacy_start_wait && state != FLUID_PREPARE) {
    legacy_start_wait = false;
    ProtocolCompat_Write(reply, state == FLUID_RUNNING ? "PUMP_ON\r\n" :
                         (state == FLUID_FAULT ? "ERR: FAULT\r\n" : "ERR: STOPPED\r\n"));
  } else if (legacy_stop_wait && (state == FLUID_IDLE || state == FLUID_FAULT)) {
    legacy_stop_wait = false;
    ProtocolCompat_Write(reply, state == FLUID_IDLE ? "PUMP_OFF\r\n" : "ERR: FAULT\r\n");
  } else if (active_id[0] != '\0' && (state == FLUID_IDLE || state == FLUID_FAULT)) {
    if (state == FLUID_IDLE && !mcv_cancelled) {
      strcpy(completed[completed_next], active_id);
      completed_next = (completed_next + 1u) % COMPLETED_CAP;
      ProtocolCompat_Write(reply, "MCV1|DONE|%s\r\n", active_id);
    } else {
      ProtocolCompat_Write(reply, "MCV1|ERR|%s|%s\r\n", active_id,
                           state == FLUID_FAULT ? "INTERNAL" : "STOPPED");
    }
    active_id[0] = '\0';
  } else {
    return false;
  }
  return true;
}

/* All serial start requests share this policy. XY may start together, and
 * neither group may start or replace a move while either group is active. */
static bool motion_groups_idle(void)
{
  bool xy_busy = Motion_IsBusy(MOTION_X) || Motion_IsBusy(MOTION_Y);
  bool z_busy = Motion_IsBusy(MOTION_Z);
  return !xy_busy && !z_busy;
}

static void finish_stop(bool failed, bool ack_stop, bool done_stop, bool step_done,
                        const char *extra, ProtocolReply *reply)
{
  const char *ack = ack_stop && !failed ? "MCV1|ACK|STOP\r\n" : "";
  const char *done = !done_stop ? "" : (failed ? "MCV1|ERR|STOP|INTERNAL\r\n" : "MCV1|DONE|STOP\r\n");
  const char *step = !step_done ? "" : (failed ? "ERR: FAULT\r\n" : "STEP_STOPPED\r\n");
  const char *legacy_on = !legacy_start_wait ? "" : (failed ? "ERR: FAULT\r\n" : "ERR: STOPPED\r\n");
  const char *legacy_off = !legacy_stop_wait ? "" : (failed ? "ERR: FAULT\r\n" : "PUMP_OFF\r\n");
  if (active_id[0] != '\0') {
    ProtocolCompat_Write(reply, "MCV1|ERR|%s|%s\r\n%s%s%s%s%s%s", active_id,
                         failed ? "INTERNAL" : "STOPPED", legacy_on, legacy_off, ack, done, step, extra);
  } else {
    ProtocolCompat_Write(reply, "%s%s%s%s%s%s", legacy_on, legacy_off, ack, done, step, extra);
  }
  active_id[0] = '\0';
  legacy_start_wait = false;
  legacy_stop_wait = false;
  mcv_stop_wait = false;
  step_stop_wait = false;
}

bool CommandDispatch_TakeStopReply(ProtocolReply *reply)
{
  FluidState_t state = Fluid_GetState();
  if ((!mcv_stop_wait && !step_stop_wait) || (state != FLUID_IDLE && state != FLUID_FAULT)) {
    return false;
  }
  finish_stop(state == FLUID_FAULT, false, mcv_stop_wait, step_stop_wait, "", reply);
  return true;
}

static void stop_all(ProtocolCommand kind, ProtocolReply *reply)
{
  FluidResult_t result;
  bool mcv = kind == CMD_MCV_STOP;
  bool step = kind == CMD_STOP;
  const char *extra = kind == CMD_NONE ? "ERR: LINE_TOO_LONG\r\n" : "";
  Safety_DisarmMotion();
  Motion_StopAll();
  result = Fluid_Stop();
  if (kind == CMD_DISARM) {
    extra = Safety_GetStatus().state == SAFETY_FAULT_LATCHED ? "ERR: FAULT\r\n" : "DISARMED\r\n";
  }
  if (result == FLUID_OK && Fluid_GetState() == FLUID_STOPPING) {
    mcv_stop_wait = mcv_stop_wait || mcv;
    step_stop_wait = step_stop_wait || step;
    mcv_cancelled = active_id[0] != '\0';
    ProtocolCompat_Write(reply, "%s%s", mcv ? "MCV1|ACK|STOP\r\n" : "", extra);
  } else {
    bool failed = result != FLUID_OK && result != FLUID_NOT_ENABLED;
    finish_stop(failed, mcv, mcv || mcv_stop_wait, step || step_stop_wait, extra, reply);
  }
}

void CommandDispatch_RejectLine(bool too_long, ProtocolReply *reply)
{
  if (too_long) stop_all(CMD_NONE, reply);
  else ProtocolCompat_Write(reply, "ERR: BAD_CMD\r\n");
}

static ProtocolResult motion_result(MotionResult_t result)
{
  switch (result) {
    case MOTION_OK: return PROTOCOL_OK;
    case MOTION_BUSY: return PROTOCOL_BUSY;
    case MOTION_LIMIT_TRIGGERED: return PROTOCOL_LIMIT_TRIGGERED;
    case MOTION_LIMIT_UNAVAILABLE: return PROTOCOL_LIMIT_UNAVAILABLE;
    case MOTION_SAFETY_BLOCKED:
      return Safety_GetStatus().state == SAFETY_FAULT_LATCHED ?
             PROTOCOL_HARDWARE_FAULT : PROTOCOL_SAFETY_BLOCKED;
    case MOTION_INVALID_ARGUMENT: return PROTOCOL_BAD_ARGUMENT;
    default: return PROTOCOL_HARDWARE_FAULT;
  }
}

static void start_motion(const ProtocolRequest *r, ProtocolReply *reply)
{
  ProtocolResult result;
  MotionResult_t started;
  bool offset = r->command == CMD_TO_NEEDLE || r->command == CMD_TO_SCOPE;
  bool z = r->command == CMD_PULSEZ;
  if (Safety_IsExecuting()) {
    ProtocolCompat_Error(r, PROTOCOL_BUSY, NULL, reply);
    return;
  }
  if (Safety_CheckMotionPermit() != SAFETY_PERMIT_GRANTED) {
    result = Safety_GetStatus().state == SAFETY_FAULT_LATCHED ?
             PROTOCOL_HARDWARE_FAULT : PROTOCOL_SAFETY_BLOCKED;
    ProtocolCompat_Error(r, result,
                         result == PROTOCOL_SAFETY_BLOCKED && !Safety_MotorPower().present
                           ? "POWER_OFF" : NULL, reply);
    return;
  }
  if (!motion_groups_idle() || Fluid_GetState() != FLUID_IDLE) {
    ProtocolCompat_Error(r, PROTOCOL_BUSY, NULL, reply);
    return;
  }
  if (offset || r->command == CMD_MOVEXY) {
    uint32_t x = offset ? 0u : r->count[0];
    uint32_t y = offset ? NEEDLE_OFFSET_STEPS : r->count[1];
    MotionDirection_t dx = offset ? MOTION_FWD : r->direction[0];
    MotionDirection_t dy = offset ? (r->command == CMD_TO_SCOPE ? MOTION_REV : MOTION_FWD) : r->direction[1];
    if (x == 0u && y == 0u) started = MOTION_OK;
    else started = Motion_StartXY(x, dx, y, dy);
    result = motion_result(started);
    if (result == PROTOCOL_OK) {
      ProtocolCompat_Write(reply, "STEP2_START X=%lu %s Y=%lu %s\r\n",
                           (unsigned long)x, ProtocolCompat_Direction(dx),
                           (unsigned long)y, ProtocolCompat_Direction(dy));
    }
  } else {
    started = z && r->software_down
                ? Motion_StartBoundedDown(r->count[0], r->z_before, r->z_floor, r->z_cap)
                : Motion_StartAxis(z ? MOTION_Z : MOTION_X, r->count[0], r->direction[0]);
    if (r->software_down && started == MOTION_Z_REFERENCE) {
      ProtocolCompat_Error(r, PROTOCOL_LIMIT_UNAVAILABLE, "Z_REFERENCE", reply);
      return;
    }
    result = r->software_down && started == MOTION_LIMIT_TRIGGERED
               ? PROTOCOL_HARDWARE_FAULT : motion_result(started);
    if (result == PROTOCOL_OK) {
      if (r->command == CMD_MOVE) {
        ProtocolCompat_Write(reply, "STEP_MOVE N=%lu\r\n", (unsigned long)r->count[0]);
      } else {
        ProtocolCompat_Write(reply, z ? "STEPZ_START N=%lu %s\r\n" : "STEP_START N=%lu %s\r\n",
                             (unsigned long)r->count[0], ProtocolCompat_Direction(r->direction[0]));
      }
    }
  }
  if (result != PROTOCOL_OK) ProtocolCompat_Error(r, result, NULL, reply);
}

static void read_motion(ProtocolCommand command, ProtocolReply *reply)
{
  MotionStatus_t x, y, z;
  if (command == CMD_READZ) {
    MotionLimits_t limit = Motion_GetLimits();
    if (Motion_GetStatus(MOTION_Z, &z)) {
      /* A loss between snapshots must not accompany BUSY=0 with stale power. */
      SafetyMotorPower_t power = Safety_MotorPower();
      ProtocolCompat_Write(reply, "Z UP=%u DOWN=%u SENT=%lu BUSY=%u POWER=%u LOSS=%lu\r\n",
                           limit.z_up ? 1u : 0u, limit.z_down ? 1u : 0u,
                           (unsigned long)z.completed_pulses, z.busy ? 1u : 0u,
                           power.present ? 1u : 0u, (unsigned long)power.losses);
      return;
    }
  } else if (Motion_GetStatus(MOTION_X, &x)) {
    unsigned long sent = (unsigned long)x.completed_pulses;
    if (command == CMD_READ) {
      ProtocolCompat_Write(reply, "STEP_SENT=%lu BUSY=%u\r\n", sent, x.busy ? 1u : 0u);
      return;
    }
    if (Motion_GetStatus(MOTION_Y, &y)) {
      ProtocolCompat_Write(reply, "STEP2 X=%lu BX=%u Y=%lu BY=%u\r\n",
                           sent, x.busy ? 1u : 0u,
                           (unsigned long)y.completed_pulses, y.busy ? 1u : 0u);
      return;
    }
  }
  ProtocolCompat_Write(reply, "ERR: FAULT\r\n");
}

void CommandDispatch_Execute(const ProtocolRequest *r, ProtocolReply *reply)
{
  reply->size = 0u;
  if (r->result != PROTOCOL_OK) {
    ProtocolCompat_Error(r, r->result, r->error, reply);
    return;
  }
  switch (r->command) {
    case CMD_HELLO: ProtocolCompat_Write(reply, "STEP_OK v0.3\r\n"); break;
    case CMD_READ:
    case CMD_READXY:
    case CMD_READZ: read_motion(r->command, reply); break;
    case CMD_PULSE:
    case CMD_PULSEZ:
    case CMD_MOVEXY:
    case CMD_MOVE:
    case CMD_TO_NEEDLE:
    case CMD_TO_SCOPE: start_motion(r, reply); break;
    case CMD_SPEED:
      if (Safety_GetStatus().state == SAFETY_FAULT_LATCHED || Motion_SetSpeed(r->count[0]) != MOTION_OK) {
        ProtocolCompat_Error(r, PROTOCOL_HARDWARE_FAULT, NULL, reply);
      } else {
        ProtocolCompat_Write(reply, "SPEED=%luHz OK\r\n", (unsigned long)r->count[0]);
      }
      break;
    case CMD_ARM:
      if (Safety_GetStatus().state == SAFETY_FAULT_LATCHED) {
        ProtocolCompat_Error(r, PROTOCOL_HARDWARE_FAULT, NULL, reply);
      } else if (!App_BootIdReady()) {
        ProtocolCompat_Error(r, PROTOCOL_SAFETY_BLOCKED, "BOOT_UNAVAILABLE", reply);
      } else if (!Safety_MotorPower().present) {
        ProtocolCompat_Error(r, PROTOCOL_SAFETY_BLOCKED, "POWER_OFF", reply);
      } else {
        ProtocolCompat_Write(reply, Safety_AuthorizeMotion() ? "ARMED\r\n" : "ERR: ARM_REJECTED\r\n");
      }
      break;
    case CMD_CLEAR:
      ProtocolCompat_Write(reply, Safety_ConfirmFaults() && Safety_ClearFaults() ?
                           "CLEARED\r\n" : "ERR: CLEAR_REJECTED\r\n");
      break;
    case CMD_STOP:
    case CMD_DISARM:
    case CMD_MCV_STOP:
      stop_all(r->command, reply);
      break;
    case CMD_MCV_PING: ProtocolCompat_Write(reply, "MCV1|PONG\r\n"); break;
    case CMD_MCV_INFO:
      ProtocolCompat_Write(reply, "MCV1|INFO|FW=3.3.3|BOOT=%s|CAPS=XYZ,ARM1,DISARM,%s\r\n",
                           App_GetBootId(), Fluid_IsEnabled() ? "FLUID_ON_OFF" : "FLUID_OFF");
      break;
    case CMD_MCV_DIAG: {
      const UartRxStats *rx = UartRx_GetStats();
      ProtocolCompat_Write(reply, "MCV1|DIAG|RXF=%lu|RXO=%lu|RXS=%lu|TXF=%lu\r\n",
                           (unsigned long)rx->hardware_faults, (unsigned long)rx->overruns,
                           (unsigned long)rx->start_failures,
                           (unsigned long)UartTx_GetStats()->transfer_faults);
      break;
    }
    case CMD_MCV_STATUS: ProtocolCompat_Status(reply); break;
    case CMD_MCV_PUMP:
    case CMD_PUMP_ON: start_fluid(r, reply); break;
    case CMD_PUMP_OFF: stop_fluid(r, reply); break;
    default: ProtocolCompat_Error(r, PROTOCOL_BAD_COMMAND, NULL, reply); break;
  }
}
