#ifndef STAGE2_FLUID_OUTPUT_CONFIG_H
#define STAGE2_FLUID_OUTPUT_CONFIG_H

/* PB0: 0 for the current active-low relay, 1 for an active-high output stage. */
#ifndef FW_FLUID_OUTPUT_ACTIVE_HIGH
#define FW_FLUID_OUTPUT_ACTIVE_HIGH 0
#endif

#if FW_FLUID_OUTPUT_ACTIVE_HIGH != 0 && FW_FLUID_OUTPUT_ACTIVE_HIGH != 1
#error "FW_FLUID_OUTPUT_ACTIVE_HIGH must be 0 or 1"
#endif

#endif
