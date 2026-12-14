/*
 * Live board input sampling. Depends on the frozen pin/level configuration.
 * CubeMX pulls PC3 up. The sample has no latch or debounce.
 */
#include "board_io.h"
#include "board_config.h"
#include "board_pins.h"

bool BoardIO_MotorPowerRaw(void)
{
  const BoardPin_t pin = BOARD_MOTOR_POWER;
  return BoardIO_IsHigh(pin) == (BOARD_MOTOR_POWER_ACTIVE_HIGH != 0u);
}
