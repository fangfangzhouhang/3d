#ifndef MCV_COMMAND_PARSER_H
#define MCV_COMMAND_PARSER_H

#include "protocol_types.h"

/* Parse one complete line without accessing hardware or application state. */
ProtocolRequest CommandParser_Parse(const char *line);

#endif
