#ifndef MCV_PROTOCOL_COMPAT_H
#define MCV_PROTOCOL_COMPAT_H

#include "protocol_types.h"

/* Wire formatters append CRLF as requested by the individual format. */
void ProtocolCompat_Write(ProtocolReply *reply, const char *format, ...);
void ProtocolCompat_Error(const ProtocolRequest *request, ProtocolResult result,
                          const char *detail, ProtocolReply *reply);
void ProtocolCompat_Status(ProtocolReply *reply);
const char *ProtocolCompat_Direction(MotionDirection_t direction);

#endif
