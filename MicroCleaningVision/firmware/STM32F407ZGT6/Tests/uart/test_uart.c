#include "uart_rx.h"
#include "uart_tx.h"
#include "uart_app.h"
#include "uart_port.h"
#include "main.h"
#include "usart.h"

#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

static DMA_Stream_TypeDef rx_stream;
static DMA_Stream_TypeDef tx_stream;
static DMA_HandleTypeDef rx_dma = {&rx_stream, HAL_DMA_STATE_READY, 0U};
static DMA_HandleTypeDef tx_dma = {&tx_stream, HAL_DMA_STATE_READY, 0U};
static USART_TypeDef registers;
UART_HandleTypeDef huart3 = {&registers, &rx_dma, &tx_dma, 0U, 0U, 0U};
GPIO_TypeDef fake_led_gpio;

static uint32_t tick;
static uint32_t mask;
static uint8_t *ring;
static uint16_t ring_size;
static uint16_t position;
static uint32_t lines;
static uint32_t rejected[2];
static char last_line[64];
static bool overwrite_in_copy;
static HAL_StatusTypeDef rx_start_result;
static HAL_StatusTypeDef tx_start_result;
static uint32_t ipsr;
static uint32_t simulated_us;
static uint32_t tx_due;
static uint32_t tx_start_calls;
static uint32_t tx_abort_calls;
static unsigned led_toggles;
static bool led_toggled_while_transmitting;
static bool defer_tx_abort;
static const uint8_t *tx_buffer;
static uint16_t tx_length;
static char wire[4096];
static size_t wire_length;

static void write_bytes(const char *data, size_t size, bool interrupts)
{
  assert(ring != NULL);
  for (size_t i = 0U; i < size; ++i) {
    ring[position++] = (uint8_t)data[i];
    if (position == ring_size) {
      position = 0U;
      rx_dma.flags |= TEST_DMA_TC;
    } else if (position == ring_size / 2U) {
      rx_dma.flags |= TEST_DMA_HT;
    }
    rx_stream.NDTR = (uint32_t)(ring_size - position);
    if (interrupts && rx_dma.flags != 0U) {
      UartRx_CheckDmaIrq();
      rx_dma.flags = 0U;
      HAL_UARTEx_RxEventCallback(&huart3, position);
    }
  }
}

uint32_t HAL_GetTick(void) { return tick; }
uint32_t __get_PRIMASK(void) { return mask; }
uint32_t __get_IPSR(void) { return ipsr; }
void __disable_irq(void) { mask = 1U; }
void __set_PRIMASK(uint32_t state) { mask = state; }

void __DMB(void)
{
  if (overwrite_in_copy) {
    overwrite_in_copy = false;
    write_bytes("overflow", 8U, true);
  }
}

HAL_DMA_StateTypeDef HAL_DMA_GetState(DMA_HandleTypeDef *dma)
{
  return dma->State;
}

HAL_StatusTypeDef HAL_DMA_Abort_IT(DMA_HandleTypeDef *dma)
{
  dma->State = HAL_DMA_STATE_READY;
  dma->Instance->CR = 0U;
  return HAL_OK;
}

HAL_StatusTypeDef HAL_UARTEx_ReceiveToIdle_DMA(UART_HandleTypeDef *uart, uint8_t *data, uint16_t size)
{
  assert(uart == &huart3 && uart->hdmarx == &rx_dma);
  if (rx_start_result != HAL_OK) {
    return rx_start_result;
  }
  ring = data;
  ring_size = size;
  position = 0U;
  uart->hdmarx->flags = 0U;
  uart->hdmarx->State = HAL_DMA_STATE_BUSY;
  uart->hdmarx->Instance->NDTR = size;
  uart->hdmarx->Instance->CR = DMA_SxCR_EN;
  uart->Instance->CR3 |= USART_CR3_DMAR | USART_CR3_EIE;
  uart->RxState = HAL_UART_STATE_BUSY_RX;
  return HAL_OK;
}

