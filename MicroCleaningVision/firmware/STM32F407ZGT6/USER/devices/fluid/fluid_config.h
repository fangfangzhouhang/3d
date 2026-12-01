#ifndef MCV_FLUID_CONFIG_H
#define MCV_FLUID_CONFIG_H

/* Production stays disabled until wiring, restart behavior and fluid timing
 * have been commissioned together. Overrides are used only in host fixtures. */
#ifndef MCV_FLUID_COMMISSIONED
#define MCV_FLUID_COMMISSIONED 0
#endif

#define FLUID_MIN_DURATION_MS 100u
#define FLUID_MAX_DURATION_MS 2000u
#define FLUID_LEGACY_DURATION_MS 300u

#if MCV_FLUID_COMMISSIONED
#if !defined(FLUID_VALVE_PREPARE_MS) || !defined(FLUID_RESIDUAL_WAIT_MS) || !defined(FLUID_FAULT_CLOSE_CONFIRMED)
#error Supply verified prepare/residual timings and fault policy
#endif
#if FLUID_FAULT_CLOSE_CONFIRMED != 1 || FLUID_VALVE_PREPARE_MS > 0x7fffffffu || FLUID_RESIDUAL_WAIT_MS > 0x7fffffffu
#error Invalid fluid commissioning profile
#endif
#endif

#endif
