/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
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

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32f4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define BOARD_LED_Pin GPIO_PIN_9
#define BOARD_LED_GPIO_Port GPIOF
#define ARM_INPUT_Pin GPIO_PIN_3
#define ARM_INPUT_GPIO_Port GPIOC
#define FAN_RESERVED_Pin GPIO_PIN_1
#define FAN_RESERVED_GPIO_Port GPIOA
#define PRESSURE_ADC_RESERVED_Pin GPIO_PIN_4
#define PRESSURE_ADC_RESERVED_GPIO_Port GPIOA
#define MOTION_X_PUL_Pin GPIO_PIN_6
#define MOTION_X_PUL_GPIO_Port GPIOA
#define MOTION_X_DIR_Pin GPIO_PIN_7
#define MOTION_X_DIR_GPIO_Port GPIOA
#define MOTION_Y_PUL_Pin GPIO_PIN_4
#define MOTION_Y_PUL_GPIO_Port GPIOC
#define MOTION_Y_DIR_Pin GPIO_PIN_5
#define MOTION_Y_DIR_GPIO_Port GPIOC
#define WATER_PUMP_MOS_Pin GPIO_PIN_0
#define WATER_PUMP_MOS_GPIO_Port GPIOB
#define BUZZER_RESERVED_Pin GPIO_PIN_1
#define BUZZER_RESERVED_GPIO_Port GPIOB
#define MOTION_Z_LIMIT_DOWN_Pin GPIO_PIN_10
#define MOTION_Z_LIMIT_DOWN_GPIO_Port GPIOB
#define MOTION_Z_LIMIT_UP_Pin GPIO_PIN_11
#define MOTION_Z_LIMIT_UP_GPIO_Port GPIOB
#define GPIO_RESERVED_Pin GPIO_PIN_12
#define GPIO_RESERVED_GPIO_Port GPIOB
#define MOTION_Z_PUL_Pin GPIO_PIN_13
#define MOTION_Z_PUL_GPIO_Port GPIOB
#define MOTION_Z_DIR_Pin GPIO_PIN_15
#define MOTION_Z_DIR_GPIO_Port GPIOB
#define VALVE_MOS_Pin GPIO_PIN_6
#define VALVE_MOS_GPIO_Port GPIOB
#define AIR_PUMP_RESERVED_Pin GPIO_PIN_7
#define AIR_PUMP_RESERVED_GPIO_Port GPIOB
/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */

/************************ (C) COPYRIGHT STMicroelectronics *****END OF FILE****/
