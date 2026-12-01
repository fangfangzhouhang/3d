#include "uart_app.h"
#include "uart_rx.h"
#include "uart_tx.h"

#include "main.h"
#include "uart_port.h"

#include <string.h>

#ifndef MCV_UART_BENCH_ENABLE
#define MCV_UART_BENCH_ENABLE 0
#endif

static uint32_t led_toggle_ms;

static void handle_line(const char *line)
{
#if MCV_UART_BENCH_ENABLE
  static const char hello[] = "STEP_OK v0.3\r\n";
  static const char bad_command[] = "ERR: BAD_CMD\r\n";
  if (strcmp(line, "HELLO") == 0) {
    (void)UartTx_Enqueue(UART_TX_NORMAL, hello, sizeof(hello) - 1U);
  } else {
    (void)UartTx_Enqueue(UART_TX_NORMAL, bad_command, sizeof(bad_command) - 1U);
  }
#else
  (void)line;
#endif
}

static void handle_rejected_line(UartRxReject reason)
{
#if MCV_UART_BENCH_ENABLE
  static const char too_long[] = "ERR: LINE_TOO_LONG\r\n";
  static const char bad_command[] = "ERR: BAD_CMD\r\n";
  if (reason == UART_RX_TOO_LONG) {
    (void)UartTx_Enqueue(UART_TX_NORMAL, too_long, sizeof(too_long) - 1U);
  } else {
    (void)UartTx_Enqueue(UART_TX_NORMAL, bad_command, sizeof(bad_command) - 1U);
  }
#else
  (void)reason;
#endif
}

void UartApp_Init(void)
{
  led_toggle_ms = HAL_GetTick();
  UartTx_Init();
  UartRx_Init();
}

void UartApp_Service(void)
{
  uint32_t now;

  UartTx_Service();
  UartRx_Service(handle_line, handle_rejected_line);

  now = HAL_GetTick();
  if ((uint32_t)(now - led_toggle_ms) >= 500U) {
    led_toggle_ms = now;
    HAL_GPIO_TogglePin(BOARD_LED_GPIO_Port, BOARD_LED_Pin);
  }
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
  if (UartPort_IsActive(huart)) {
    UartRx_NotifyHardwareFault();
    /* In this HAL release a DMA error may end both UART directions. */
    if ((HAL_UART_GetError(huart) & HAL_UART_ERROR_DMA) != 0U) {
      UartTx_NotifyHardwareFault();
    }
  }
}
