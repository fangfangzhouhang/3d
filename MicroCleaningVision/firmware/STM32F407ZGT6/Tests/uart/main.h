#ifndef MCV_TEST_MAIN_H
#define MCV_TEST_MAIN_H

#include "usart.h"

typedef struct { uint32_t reserved; } GPIO_TypeDef;
extern GPIO_TypeDef fake_led_gpio;
#define BOARD_LED_GPIO_Port (&fake_led_gpio)
#define BOARD_LED_Pin 512U

void HAL_GPIO_TogglePin(GPIO_TypeDef *gpio, uint16_t pin);

#endif