HAL_StatusTypeDef HAL_UART_AbortReceive_IT(UART_HandleTypeDef *uart)
{
  uart->Instance->CR3 &= ~(USART_CR3_DMAR | USART_CR3_EIE);
  uart->RxState = HAL_UART_STATE_READY;
  return HAL_DMA_Abort_IT(uart->hdmarx);
}

static void on_line(const char *text)
{
  ++lines;
  strcpy(last_line, text);
}

static void on_reject(UartRxReject error)
{
  ++rejected[error];
}

static void poll(void)
{
  UartRx_Service(on_line, on_reject);
}

static void reset_with_status(HAL_StatusTypeDef status)
{
  registers = (USART_TypeDef){0};
  rx_stream = (DMA_Stream_TypeDef){0};
  rx_dma.State = HAL_DMA_STATE_READY;
  rx_dma.flags = 0U;
  huart3.RxState = HAL_UART_STATE_READY;
  tick = 0U;
  mask = 0U;
  lines = 0U;
  ring = NULL;
  last_line[0] = '\0';
  rejected[0] = 0U;
  rejected[1] = 0U;
  overwrite_in_copy = false;
  rx_start_result = status;
  UartRx_Init();
}

static void feed(const char *text)
{
  write_bytes(text, strlen(text), true);
  HAL_UARTEx_RxEventCallback(&huart3, position);
  poll();
}

static void test_framing(void)
{
  reset_with_status(HAL_OK);
  feed("HE");
  feed("LLO");
  assert(lines == 0U);
  feed("\r");
  assert(lines == 1U && strcmp(last_line, "HELLO") == 0);
  feed("\nHELLO\nHELLO\r\nHELLO\r");
  assert(lines == 4U && strcmp(last_line, "HELLO") == 0);
  puts("PASS RX split/IDLE, CR, LF, CRLF and consecutive frames");
}

static void test_burst(void)
{
  reset_with_status(HAL_OK);
  for (unsigned i = 0U; i < 100U; ++i) {
    write_bytes("HELLO\r\n", 7U, true);
  }
  for (unsigned i = 0U; i < 12U; ++i) {
    poll();
  }
  assert(lines == 100U && UartRx_GetStats()->overruns == 0U);
  puts("PASS RX 100 continuous lines");
}

static void test_wrap(void)
{
  char blanks[64];
  memset(blanks, '\n', sizeof(blanks));
  reset_with_status(HAL_OK);
  for (unsigned i = 0U; i < 15U; ++i) {
    write_bytes(blanks, sizeof(blanks), true);
    poll();
  }
  write_bytes(blanks, 61U, true);
  poll();
  feed("HELLO\r\n");
  HAL_UARTEx_RxEventCallback(&huart3, position);
  poll();
  assert(lines == 1U && strcmp(last_line, "HELLO") == 0);
  assert(UartRx_GetStats()->overruns == 0U);
  puts("PASS RX cross-wrap and duplicate event");
}

static void test_rejected(void)
{
  char long_line[64];
  const char nul_line[] = {'H','E','L','L','O','\0','B','A','D','\r','\n'};

  reset_with_status(HAL_OK);
  memset(long_line, 'A', sizeof(long_line));
  write_bytes(long_line, sizeof(long_line) - 1U, true);
  feed("\n");
  assert(lines == 1U && strlen(last_line) == 63U);
  write_bytes(long_line, sizeof(long_line), true);
  poll();
  feed("HELLO\r\nHELLO\n");
  assert(lines == 2U && rejected[UART_RX_TOO_LONG] == 1U);
  write_bytes(nul_line, sizeof(nul_line), true);
  feed("HELLO\r\n");
  assert(lines == 3U && rejected[UART_RX_INVALID_BYTE] == 1U);
  puts("PASS RX 63-byte limit, oversize and binary-byte rejection");
}

