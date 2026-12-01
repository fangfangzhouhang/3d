#include "uart_rx.h"
#include "uart_irq.h"
#include "uart_port.h"

#include <stdbool.h>
#include <stddef.h>

#define RX_RING_SIZE 1024U
#define RX_RING_MASK (RX_RING_SIZE - 1U)
#define RX_SERVICE_BYTES 64U
#define RX_LINE_SIZE 64U
#define RX_RETRY_MS 5U
#define RX_HARDWARE_FAULT 1U
#define RX_RING_OVERRUN 2U

static volatile uint8_t rx_ring[RX_RING_SIZE];
static volatile uint32_t produced;
static volatile uint16_t last_position;
static volatile uint8_t faults;
static volatile bool capture;

static uint32_t consumed;
static uint32_t last_start_attempt;
static char line[RX_LINE_SIZE];
static uint8_t line_size;
static bool discard_line;
static UartRxStats stats;

/* Called with IRQs masked. Sampling NDTR avoids out-of-order IDLE and HT/TC events. */
static void capture_position(void)
{
  DMA_HandleTypeDef *dma = UartPort_GetHandle()->hdmarx;
  uint16_t position;

  if (!capture || faults != 0U) {
    return;
  }

  /* The HAL clears these flags. Inspect both before it can hide a missed lap. */
  if (__HAL_DMA_GET_FLAG(dma, __HAL_DMA_GET_HT_FLAG_INDEX(dma)) &&
      __HAL_DMA_GET_FLAG(dma, __HAL_DMA_GET_TC_FLAG_INDEX(dma))) {
    faults |= RX_RING_OVERRUN;
    return;
  }

  position = (uint16_t)((RX_RING_SIZE - __HAL_DMA_GET_COUNTER(dma)) & RX_RING_MASK);
  produced += ((uint32_t)position - last_position) & RX_RING_MASK;
  last_position = position;
}

static void observe_activity(void)
{
  uint32_t irq = UartIrq_Save();
  capture_position();
  UartIrq_Restore(irq);
}

static uint32_t snapshot(uint8_t *fault_bits)
{
  uint32_t irq = UartIrq_Save();
  uint32_t total;

  capture_position();
  total = produced;
  *fault_bits = faults;
  UartIrq_Restore(irq);
  __DMB();
  return total;
}

static void lose_stream(uint8_t fault_bits)
{
  uint32_t irq = UartIrq_Save();
  fault_bits |= faults;
  capture = false;
  faults = 0U;
  UartIrq_Restore(irq);

  if ((fault_bits & RX_HARDWARE_FAULT) != 0U) {
    ++stats.hardware_faults;
  }
  if ((fault_bits & RX_RING_OVERRUN) != 0U) {
    ++stats.overruns;
  }
  line_size = 0U;
  discard_line = true;
}

static void try_start(void)
{
  UART_HandleTypeDef *uart = UartPort_GetHandle();
  DMA_HandleTypeDef *dma = uart->hdmarx;
  uint32_t now = HAL_GetTick();
  uint32_t irq;
  HAL_StatusTypeDef result;

  if ((uint32_t)(now - last_start_attempt) < RX_RETRY_MS) {
    return;
  }
  last_start_attempt = now;

  /* On ORE/FE/NE the HAL can already be aborting the stream in its IRQ. */
  if (HAL_DMA_GetState(dma) == HAL_DMA_STATE_ABORT) {
    return;
  }
  if ((uart->Instance->CR3 & USART_CR3_DMAR) != 0U ||
      uart->RxState != HAL_UART_STATE_READY) {
    (void)HAL_UART_AbortReceive_IT(uart);
    return;
  }
  if (HAL_DMA_GetState(dma) != HAL_DMA_STATE_READY) {
    (void)HAL_DMA_Abort_IT(dma);
    return;
  }

  irq = UartIrq_Save();
  produced = 0U;
  consumed = 0U;
  last_position = 0U;
  faults = 0U;
  result = HAL_UARTEx_ReceiveToIdle_DMA(uart, (uint8_t *)rx_ring, RX_RING_SIZE);
  capture = result == HAL_OK && HAL_DMA_GetState(dma) == HAL_DMA_STATE_BUSY;
  UartIrq_Restore(irq);
  if (!capture) {
    ++stats.start_failures;
    discard_line = true;
  }
}

