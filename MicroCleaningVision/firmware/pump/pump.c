/* pump.c — 板级 PB0 流体输出，兼容既有 pump 接口。 */
#include "pump.h"

#include <stdbool.h>

#include "fluid_output_config.h"
#include "stm32f10x_gpio.h"
#include "stm32f10x_rcc.h"

static void fluid_output_write(bool active) {
  if (active == (FW_FLUID_OUTPUT_ACTIVE_HIGH != 0)) {
    GPIO_SetBits(GPIOB, GPIO_Pin_0);
  } else {
    GPIO_ResetBits(GPIOB, GPIO_Pin_0);
  }
}

void pump_init(void) {
  GPIO_InitTypeDef gpio;

  RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOB, ENABLE);
  /* 先预置当前板型的关闭电平，再设为推挽输出。 */
  fluid_output_write(false);
  gpio.GPIO_Pin = GPIO_Pin_0;
  gpio.GPIO_Speed = GPIO_Speed_2MHz;
  gpio.GPIO_Mode = GPIO_Mode_Out_PP;
  GPIO_Init(GPIOB, &gpio);
}

void pump_on(void) {
  fluid_output_write(true);
}

void pump_off(void) {
  fluid_output_write(false);
}
