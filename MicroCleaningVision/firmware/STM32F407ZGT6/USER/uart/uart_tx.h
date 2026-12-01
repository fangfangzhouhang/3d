#ifndef MCV_UART_TX_H
#define MCV_UART_TX_H

#include <stddef.h>
#include <stdbool.h>
#include <stdint.h>

#define UART_TX_FRAME_MAX 128U
#define UART_TX_NORMAL_DEPTH 64U
#define UART_TX_CRITICAL_DEPTH 4U

typedef enum {
  UART_TX_NORMAL,
  UART_TX_CRITICAL
} UartTxPriority;

typedef enum {
  UART_TX_QUEUED,
  UART_TX_FULL,
  UART_TX_INVALID
} UartTxResult;

typedef struct {
  uint32_t completed;
  uint32_t normal_full;
  uint32_t critical_full;
  uint32_t busy_waits;
  uint32_t transfer_faults;
} UartTxStats;

/* Producers and the service run in main context. Each entry owns one complete frame. */
void UartTx_Init(void);
/* Read-only capacity check. Queue ownership is foreground-only, so callers
 * may check and then enqueue without another producer taking the slot. */
bool UartTx_CanEnqueue(UartTxPriority priority);
UartTxResult UartTx_Enqueue(UartTxPriority priority, const void *data, size_t length);
void UartTx_Service(void);
const UartTxStats *UartTx_GetStats(void);
bool UartTx_IsHealthy(void);
void UartTx_NotifyHardwareFault(void);

#endif
