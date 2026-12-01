/*
 * Placeholder encoder API for a future board revision.
 * No pins, interrupt, capture channels or calibrated resolution are assigned.
 */
#ifndef MCV_ENCODER_H
#define MCV_ENCODER_H

#include "motion_types.h"

/** Initialize the reserved API. No hardware action. Foreground at init. */
void Encoder_Init(void);

/** Return false and leave count untouched because no encoder is available.
 * Foreground only, including during motion; axis selects the future channel.
 */
bool Encoder_GetCount(MotionAxis_t axis, int32_t *count);

/** Return false because no counter exists. Foreground only. */
bool Encoder_Reset(MotionAxis_t axis);

#endif
