#include "pressure_feedback.h"

PressureResult_t PressureFeedback_ReadPa(int32_t *pressure_pa)
{
  (void)pressure_pa;
  return PRESSURE_NOT_INSTALLED;
}
