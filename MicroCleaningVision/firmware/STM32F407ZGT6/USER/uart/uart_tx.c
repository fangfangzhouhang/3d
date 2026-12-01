#include "uart_tx.h"
#include "uart_irq.h"
#include "uart_port.h"

#include <stdbool.h>
#include <string.h>

#define TX_TIMEOUT_MS 50U
#define TX_RETRY_MS 1U
#define TX_EVENT_DONE 1U
#define TX_EVENT_FAULT 2U

typedef struct {
  uint16_t size;
  uint8_t bytes[UART_TX_FRAME_MAX];
} TxFrame;

typedef struct {
  TxFrame *slots;
  uint8_t capacity;
  uint8_t head;
  uint8_t count;
} TxQueue;

typedef enum {
  TX_IDLE,
  TX_SENDING,
  TX_ABORTING
} TxState;

static TxFrame normal_slots[UART_TX_NORMAL_DEPTH];
static TxFrame critical_slots[UART_TX_CRITICAL_DEPTH];
static uint8_t boundary[] = {'\r', '\n'};
static TxQueue normal;
static TxQueue critical;

static TxQueue *in_flight;
static TxState state;
static bool restore_boundary;
static bool waiting_for_hal;
static uint32_t busy_since;
static uint32_t last_busy;
static uint32_t started;
static volatile uint8_t irq_events;
static UartTxStats stats;

static uint8_t take_irq_events(void)
{
  uint32_t irq = UartIrq_Save();
  uint8_t result = irq_events;
  irq_events = 0U;
  UartIrq_Restore(irq);
  return result;
}

static void set_irq_event(uint8_t event)
{
  uint32_t irq = UartIrq_Save();
  irq_events |= event;
  UartIrq_Restore(irq);
}

bool UartTx_IsHealthy(void)
{
  uint32_t irq = UartIrq_Save();
  bool healthy = (irq_events & TX_EVENT_FAULT) == 0u && state != TX_ABORTING && !restore_boundary;
  UartIrq_Restore(irq);
  return healthy;
}

static bool hal_ready(void)
{
  UART_HandleTypeDef *uart = UartPort_GetHandle();
  DMA_HandleTypeDef *dma = uart->hdmatx;
  return uart->gState == HAL_UART_STATE_READY &&
         HAL_DMA_GetState(dma) == HAL_DMA_STATE_READY &&
         (uart->Instance->CR3 & USART_CR3_DMAT) == 0U &&
         (dma->Instance->CR & DMA_SxCR_EN) == 0U;
}

static void complete_slot(void)
{
  if (in_flight != NULL) {
    in_flight->head = (uint8_t)((in_flight->head + 1U) % in_flight->capacity);
    --in_flight->count;
    in_flight = NULL;
  }
}

static void begin_abort(void)
{
  UART_HandleTypeDef *uart = UartPort_GetHandle();
  DMA_HandleTypeDef *dma = uart->hdmatx;
  ++stats.transfer_faults;
  state = TX_ABORTING;
  waiting_for_hal = false;
  (void)HAL_UART_AbortTransmit_IT(uart);
  if (HAL_DMA_GetState(dma) == HAL_DMA_STATE_BUSY) {
    (void)HAL_DMA_Abort_IT(dma);
  }
}

static void defer_for_busy(uint32_t now)
{
  if (!waiting_for_hal) {
    waiting_for_hal = true;
    busy_since = now;
    ++stats.busy_waits;
  }
  last_busy = now;
  if ((uint32_t)(now - busy_since) >= TX_TIMEOUT_MS) {
    begin_abort();
  }
}

void UartTx_Init(void)
{
  normal = (TxQueue){normal_slots, UART_TX_NORMAL_DEPTH, 0U, 0U};
  critical = (TxQueue){critical_slots, UART_TX_CRITICAL_DEPTH, 0U, 0U};
  in_flight = NULL;
  state = TX_IDLE;
  restore_boundary = false;
  waiting_for_hal = false;
  irq_events = 0U;
  stats = (UartTxStats){0};
}

bool UartTx_CanEnqueue(UartTxPriority priority)
{
  if (priority == UART_TX_NORMAL) return normal.count < normal.capacity;
  if (priority == UART_TX_CRITICAL) return critical.count < critical.capacity;
  return false;
}

UartTxResult UartTx_Enqueue(UartTxPriority priority, const void *data, size_t length)
{
  TxQueue *queue;
  TxFrame *slot;

  if (__get_IPSR() != 0U || data == NULL || length == 0U || length > UART_TX_FRAME_MAX) {
    return UART_TX_INVALID;
  }
  switch (priority) {
    case UART_TX_NORMAL:
      queue = &normal;
      break;
    case UART_TX_CRITICAL:
      queue = &critical;
      break;
    default:
      return UART_TX_INVALID;
  }

  if (queue->count == queue->capacity) {
    if (priority == UART_TX_CRITICAL) {
      ++stats.critical_full;
    } else {
      ++stats.normal_full;
    }
    return UART_TX_FULL;
  }
  slot = &queue->slots[(queue->head + queue->count) % queue->capacity];
  memcpy(slot->bytes, data, length);
  slot->size = (uint16_t)length;
  ++queue->count;
  return UART_TX_QUEUED;
}

void UartTx_Service(void)
{
  UART_HandleTypeDef *uart = UartPort_GetHandle();
  uint32_t now = HAL_GetTick();
  uint8_t events = take_irq_events();
  TxQueue *queue;
  TxFrame *slot;
  HAL_StatusTypeDef result;

  if (state == TX_ABORTING) {
    if (!hal_ready()) {
      return;
    }
    /* DMA can no longer read the slot. A partly emitted frame is never replayed. */
    complete_slot();
    restore_boundary = true;
    state = TX_IDLE;
  } else if (state == TX_SENDING) {
    if ((events & TX_EVENT_FAULT) != 0U) {
      begin_abort();
      return;
    }
    if ((events & TX_EVENT_DONE) == 0U) {
      if ((uint32_t)(now - started) >= TX_TIMEOUT_MS) {
        begin_abort();
      }
      return;
    }
    if (in_flight == NULL) {
      restore_boundary = false;
    } else {
      ++stats.completed;
      complete_slot();
    }
    state = TX_IDLE;
  }

  queue = critical.count != 0U ? &critical : &normal;
  if (!restore_boundary && queue->count == 0U) {
    return;
  }
  if (waiting_for_hal && (uint32_t)(now - last_busy) < TX_RETRY_MS) {
    return;
  }
  if (!hal_ready()) {
    defer_for_busy(now);
    return;
  }

  in_flight = restore_boundary ? NULL : queue;
  slot = &queue->slots[queue->head];
  result = restore_boundary ? HAL_UART_Transmit_DMA(uart, boundary, sizeof(boundary)) :
                             HAL_UART_Transmit_DMA(uart, slot->bytes, slot->size);

  if (result == HAL_OK) {
    state = TX_SENDING;
    started = now;
    waiting_for_hal = false;
  } else if (result == HAL_BUSY) {
    in_flight = NULL;
    defer_for_busy(now);
  } else {
    begin_abort();
  }
}

const UartTxStats *UartTx_GetStats(void)
{
  return &stats;
}

void UartTx_NotifyHardwareFault(void)
{
  set_irq_event(TX_EVENT_FAULT);
}

void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart)
{
  if (UartPort_IsActive(huart)) {
    set_irq_event(TX_EVENT_DONE);
  }
}
