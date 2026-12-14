/*
 * GPIO access for the motion ISR and application.
 * Requires CubeMX GPIO initialization. No slow bus I/O or debounce here.
 */
#ifndef MCV_BOARD_IO_H
#define MCV_BOARD_IO_H

#include "main.h"
#include <stdbool.h>

typedef struct {
  GPIO_TypeDef *port;
  uint16_t pin;
} BoardPin_t;

/** Atomically set or release a configured pin. ISR-safe, including during motion.
 * pin must be an output, high selects BSRR SET; there is no return value.
 */
static inline void BoardIO_Write(BoardPin_t pin, bool high)
{
  pin.port->BSRR = high ? (uint32_t)pin.pin : ((uint32_t)pin.pin << 16u);
}

/** Sample a configured input. ISR-safe during motion; returns true for high. */
static inline bool BoardIO_IsHigh(BoardPin_t pin)
{
  return (pin.port->IDR & pin.pin) != 0u;
}

/** Read active-low PC3 power sense. Open circuit reads high (off). ISR-safe. */
bool BoardIO_MotorPowerRaw(void);

#endif
