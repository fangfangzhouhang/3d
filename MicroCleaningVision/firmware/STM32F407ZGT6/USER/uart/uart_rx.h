#ifndef MCV_UART_RX_H
#define MCV_UART_RX_H

#include <stdint.h>
#include <stdbool.h>

typedef enum {
  UART_RX_TOO_LONG,
  UART_RX_INVALID_BYTE
} UartRxReject;

typedef struct {
  uint32_t lines;
  uint32_t too_long;
  uint32_t invalid;
  uint32_t hardware_faults;
  uint32_t overruns;
  uint32_t start_failures;
} UartRxStats;

/* Call from the main loop. The line pointer is valid only during the callback. */
void UartRx_Init(void);
void UartRx_Service(void (*on_line)(const char *), void (*on_reject)(UartRxReject));
const UartRxStats *UartRx_GetStats(void);
bool UartRx_IsReady(void);

/* IRQ hooks. HAL still owns all USART and DMA flag clearing. */
void UartRx_CheckUartIrq(void);
void UartRx_CheckDmaIrq(void);
void UartRx_NotifyHardwareFault(void);

#endif
