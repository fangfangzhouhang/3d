#ifndef MCV_VALVE_H
#define MCV_VALVE_H

typedef enum { VALVE_OK, VALVE_ALREADY, VALVE_NOT_INITIALIZED, VALVE_NOT_ENABLED,
               VALVE_BLOCKED, VALVE_IO_ERROR } ValveResult_t;
typedef enum { VALVE_UNKNOWN, VALVE_OPEN, VALVE_CLOSED, VALVE_FAULT } ValveStatus_t;

/* Foreground device API. OPEN/CLOSED describe software command state.
 * Normal actions use FluidController to avoid closing against a running pump. */
ValveResult_t Valve_Init(void);
ValveResult_t Valve_Open(void);
ValveResult_t Valve_Close(void);
ValveStatus_t Valve_GetStatus(void);

#endif