static void test_overflow(bool interrupts)
{
  reset_with_status(HAL_OK);
  for (unsigned i = 0U; i < 164U; ++i) {
    write_bytes("HELLO\n", 6U, interrupts);
  }
  write_bytes("HELLO\nHELLO\nHELLO\nHELLO\nHELLO\nHELLO\nHELLO\nHELLO\n", 48U, interrupts);
  if (!interrupts) {
    UartRx_CheckDmaIrq();
    rx_dma.flags = 0U;
  }
  poll();
  assert(lines == 0U && UartRx_GetStats()->overruns == 1U);
  tick += 5U;
  poll(); /* Starts a nonblocking abort. */
  tick += 5U;
  poll(); /* Restarts DMA. */
  feed("ELLO\nHELLO\n");
  assert(lines == 1U && strcmp(last_line, "HELLO") == 0);
}

static void test_copy_overwrite(void)
{
  reset_with_status(HAL_OK);
  for (unsigned i = 0U; i < 170U; ++i) {
    write_bytes("HELLO\n", 6U, true);
  }
  overwrite_in_copy = true;
  poll();
  assert(lines == 0U && UartRx_GetStats()->overruns == 1U);
  puts("PASS RX overwrite during consumer batch");
}

static void test_hardware_error(uint32_t flag)
{
  reset_with_status(HAL_OK);
  feed("HE");
  registers.SR = flag;
  UartRx_CheckUartIrq();
  registers.CR3 = 0U;
  huart3.RxState = HAL_UART_STATE_READY;
  rx_dma.State = HAL_DMA_STATE_ABORT;
  poll();
  tick += 5U;
  poll();
  assert(rx_dma.State == HAL_DMA_STATE_ABORT && lines == 0U);
  rx_dma.State = HAL_DMA_STATE_READY;
  registers.SR = 0U;
  UartRx_NotifyHardwareFault();
  tick += 5U;
  poll();
  feed("LLO\nHELLO\n");
  assert(lines == 1U && UartRx_GetStats()->hardware_faults == 1U);
}

static void test_retry(void)
{
  reset_with_status(HAL_BUSY);
  assert(UartRx_GetStats()->start_failures == 1U && ring == NULL);
  rx_start_result = HAL_OK;
  tick = 5U;
  poll();
  feed("\nHELLO\n");
  assert(lines == 1U);
  puts("PASS RX start retry and recovery to line boundary");
}

uint32_t HAL_UART_GetError(UART_HandleTypeDef *uart)
{
  return uart->ErrorCode;
}

HAL_StatusTypeDef HAL_UART_Transmit_DMA(UART_HandleTypeDef *uart, uint8_t *data, uint16_t size)
{
  ++tx_start_calls;
  assert(uart == &huart3 && tx_buffer == NULL && size != 0U);
  if (tx_start_result != HAL_OK) {
    return tx_start_result;
  }
  tx_buffer = data;
  tx_length = size;
  tx_due = simulated_us + (uint32_t)size * 87U;
  tx_stream.CR = DMA_SxCR_EN;
  tx_dma.State = HAL_DMA_STATE_BUSY;
  uart->gState = HAL_UART_STATE_BUSY_TX;
  uart->Instance->CR3 |= USART_CR3_DMAT;
  return HAL_OK;
}

static void finish_abort(void)
{
  tx_buffer = NULL;
  tx_stream.CR = 0U;
  tx_dma.State = HAL_DMA_STATE_READY;
  huart3.gState = HAL_UART_STATE_READY;
}

HAL_StatusTypeDef HAL_UART_AbortTransmit_IT(UART_HandleTypeDef *uart)
{
  ++tx_abort_calls;
  uart->Instance->CR3 &= ~USART_CR3_DMAT;
  if (defer_tx_abort) {
    tx_dma.State = HAL_DMA_STATE_ABORT;
  } else {
    finish_abort();
  }
  return HAL_OK;
}

static void write_wire(const void *bytes, size_t length)
{
  assert(wire_length + length < sizeof(wire));
  memcpy(wire + wire_length, bytes, length);
  wire_length += length;
  wire[wire_length] = '\0';
}