static void feed(uint8_t byte, void (*on_line)(const char *), void (*on_reject)(UartRxReject))
{
  if (byte == '\r' || byte == '\n') {
    if (!discard_line && line_size != 0U) {
      line[line_size] = '\0';
      ++stats.lines;
      on_line(line);
    }
    line_size = 0U;
    discard_line = false;
    return;
  }
  if (discard_line) {
    return;
  }
  if (byte != '\t' && (byte < 0x20U || byte > 0x7eU)) {
    ++stats.invalid;
    discard_line = true;
    on_reject(UART_RX_INVALID_BYTE);
    return;
  }
  if (line_size == RX_LINE_SIZE - 1U) {
    ++stats.too_long;
    discard_line = true;
    on_reject(UART_RX_TOO_LONG);
    return;
  }
  line[line_size++] = (char)byte;
}

void UartRx_Init(void)
{
  capture = false;
  last_start_attempt = HAL_GetTick() - RX_RETRY_MS;
  line_size = 0U;
  discard_line = false;
  stats = (UartRxStats){0};
  try_start();
}

void UartRx_Service(void (*on_line)(const char *), void (*on_reject)(UartRxReject))
{
  uint8_t copy[RX_SERVICE_BYTES];
  uint8_t fault_bits;
  uint32_t available;
  uint32_t count;
  uint32_t i;

  if (!capture) {
    try_start();
    return;
  }

  available = snapshot(&fault_bits) - consumed;
  if (available > RX_RING_SIZE) {
    fault_bits |= RX_RING_OVERRUN;
  }
  if (fault_bits != 0U) {
    lose_stream(fault_bits);
    return;
  }
  if (available == 0U) {
    return;
  }

  count = available < sizeof(copy) ? available : sizeof(copy);
  for (i = 0U; i < count; ++i) {
    copy[i] = rx_ring[(consumed + i) & RX_RING_MASK];
  }

  /* DMA can overwrite the unread head while a batch is being copied. */
  available = snapshot(&fault_bits) - consumed;
  if (available > RX_RING_SIZE) {
    fault_bits |= RX_RING_OVERRUN;
  }
  if (fault_bits != 0U) {
    lose_stream(fault_bits);
    return;
  }

  consumed += count;
  for (i = 0U; i < count; ++i) {
    feed(copy[i], on_line, on_reject);
  }
}

const UartRxStats *UartRx_GetStats(void)
{
  return &stats;
}

bool UartRx_IsReady(void)
{
  uint32_t irq = UartIrq_Save();
  bool ready = capture && faults == 0u;
  UartIrq_Restore(irq);
  return ready;
}

void UartRx_CheckUartIrq(void)
{
  USART_TypeDef *registers = UartPort_GetHandle()->Instance;
  uint32_t errors = USART_SR_ORE | USART_SR_FE | USART_SR_NE | USART_SR_PE;
  if ((registers->CR3 & USART_CR3_EIE) != 0U && (registers->SR & errors) != 0U) {
    UartRx_NotifyHardwareFault();
  }
}

void UartRx_CheckDmaIrq(void)
{
  observe_activity();
}

void UartRx_NotifyHardwareFault(void)
{
  uint32_t irq = UartIrq_Save();
  faults |= RX_HARDWARE_FAULT;
  UartIrq_Restore(irq);
}

void HAL_UARTEx_RxEventCallback(UART_HandleTypeDef *huart, uint16_t size)
{
  (void)size;
  if (UartPort_IsActive(huart)) {
    observe_activity();
  }
}
