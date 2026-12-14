/*
 * Electrical levels and shared motion settings.
 * CubeMX supplies the clocks and pin modes. Levels below refer to MCU pins.
 * Motion uses open drain and needs a verified external interface.
 */
#ifndef MCV_BOARD_CONFIG_H
#define MCV_BOARD_CONFIG_H

#define BOARD_HSE_HZ                 8000000u
#define BOARD_MOTION_DEFAULT_HZ      500u
#define BOARD_MOTION_MIN_HZ          10u
#define BOARD_MOTION_MAX_HZ          20000u
#define BOARD_MOTION_MAX_PULSES      20000u

#define BOARD_PULSE_ACTIVE_HIGH      0u
#define BOARD_PULSE_IDLE_HIGH        1u
#define BOARD_DIR_IDLE_HIGH          1u
#define BOARD_X_DIR_FWD_HIGH         0u
#define BOARD_X_DIR_REV_HIGH         1u
#define BOARD_Y_DIR_FWD_HIGH         1u
#define BOARD_Y_DIR_REV_HIGH         0u
#define SM_Z_DIR_INVERT              1u
#define BOARD_Z_DIR_UP_HIGH          SM_Z_DIR_INVERT
#define BOARD_Z_DIR_DOWN_HIGH        (1u - SM_Z_DIR_INVERT)
#define BOARD_Z_LIMIT_ACTIVE_HIGH    1u
#define BOARD_MOTOR_POWER_ACTIVE_HIGH 0u
#define BOARD_LED_ACTIVE_HIGH        0u

/* D4184 product specification, pending physical verification.
 * Match CubeMX push-pull / RESET for PB0 and PB6. */
#define PUMP_ACTIVE_HIGH             1u
#define VALVE_ACTIVE_HIGH            1u

#endif
