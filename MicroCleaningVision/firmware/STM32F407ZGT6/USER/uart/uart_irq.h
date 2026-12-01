#ifndef MCV_UART_IRQ_H
#define MCV_UART_IRQ_H

#include "usart.h"

static inline uint32_t UartIrq_Save(void)
{
  uint32_t state = __get_PRIMASK();
  __disable_irq();
  return state;
}

static inline void UartIrq_Restore(uint32_t state)
{
  __set_PRIMASK(state);
}

#endif
