#ifndef MCV_PRESSURE_FEEDBACK_H
#define MCV_PRESSURE_FEEDBACK_H

#include <stdint.h>
typedef enum { PRESSURE_NOT_INSTALLED } PressureResult_t;
/* No pressure reading is available. Leaves the caller's value untouched. */
PressureResult_t PressureFeedback_ReadPa(int32_t *pressure_pa);

#endif