static void complete_tx(void)
{
  assert(tx_buffer != NULL);
  write_wire(tx_buffer, tx_length);
  huart3.Instance->CR3 &= ~USART_CR3_DMAT;
  finish_abort();
  HAL_UART_TxCpltCallback(&huart3);
}

void HAL_GPIO_TogglePin(GPIO_TypeDef *gpio, uint16_t pin)
{
  assert(gpio == BOARD_LED_GPIO_Port && pin == BOARD_LED_Pin);
  ++led_toggles;
  if (tx_buffer != NULL) {
    led_toggled_while_transmitting = true;
  }
}

static void reset_tx(void)
{
  registers = (USART_TypeDef){0};
  tx_stream = (DMA_Stream_TypeDef){0};
  tx_dma.State = HAL_DMA_STATE_READY;
  huart3.gState = HAL_UART_STATE_READY;
  tick = 0U;
  mask = 0U;
  ipsr = 0U;
  simulated_us = 0U;
  tx_buffer = NULL;
  tx_start_result = HAL_OK;
  tx_start_calls = 0U;
  tx_abort_calls = 0U;
  wire_length = 0U;
  wire[0] = '\0';
  led_toggles = 0U;
  defer_tx_abort = false;
  led_toggled_while_transmitting = false;
  UartTx_Init();
}

static void enqueue(UartTxPriority priority, const char *frame)
{
  assert(UartTx_Enqueue(priority, frame, strlen(frame)) == UART_TX_QUEUED);
}

static void test_tx_queue(void)
{
  char first[] = "first\r\n";
  reset_tx();
  assert(UartTx_Enqueue(UART_TX_NORMAL, first, strlen(first)) == UART_TX_QUEUED);
  first[0] = 'X';
  UartTx_Service();
  assert(tx_buffer != NULL && memcmp(tx_buffer, "first", 5U) == 0);
  for (unsigned i = 1U; i < UART_TX_NORMAL_DEPTH; ++i) {
    enqueue(UART_TX_NORMAL, "normal\r\n");
  }
  assert(!UartTx_CanEnqueue(UART_TX_NORMAL));
  assert(UartTx_CanEnqueue(UART_TX_CRITICAL));
  assert(UartTx_Enqueue(UART_TX_NORMAL, "drop", 4U) == UART_TX_FULL);
  enqueue(UART_TX_CRITICAL, "STEP_STOPPED\r\n");
  for (unsigned i = 1U; i < UART_TX_CRITICAL_DEPTH; ++i) {
    enqueue(UART_TX_CRITICAL, "critical\r\n");
  }
  assert(!UartTx_CanEnqueue(UART_TX_CRITICAL));
  assert(!UartTx_CanEnqueue((UartTxPriority)99));
  assert(UartTx_Enqueue(UART_TX_CRITICAL, "overflow", 8U) == UART_TX_FULL);
  ipsr = 12U;
  assert(UartTx_Enqueue(UART_TX_NORMAL, "ignore", 6U) == UART_TX_INVALID);
  ipsr = 0U;
  UartTx_Service();
  assert(tx_start_calls == 1U && memcmp(tx_buffer, "first", 5U) == 0);
  complete_tx();
  UartTx_Service();
  assert(tx_buffer != NULL && memcmp(tx_buffer, "STEP_STOPPED", 12U) == 0);
  while (tx_buffer != NULL) {
    complete_tx();
    UartTx_Service();
  }
  assert(strncmp(wire, "first\r\nSTEP_STOPPED\r\ncritical\r\n", 31U) == 0);
  assert(UartTx_GetStats()->completed == UART_TX_NORMAL_DEPTH + UART_TX_CRITICAL_DEPTH);
  assert(UartTx_GetStats()->normal_full == 1U && UartTx_GetStats()->critical_full == 1U);
  assert(UartTx_CanEnqueue(UART_TX_NORMAL) && UartTx_CanEnqueue(UART_TX_CRITICAL));
  enqueue(UART_TX_NORMAL, "wrap\r\n");
  UartTx_Service();
  complete_tx();
  UartTx_Service();
  assert(strcmp(wire + wire_length - 6U, "wrap\r\n") == 0);
  puts("PASS TX copied frames, both queue limits, in-flight ownership, priority, wrap and automatic advance");
}

