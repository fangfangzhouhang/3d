/*
 * Pin names for the frozen Stage 3 board mapping.
 * CubeMX generates the physical pins in main.h. Use these board
 * names in BSP and configuration; application logic does not own GPIO pins.
 */
#ifndef MCV_BOARD_PINS_H
#define MCV_BOARD_PINS_H

#include "main.h"

#define BOARD_PIN(label)       { label##_GPIO_Port, label##_Pin }

#define BOARD_X_PULSE          BOARD_PIN(MOTION_X_PUL)
#define BOARD_X_DIRECTION      BOARD_PIN(MOTION_X_DIR)
#define BOARD_Y_PULSE          BOARD_PIN(MOTION_Y_PUL)
#define BOARD_Y_DIRECTION      BOARD_PIN(MOTION_Y_DIR)
#define BOARD_Z_PULSE          BOARD_PIN(MOTION_Z_PUL)
#define BOARD_Z_DIRECTION      BOARD_PIN(MOTION_Z_DIR)
#define BOARD_Z_LIMIT_UP        BOARD_PIN(MOTION_Z_LIMIT_UP)
#define BOARD_Z_LIMIT_DOWN      BOARD_PIN(MOTION_Z_LIMIT_DOWN)
/* CubeMX retained its legacy PC3 label. This input never grants ARM. */
#define BOARD_MOTOR_POWER      BOARD_PIN(ARM_INPUT)
#define BOARD_LED0             BOARD_PIN(BOARD_LED)

#define BOARD_WATER_PUMP       BOARD_PIN(WATER_PUMP_MOS)
#define BOARD_VALVE            BOARD_PIN(VALVE_MOS)
#define BOARD_AIR_PUMP         BOARD_PIN(AIR_PUMP_RESERVED)
#define BOARD_FAN              BOARD_PIN(FAN_RESERVED)
#define BOARD_BUZZER           BOARD_PIN(BUZZER_RESERVED)
#define BOARD_PRESSURE_ADC     BOARD_PIN(PRESSURE_ADC_RESERVED)

#endif
