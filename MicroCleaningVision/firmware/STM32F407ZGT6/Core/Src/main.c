/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * <h2><center>&copy; Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.</center></h2>
  *
  * This software component is licensed by ST under BSD 3-Clause license,
  * the "License"; You may not use this file except in compliance with the
  * License. You may obtain a copy of the License at:
  *                        opensource.org/licenses/BSD-3-Clause
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "dma.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "app.h"
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
volatile uint32_t g_mcv_boot_stage; /* R1: 1 GPIO, 2 HSE, 3 PLL, 4 switch, 5 tick, 6 peripherals, 7 app, 8 loop. */

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{
  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_StatusTypeDef init_status = HAL_Init();
  g_mcv_boot_stage = 1U;

  /* USER CODE BEGIN Init */
  /* Assert actuator defaults before oscillator and peripheral startup. */
  MX_GPIO_Init();
  /* USER CODE END Init */

  /* Configure the system clock */
  if (init_status != HAL_OK) Error_Handler();
  SystemClock_Config();
  g_mcv_boot_stage = 6U;

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_DMA_Init();
  MX_USART3_UART_Init();
  MX_TIM3_Init();
  MX_TIM4_Init();
  MX_TIM5_Init();
  /* USER CODE BEGIN 2 */
  g_mcv_boot_stage = 7U;
  App_Init();
  g_mcv_boot_stage = 8U;

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
    App_Service();
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
/*
 * R1 boot path for the 8 MHz F407ZG board. No GPIOA writes in clock
 * recovery. Keep HSI running. Bound each wait independently of the tick.
 * The deadline is in ms when ticks work, and in iterations otherwise.
 */
typedef char R1_Requires_8MHz_HSE_16MHz_HSI[
  (HSE_VALUE == 8000000U && HSI_VALUE == 16000000U) ? 1 : -1];
static int Boot_Wait(volatile uint32_t *reg, uint32_t mask, uint32_t expected)
{
  uint32_t since = HAL_GetTick();
  uint32_t left = 800000U;
  do {
    if ((*reg & mask) == expected) return 1;
  } while (--left && (uint32_t)(HAL_GetTick() - since) < 100U);
  return 0;
}

/* Only entered BEFORE App_Init. Never report an application HELLO,
 * a position or a motion permit in fallback. An idle or broken UART
 * cannot stall the poll loop. There is no parser for actuator commands. */
static void MCV_ClockFault(const char *reason)
{
  GPIO_InitTypeDef io = {0};
  const char *next = "";
  uint32_t pending = 0U;
  uint32_t pclk = HSI_VALUE;
  __disable_irq();
  SysTick->CTRL = 0U;
  g_mcv_boot_stage |= 0x80000000U;
  SET_BIT(RCC->CR, RCC_CR_HSION);
  MODIFY_REG(RCC->CFGR, RCC_CFGR_SW, RCC_CFGR_SW_HSI);
  if (!Boot_Wait(&RCC->CR, RCC_CR_HSIRDY, RCC_CR_HSIRDY) ||
      !Boot_Wait(&RCC->CFGR, RCC_CFGR_SWS, RCC_CFGR_SWS_HSI)) {
    /* No trustworthy clock switch. Do not touch prescalers while PLL may
     * still drive the core. Only attempt a diagnostic with the observed
     * clock tree. No output or timing guarantee if clocks are unstable. */
    g_mcv_boot_stage = 0x800000ffU;
    reason = "ERR: BOOT_R1 HSI_UNCONFIRMED LOCKED\r\n";
    SystemCoreClockUpdate();
    pclk = HAL_RCC_GetPCLK1Freq();
  } else {
    CLEAR_BIT(RCC->CFGR, RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2);
    CLEAR_BIT(RCC->CR, RCC_CR_PLLON);
    SystemCoreClock = HSI_VALUE;
  }
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_USART3_CLK_ENABLE();
  __HAL_RCC_USART3_FORCE_RESET();
  __HAL_RCC_USART3_RELEASE_RESET();
  io.Pin = GPIO_PIN_10 | GPIO_PIN_11;
  io.Mode = GPIO_MODE_AF_PP;
  io.Pull = GPIO_NOPULL;
  io.Speed = GPIO_SPEED_FREQ_VERY_HIGH;
  io.Alternate = GPIO_AF7_USART3;
  HAL_GPIO_Init(GPIOC, &io);
  USART3->BRR = (pclk + 57600U) / 115200U;
  USART3->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
  for (;;) {
    uint32_t flags = USART3->SR;
    if ((flags & (USART_SR_RXNE | USART_SR_ORE | USART_SR_NE | USART_SR_FE | USART_SR_PE)) != 0U) {
      uint32_t b = USART3->DR & 255U;
      if ((flags & (USART_SR_ORE | USART_SR_NE | USART_SR_FE | USART_SR_PE)) != 0U) {
        pending = 0U;
      } else if (b == '\r' || b == '\n') {
        if (pending && !*next) next = reason;
        pending = 0U;
      } else {
        pending = 1U;
      }
    }
    if (*next && (flags & USART_SR_TXE)) USART3->DR = (uint8_t)*next++;
  }
}

void SystemClock_Config(void)
{
  g_mcv_boot_stage = 2U;
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);
  if ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI ||
      (RCC->CR & (RCC_CR_PLLON | RCC_CR_PLLRDY)) != 0U) {
    MCV_ClockFault("ERR: BOOT_R1 CLOCK_STATE LOCKED\r\n");
  }
  SET_BIT(RCC->CR, RCC_CR_HSEON);
  if (!Boot_Wait(&RCC->CR, RCC_CR_HSERDY, RCC_CR_HSERDY)) {
    MCV_ClockFault("ERR: BOOT_R1 HSE LOCKED\r\n");
  }
  g_mcv_boot_stage = 3U;
  /* M=8, N=336, P=2 (encoding zero), Q=7. Preserve reserved bits. */
  MODIFY_REG(RCC->PLLCFGR, RCC_PLLCFGR_PLLM | RCC_PLLCFGR_PLLN | RCC_PLLCFGR_PLLP |
             RCC_PLLCFGR_PLLSRC | RCC_PLLCFGR_PLLQ,
             8U | (336U << 6U) | RCC_PLLCFGR_PLLSRC_HSE | (7U << 24U));
  SET_BIT(RCC->CR, RCC_CR_PLLON);
  if (!Boot_Wait(&RCC->CR, RCC_CR_PLLRDY, RCC_CR_PLLRDY)) {
    MCV_ClockFault("ERR: BOOT_R1 PLL LOCKED\r\n");
  }
  g_mcv_boot_stage = 4U;
  __HAL_FLASH_SET_LATENCY(FLASH_LATENCY_5);
  if (__HAL_FLASH_GET_LATENCY() != FLASH_LATENCY_5) {
    MCV_ClockFault("ERR: BOOT_R1 FLASH LOCKED\r\n");
  }
  MODIFY_REG(RCC->CFGR, RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2,
             RCC_CFGR_PPRE1_DIV4 | RCC_CFGR_PPRE2_DIV2);
  MODIFY_REG(RCC->CFGR, RCC_CFGR_SW, RCC_CFGR_SW_PLL);
  if (!Boot_Wait(&RCC->CFGR, RCC_CFGR_SWS, RCC_CFGR_SWS_PLL)) {
    MCV_ClockFault("ERR: BOOT_R1 SWITCH LOCKED\r\n");
  }
  SystemCoreClock = HAL_RCC_GetSysClockFreq();
  g_mcv_boot_stage = 5U;
  if (SystemCoreClock != 168000000U || HAL_RCC_GetPCLK1Freq() != 42000000U ||
      HAL_RCC_GetPCLK2Freq() != 84000000U || HAL_InitTick(TICK_INT_PRIORITY) != HAL_OK) {
    MCV_ClockFault("ERR: BOOT_R1 CLOCK_CHECK LOCKED\r\n");
  }
  /* Do not let a non-running SysTick strand later HAL DMA initialization. */
  {
    uint32_t first = HAL_GetTick();
    uint32_t left = 800000U;
    while (first == HAL_GetTick() && --left) { __NOP(); }
    if (!left) MCV_ClockFault("ERR: BOOT_R1 TICK LOCKED\r\n");
  }
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  if (g_mcv_boot_stage == 1U || g_mcv_boot_stage == 6U) {
    MCV_ClockFault("ERR: BOOT_R1 PERIPHERAL LOCKED\r\n");
  }
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */

/************************ (C) COPYRIGHT STMicroelectronics *****END OF FILE****/
