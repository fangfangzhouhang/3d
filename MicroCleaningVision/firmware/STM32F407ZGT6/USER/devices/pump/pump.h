#ifndef MCV_PUMP_H
#define MCV_PUMP_H

typedef enum { PUMP_OK, PUMP_ALREADY, PUMP_NOT_INITIALIZED, PUMP_NOT_ENABLED,
               PUMP_BLOCKED, PUMP_IO_ERROR } PumpResult_t;
typedef enum { PUMP_UNKNOWN, PUMP_OFF, PUMP_ON, PUMP_FAULT } PumpStatus_t;
typedef enum { PUMP_CAP_ON_OFF, PUMP_CAP_SPEED_CONTROL } PumpCapability_t;

/* Foreground device API. Starts require software permission. Status is ODR
 * command state without flow feedback. Normal actions use FluidController. */
PumpResult_t Pump_Init(void);
PumpResult_t Pump_Start(void);
PumpResult_t Pump_Stop(void);
PumpStatus_t Pump_GetStatus(void);
PumpCapability_t Pump_GetCapability(void);

#endif