static void test_tx_busy(void)
{
  reset_tx();
  enqueue(UART_TX_NORMAL, "held\r\n");
  tx_start_result = HAL_BUSY;
  UartTx_Service();
  UartTx_Service();
  assert(tx_start_calls == 1U && tx_buffer == NULL);
  tx_start_result = HAL_OK;
  ++tick;
  UartTx_Service();
  assert(tx_buffer != NULL && tx_start_calls == 2U);
  complete_tx();
  UartTx_Service();
  assert(strcmp(wire, "held\r\n") == 0 && UartTx_GetStats()->busy_waits == 1U);
  puts("PASS TX HAL_BUSY defers and retries without losing data");
}

static void test_tx_fault(void)
{
  reset_tx();
  enqueue(UART_TX_NORMAL, "broken\r\n");
  enqueue(UART_TX_NORMAL, "next\r\n");
  UartTx_Service();
  write_wire(tx_buffer, 3U);
  defer_tx_abort = true;
  huart3.ErrorCode = HAL_UART_ERROR_DMA;
  HAL_UART_ErrorCallback(&huart3);
  UartTx_Service();
  UartTx_Service();
  assert(tx_start_calls == 1U && tx_abort_calls == 1U && tx_buffer != NULL);
  finish_abort();
  UartTx_Service();
  complete_tx();
  UartTx_Service();
  complete_tx();
  UartTx_Service();
  assert(strcmp(wire, "bro\r\nnext\r\n") == 0);
  assert(UartTx_GetStats()->transfer_faults == 1U && UartTx_GetStats()->completed == 1U);
  puts("PASS TX DMA fault, async abort, line resync and no partial-frame replay");
}

static void test_tx_timeout(void)
{
  reset_tx();
  enqueue(UART_TX_NORMAL, "lost-completion\r\n");
  enqueue(UART_TX_NORMAL, "next\r\n");
  tick = UINT32_MAX - 20U;
  UartTx_Service();
  tick += 50U;
  UartTx_Service();
  assert(tx_abort_calls == 1U);
  UartTx_Service();
  complete_tx();
  UartTx_Service();
  complete_tx();
  UartTx_Service();
  assert(strcmp(wire, "\r\nnext\r\n") == 0);
  puts("PASS TX missing completion and tick wrap");
}

static void service_at(uint32_t new_us)
{
  simulated_us = new_us;
  tick = simulated_us / 1000U;
  if (tx_buffer != NULL && simulated_us >= tx_due) {
    complete_tx();
  }
  UartApp_Service();
}

static void reset_app(void)
{
  reset_with_status(HAL_OK);
  reset_tx();
  rx_dma.State = HAL_DMA_STATE_READY;
  huart3.RxState = HAL_UART_STATE_READY;
  UartApp_Init();
}

static void test_port_binding(void)
{
  UART_HandleTypeDef inactive = {0};
  inactive.ErrorCode = HAL_UART_ERROR_DMA;
  reset_app();
  assert(UartPort_GetHandle() == &huart3 && UartPort_IsActive(&huart3));
  assert(!UartPort_IsActive(&inactive) && !UartPort_IsActive(NULL));

  /* Both pending flags would fault the active RX stream if sampled. */
  rx_dma.flags = TEST_DMA_HT | TEST_DMA_TC;
  HAL_UARTEx_RxEventCallback(&inactive, position);
  rx_dma.flags = 0u;
  HAL_UART_ErrorCallback(&inactive);
  assert(UartRx_IsReady());

  assert(UartTx_Enqueue(UART_TX_NORMAL, "probe", 5u) == UART_TX_QUEUED);
  UartTx_Service();
  HAL_UART_ErrorCallback(&inactive);
  HAL_UART_TxCpltCallback(&inactive);
  UartTx_Service();
  assert(UartTx_GetStats()->completed == 0u && UartTx_GetStats()->transfer_faults == 0u);
  assert(tx_buffer != NULL);
  complete_tx();
  UartTx_Service();
  assert(UartTx_GetStats()->completed == 1u && UartRx_GetStats()->hardware_faults == 0u);
  puts("PASS USART3 binding ignores RX, TX and error callbacks from other UART handles");
}

