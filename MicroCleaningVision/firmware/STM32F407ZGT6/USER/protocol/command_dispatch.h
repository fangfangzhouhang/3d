#ifndef MCV_COMMAND_DISPATCH_H
#define MCV_COMMAND_DISPATCH_H

#include "protocol_types.h"

void CommandDispatch_Init(void);
bool CommandDispatch_TakeFluidReply(ProtocolReply *reply);
bool CommandDispatch_TakeStopReply(ProtocolReply *reply);

/* All operations are foreground-only, after validation in CommandParser_Parse. */
void CommandDispatch_Execute(const ProtocolRequest *request, ProtocolReply *reply);
void CommandDispatch_RejectLine(bool too_long, ProtocolReply *reply);

#endif
