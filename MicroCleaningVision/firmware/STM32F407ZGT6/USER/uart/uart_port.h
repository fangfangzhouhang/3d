#ifndef MCV_UART_PORT_H
#define MCV_UART_PORT_H

#include "usart.h"

#include <stdbool.h>

/* The application owns one configured USART and its linked DMA handles. */
UART_HandleTypeDef *UartPort_GetHandle(void);
bool UartPort_IsActive(const UART_HandleTypeDef *candidate);

#endif
