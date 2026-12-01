/*
 * Encoder extension point. The Z driver closes its own loop; the MCU has
 * no feedback from any axis. No CubeMX resources are allocated here.
 */
#include "encoder.h"

void Encoder_Init(void)
{
}

bool Encoder_GetCount(MotionAxis_t axis, int32_t *count)
{
  (void)axis;
  (void)count;
  return false;
}

bool Encoder_Reset(MotionAxis_t axis)
{
  (void)axis;
  return false;
}
