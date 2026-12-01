/*
 * Minimal register and IRQ substitute for the host motion tests.
 * Tests include the generated main.h and tim.h for the production mapping.
 */
#ifndef MOTION_TEST_HAL_H
#define MOTION_TEST_HAL_H

#include <stdint.h>

typedef struct {
  volatile uint32_t MODER;
  volatile uint32_t OTYPER;
  volatile uint32_t PUPDR;
  volatile uint32_t IDR;
  volatile uint32_t ODR;
  volatile uint32_t BSRR;
} GPIO_TypeDef;

extern GPIO_TypeDef gpio_a, gpio_b, gpio_c, gpio_f, gpio_h;
#define GPIOA (&gpio_a)
#define GPIOB (&gpio_b)
#define GPIOC (&gpio_c)
#define GPIOF (&gpio_f)
#define GPIOH (&gpio_h)
#define __HAL_RCC_GPIOA_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOB_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOC_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOF_CLK_ENABLE() ((void)0)
#define __HAL_RCC_GPIOH_CLK_ENABLE() ((void)0)

typedef struct { volatile uint32_t CR, SR, DR; } RNG_TypeDef;
extern RNG_TypeDef rng_model;
#define RNG (&rng_model)
#define __HAL_RCC_RNG_CLK_ENABLE() ((void)0)
#define RNG_CR_RNGEN (1u << 2)
#define RNG_SR_DRDY (1u << 0)
#define RNG_SR_CECS (1u << 1)
#define RNG_SR_SECS (1u << 2)
#define RNG_SR_CEIS (1u << 5)
#define RNG_SR_SEIS (1u << 6)

#define GPIO_PIN_0  (1u << 0)
#define GPIO_PIN_1  (1u << 1)
#define GPIO_PIN_3  (1u << 3)
#define GPIO_PIN_4  (1u << 4)
#define GPIO_PIN_5  (1u << 5)
#define GPIO_PIN_6  (1u << 6)
#define GPIO_PIN_7  (1u << 7)
#define GPIO_PIN_9  (1u << 9)
#define GPIO_PIN_10 (1u << 10)
#define GPIO_PIN_11 (1u << 11)
#define GPIO_PIN_12 (1u << 12)
#define GPIO_PIN_13 (1u << 13)
#define GPIO_PIN_15 (1u << 15)
#define GPIO_PULLUP 1u
#define GPIO_PULLDOWN 2u
#define GPIO_NOPULL 0u
#define GPIO_MODE_INPUT 0u
#define GPIO_MODE_OUTPUT_PP 1u
#define GPIO_MODE_OUTPUT_OD 0x11u
#define GPIO_MODE_ANALOG 3u
#define GPIO_SPEED_FREQ_LOW 0u

typedef enum { GPIO_PIN_RESET, GPIO_PIN_SET } GPIO_PinState;
typedef struct { uint32_t Pin, Mode, Pull, Speed; } GPIO_InitTypeDef;
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state);
void HAL_GPIO_Init(GPIO_TypeDef *port, GPIO_InitTypeDef *mode);

typedef struct {
  volatile uint32_t CR1, DIER, SR, EGR, CNT, PSC, ARR;
} TIM_TypeDef;

typedef struct { TIM_TypeDef *Instance; } TIM_HandleTypeDef;
typedef enum { TIM3_IRQn, TIM4_IRQn, TIM5_IRQn } IRQn_Type;

#define TIM_CR1_CEN     1u
#define TIM_CR1_URS     (1u << 2)
#define TIM_CR1_DIR     (1u << 4)
#define TIM_CR1_CMS     (3u << 5)
#define TIM_CR1_ARPE    (1u << 7)
#define TIM_DIER_UIE    1u
#define TIM_FLAG_UPDATE 1u
#define TIM_EGR_UG      1u
#define __HAL_TIM_CLEAR_FLAG(timer, flags) ((timer)->Instance->SR &= ~(flags))

uint32_t __get_PRIMASK(void);
void __set_PRIMASK(uint32_t mask);
void __disable_irq(void);
void __DMB(void);
void HAL_NVIC_ClearPendingIRQ(IRQn_Type irq);
uint32_t HAL_GetTick(void);
void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin);
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *timer);

#endif
