/*
 * Connect the CubeMX lifecycle and HAL timer callback to independent modules.
 * UART is the Stage 2 DMA module. The timer hook dispatches only pulse work.
 */
#include "app.h"
#include "main.h"

#define BOOT_ID_TIMEOUT_MS 20u
#define BOOT_ID_WORDS 4u
static char boot_id[BOOT_ID_WORDS * 8u + 1u];
static unsigned boot_words;
static bool boot_pending;
static uint32_t boot_started;

void App_BootIdInit(void)
{
  boot_words = 0u;
  boot_id[0] = '\0';
  boot_pending = true;
  boot_started = HAL_GetTick();
  __HAL_RCC_RNG_CLK_ENABLE();
  RNG->CR = RNG_CR_RNGEN;
}

static void service_boot_id(uint32_t now)
{
  const uint32_t errors = RNG_SR_CECS | RNG_SR_SECS | RNG_SR_CEIS | RNG_SR_SEIS;
  static const char hex[] = "0123456789ABCDEF";
  uint32_t sr, word;
  unsigned i;
  if (!boot_pending) return;
  sr = RNG->SR;
  if ((sr & errors) != 0u || (uint32_t)(now - boot_started) >= BOOT_ID_TIMEOUT_MS) {
    boot_pending = false;
    RNG->CR = 0u;
    return;
  }
  if ((sr & RNG_SR_DRDY) == 0u) return;
  word = RNG->DR;
  for (i = 0u; i < 8u; ++i) {
    boot_id[boot_words * 8u + i] = hex[(word >> 28u) & 0xfu];
    word <<= 4u;
  }
  if (++boot_words == BOOT_ID_WORDS) {
    boot_id[sizeof(boot_id) - 1u] = '\0';
    boot_pending = false;
    RNG->CR = 0u;
  }
}

bool App_BootIdReady(void) { return boot_words == BOOT_ID_WORDS; }
const char *App_GetBootId(void)
{
  return boot_pending ? "PENDING" : (App_BootIdReady() ? boot_id : "UNAVAILABLE");
}

#include "encoder.h"
#include "devices.h"
#include "motion.h"
#include "safety.h"
#include "uart_app.h"

#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
#include "command_dispatch.h"
#include "command_parser.h"
#include "protocol_compat.h"
#include "uart_rx.h"
#include "uart_tx.h"

/* A full lane may retain one reply. Ordinary actions still require an
 * available UART slot before dispatch. STOP owns the critical lane. */
static ProtocolReply waiting_normal;
static ProtocolReply waiting_stop;
static uint32_t led_toggle_ms;
static uint32_t rx_fault_count, tx_fault_count;
static bool uart_fault_active;
static struct {
  uint32_t rejected;
  uint32_t normal_full;
  uint32_t critical_full;
  uint32_t dropped;
} tx_stats;

static void flush_reply(ProtocolReply *reply, UartTxPriority priority)
{
  if (reply->size != 0u && UartTx_CanEnqueue(priority)) {
    UartTxResult result = UartTx_Enqueue(priority, reply->data, reply->size);
    if (result != UART_TX_FULL) {
      reply->size = 0u;
      if (result != UART_TX_QUEUED) ++tx_stats.dropped;
    }
  }
}

static void count_full(UartTxPriority priority)
{
  if (priority == UART_TX_CRITICAL) ++tx_stats.critical_full;
  else ++tx_stats.normal_full;
}

static void send_reply(const ProtocolReply *reply, UartTxPriority priority)
{
  ProtocolReply *waiting = priority == UART_TX_CRITICAL ? &waiting_stop : &waiting_normal;
  UartTxResult result;
  if (reply->size == 0u) {
    ++tx_stats.dropped;
    return;
  }
  if (waiting->size != 0u) {
    if (!UartTx_CanEnqueue(priority)) count_full(priority);
    ++tx_stats.dropped;
    return;
  }
  result = UartTx_Enqueue(priority, reply->data, reply->size);
  if (result == UART_TX_FULL) {
    count_full(priority);
    *waiting = *reply;
  } else if (result != UART_TX_QUEUED) {
    ++tx_stats.dropped;
  }
}

static bool admit_normal(const ProtocolRequest *request)
{
  bool full = !UartTx_CanEnqueue(UART_TX_NORMAL);
  if (!full && waiting_normal.size == 0u && waiting_stop.size == 0u) return true;
  if (full) ++tx_stats.normal_full;
  if (request != NULL) ++tx_stats.rejected;
  if (waiting_normal.size != 0u) {
    ++tx_stats.dropped;
  } else if (request != NULL) {
    ProtocolCompat_Error(request, PROTOCOL_BUSY, "TX_BUSY", &waiting_normal);
  } else {
    ProtocolCompat_Write(&waiting_normal, "ERR: TX_BUSY\r\n");
  }
  return false;
}