#if MCV_UART_BENCH_ENABLE
static void test_bench_traffic(void)
{
  static const char command[] = "HELLO\r\n";
  static const char response[] = "STEP_OK v0.3\r\n";
  reset_app();
  service_at(480000U);

  for (unsigned i = 0U; i < 100U; ++i) {
    for (size_t j = 0U; j < sizeof(command) - 1U; ++j) {
      write_bytes(&command[j], 1U, true);
      service_at(simulated_us + 87U);
    }
  }
  for (unsigned i = 0U; i < 1800U && UartTx_GetStats()->completed != 100U; ++i) {
    service_at(simulated_us + 87U);
  }
  assert(UartRx_GetStats()->lines == 100U && UartRx_GetStats()->overruns == 0U);
  assert(UartTx_GetStats()->completed == 100U && UartTx_GetStats()->normal_full == 0U);
  assert(wire_length == 100U * (sizeof(response) - 1U));
  for (unsigned i = 0U; i < 100U; ++i) {
    assert(memcmp(wire + i * (sizeof(response) - 1U), response, sizeof(response) - 1U) == 0);
  }
  assert(led_toggles == 1U && led_toggled_while_transmitting);
  puts("PASS app 100 continuous HELLO replies at 115200-equivalent input and output, LED alive");
}

static void test_bench_order(void)
{
  char long_line[65];
  reset_app();
  write_bytes("HE", 2U, true);
  HAL_UARTEx_RxEventCallback(&huart3, position);
  service_at(2000U);
  assert(tx_buffer == NULL);
  write_bytes("LLO\r\n", 5U, true);
  memset(long_line, 'A', sizeof(long_line));
  long_line[64] = '\n';
  write_bytes(long_line, sizeof(long_line), true);
  write_bytes("x\001\nHELLO\n", 9U, true);
  for (uint32_t time = 2100U; time <= 12000U; time += 100U) {
    service_at(time);
  }
  assert(strcmp(wire, "STEP_OK v0.3\r\nERR: LINE_TOO_LONG\r\nERR: BAD_CMD\r\nSTEP_OK v0.3\r\n") == 0);
  puts("PASS app split HELLO and exact ordered V1 replies");
}
#else
static void test_bench_disabled(void)
{
  reset_app();
  write_bytes("HELLO\r\n", 7U, true);
  service_at(1000U);
  service_at(2000U);
  assert(UartRx_GetStats()->lines == 1U && tx_start_calls == 0U);
  puts("PASS compile-time bench disabled, HELLO has no test reply");
}
#endif

int main(void)
{
  test_port_binding();
  test_framing();
  test_burst();
  test_wrap();
  test_rejected();
  test_overflow(true);
  test_overflow(false);
  puts("PASS RX unread overflow and coalesced DMA interrupts");
  test_copy_overwrite();
  test_hardware_error(USART_SR_ORE);
  test_hardware_error(USART_SR_FE);
  test_hardware_error(USART_SR_NE);
  puts("PASS RX ORE/FE/NE and async abort recovery");
  test_retry();
  test_tx_queue();
  test_tx_busy();
  test_tx_fault();
  test_tx_timeout();
#if MCV_UART_BENCH_ENABLE
  test_bench_traffic();
  test_bench_order();
#else
  test_bench_disabled();
#endif
  return 0;
}
