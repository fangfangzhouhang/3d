/*
 * TIM3/4/5 timing and fixed Z transmission parameters for Stage 3.1.
 * APB1 timer input is 84 MHz with the retained 8 MHz HSE clock tree.
 * The Z constants are nominal parameters. This stage issues pulse counts.
 */
#ifndef MCV_MOTION_CONFIG_H
#define MCV_MOTION_CONFIG_H

#define MOTION_TIMER_INPUT_HZ         84000000u
#define MOTION_TIMER_PRESCALER        83u
#define MOTION_TIMER_COUNTER_HZ       (MOTION_TIMER_INPUT_HZ / (MOTION_TIMER_PRESCALER + 1u))
#define MOTION_MAX_16_BIT_ARR         65535u

#define MOTION_Z_PULSES_PER_REV       5000u
#define MOTION_Z_LEAD_UM              5000u
#define MOTION_Z_NOMINAL_STROKE_UM    50000u
#define MOTION_Z_PULSES_PER_MM        1000u

#endif