static void txstat_reply(ProtocolReply *reply)
{
  ProtocolCompat_Write(reply,
    "MCV1|TXSTAT|REJECTED=%lu|NORMAL_FULL=%lu|CRITICAL_FULL=%lu|DROPPED=%lu\r\n",
    (unsigned long)tx_stats.rejected, (unsigned long)tx_stats.normal_full,
    (unsigned long)tx_stats.critical_full, (unsigned long)tx_stats.dropped);
}

static void check_uart_health(void)
{
  const UartRxStats *rx = UartRx_GetStats();
  uint32_t rx_count = rx->hardware_faults + rx->overruns + rx->start_failures;
  uint32_t tx_count = UartTx_GetStats()->transfer_faults;
  bool unhealthy = !UartRx_IsReady() || !UartTx_IsHealthy();
  if (rx_count != rx_fault_count || tx_count != tx_fault_count ||
      (unhealthy && !uart_fault_active)) {
    Safety_ReportFault(SAFETY_FAULT_COMMUNICATION);
    uart_fault_active = true;
  } else if (!unhealthy && uart_fault_active) {
    Safety_ResolveFault(SAFETY_FAULT_COMMUNICATION);
    uart_fault_active = false;
  }
  rx_fault_count = rx_count;
  tx_fault_count = tx_count;
}

static void handle_line(const char *line)
{
  ProtocolRequest request = CommandParser_Parse(line);
  ProtocolReply reply;
  bool stop = request.result == PROTOCOL_OK &&
              (request.command == CMD_STOP || request.command == CMD_MCV_STOP ||
               request.command == CMD_DISARM);
  check_uart_health();
  if (stop || admit_normal(&request)) {
    if (request.result == PROTOCOL_OK && request.command == CMD_MCV_TXSTAT) txstat_reply(&reply);
    else CommandDispatch_Execute(&request, &reply);
    if (reply.size != 0u) send_reply(&reply, stop ? UART_TX_CRITICAL : UART_TX_NORMAL);
  }
  /* A rejected extension (including malformed input and TX backpressure)
   * consumes any unused ARM. Never disarm a transaction already executing. */
  if (request.software_down && Safety_CheckMotionPermit() == SAFETY_PERMIT_GRANTED) {
    Safety_DisarmMotion();
  }
}

static void reject_line(UartRxReject reason)
{
  ProtocolReply reply;
  bool stop = reason == UART_RX_TOO_LONG;
  if (!stop && !admit_normal(NULL)) return;
  CommandDispatch_RejectLine(stop, &reply);
  send_reply(&reply, stop ? UART_TX_CRITICAL : UART_TX_NORMAL);
}
#endif

void App_Init(void)
{
  DevicesResult_t devices_result;
  MotionResult_t motion_result = Motion_Init();
  Safety_Init(motion_result == MOTION_OK);
  UartApp_Init();
  devices_result = Devices_Init();
  if (devices_result == DEVICES_INIT_FAILED) Safety_ReportFault(SAFETY_FAULT_FLUID);
  Encoder_Init();
  App_BootIdInit();
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
  rx_fault_count = tx_fault_count = 0u;
  uart_fault_active = false;
  check_uart_health();
  CommandDispatch_Init();
  waiting_normal.size = 0u;
  waiting_stop.size = 0u;
  tx_stats.rejected = 0u;
  tx_stats.normal_full = 0u;
  tx_stats.critical_full = 0u;
  tx_stats.dropped = 0u;
  led_toggle_ms = HAL_GetTick();
#endif
  Safety_Service(HAL_GetTick());
}

void App_Service(void)
{
  uint32_t now = HAL_GetTick();
  service_boot_id(now);
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
  UartTx_Service();
  check_uart_health();
#endif
  Safety_Service(now);
  Devices_Service(now);
#if defined(MCV_PROTOCOL_ENABLE) && MCV_PROTOCOL_ENABLE
  flush_reply(&waiting_stop, UART_TX_CRITICAL);
  if (waiting_stop.size == 0u) {
    ProtocolReply stop_reply;
    if (CommandDispatch_TakeStopReply(&stop_reply)) send_reply(&stop_reply, UART_TX_CRITICAL);
  }
  flush_reply(&waiting_normal, UART_TX_NORMAL);
  if (waiting_normal.size == 0u && UartTx_CanEnqueue(UART_TX_NORMAL)) {
    ProtocolReply fluid_reply;
    if (CommandDispatch_TakeFluidReply(&fluid_reply)) send_reply(&fluid_reply, UART_TX_NORMAL);
  }
  UartRx_Service(handle_line, reject_line);
  check_uart_health();
  if ((uint32_t)(now - led_toggle_ms) >= 500u) {
    led_toggle_ms = now;
    HAL_GPIO_TogglePin(BOARD_LED_GPIO_Port, BOARD_LED_Pin);
  }
#else
  UartApp_Service();
#endif
}

/** HAL update callback. ISR only; timer is the originating HAL handle. */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *timer)
{
  Motion_OnTimerElapsed(timer);
}
