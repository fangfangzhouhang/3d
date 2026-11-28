/* Use the production command entry and PB0 driver with fake board I/O. */
#define main stage2_firmware_main
#include "../main.c"
#undef main

#include <assert.h>

#include "fake_stm32.h"

#ifndef TEST_EXPECT_FLUID_ACTIVE_HIGH
#define TEST_EXPECT_FLUID_ACTIVE_HIGH 0
#endif

#if TEST_EXPECT_FLUID_ACTIVE_HIGH
#define EXPECTED_ACTIVE_LEVEL GPIO_Pin_0
#define EXPECTED_INACTIVE_LEVEL 0u
#else
#define EXPECTED_ACTIVE_LEVEL 0u
#define EXPECTED_INACTIVE_LEVEL GPIO_Pin_0
#endif

static void command(const char *text, const char *expected) {
  fake_uart_clear();
  while (*text != '\0') feed_byte(*text++);
  feed_byte('\r');
  feed_byte('\n');
  assert(strcmp(fake_uart_output(), expected) == 0);
}

static void assert_output(uint16_t level) {
  assert((GPIOB->output & GPIO_Pin_0) == level);
}

int main(void) {
  fake_board_reset();
  /* Force the opposite latch value before initialising the output. */
  GPIOB->output = GPIO_Pin_1 | EXPECTED_ACTIVE_LEVEL;
  pump_init();
  assert(GPIOB->output_at_init[0] == EXPECTED_INACTIVE_LEVEL);
  assert(GPIOB->output == (GPIO_Pin_1 | EXPECTED_INACTIVE_LEVEL));
  pump_on();
  assert(GPIOB->output == (GPIO_Pin_1 | EXPECTED_ACTIVE_LEVEL));
  pump_off();
  assert(GPIOB->output == (GPIO_Pin_1 | EXPECTED_INACTIVE_LEVEL));

  fake_board_reset();
  GPIOB->output = EXPECTED_ACTIVE_LEVEL;
  board_init();
  assert(GPIOB->output_at_init[0] == EXPECTED_INACTIVE_LEVEL);
  assert_output(EXPECTED_INACTIVE_LEVEL);
  command("MCV1|PUMP|stop1|5000", "MCV1|ACK|stop1\r\n");
  assert_output(EXPECTED_ACTIVE_LEVEL);
  command("STOP", "MCV1|ERR|stop1|STOPPED\r\nMCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\nSTEP_STOPPED\r\n");
  assert_output(EXPECTED_INACTIVE_LEVEL);

  command("MCV1|PUMP|stop2|30000", "MCV1|ACK|stop2\r\n");
  assert_output(EXPECTED_ACTIVE_LEVEL);
  command("MCV1|STOP", "MCV1|ERR|stop2|STOPPED\r\nMCV1|ACK|STOP\r\nMCV1|DONE|STOP\r\n");
  assert_output(EXPECTED_INACTIVE_LEVEL);

  command("MCV1|PUMP|estop1|10000", "MCV1|ACK|estop1\r\n");
  assert_output(EXPECTED_ACTIVE_LEVEL);
  fake_uart_clear();
  GPIOB->input |= GPIO_Pin_12;
  service_safety();
  assert_output(EXPECTED_INACTIVE_LEVEL);
  flush_pump_responses();
  assert(strcmp(fake_uart_output(), "MCV1|ERR|estop1|ESTOP\r\n") == 0);
  GPIOB->input &= (uint16_t)~GPIO_Pin_12;
  command("MCV1|PUMP|estop_latched|30000", "MCV1|ERR|estop_latched|ESTOP\r\n");
  assert_output(EXPECTED_INACTIVE_LEVEL);
  printf("test_fluid_output_polarity: PASS (PB0 active-%s, safe init, STOP, MCV1 STOP, latched ESTOP)\n",
         TEST_EXPECT_FLUID_ACTIVE_HIGH ? "high" : "low");
  return 0;
}
