#include "uart_port.h"

UART_HandleTypeDef *UartPort_GetHandle(void)
{
  return &huart3;
}

bool UartPort_IsActive(const UART_HandleTypeDef *candidate)
{
  return candidate == UartPort_GetHandle();
}
