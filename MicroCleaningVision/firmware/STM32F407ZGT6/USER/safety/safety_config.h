/*
 * Physical Z limit inventory and foreground diagnostic timing.
 */
#ifndef MCV_SAFETY_CONFIG_H
#define MCV_SAFETY_CONFIG_H

#define SAFETY_LIMIT_INSTALL_UNKNOWN   0
#define SAFETY_LIMIT_NOT_INSTALLED     1
#define SAFETY_LIMIT_INSTALLED         2

/* Site owner confirmed only the upper sensor is physically installed. */
#ifndef SAFETY_Z_UP_INSTALLATION
#define SAFETY_Z_UP_INSTALLATION       SAFETY_LIMIT_INSTALLED
#endif
#ifndef SAFETY_Z_DOWN_INSTALLATION
#define SAFETY_Z_DOWN_INSTALLATION     SAFETY_LIMIT_NOT_INSTALLED
#endif

#if SAFETY_Z_UP_INSTALLATION < SAFETY_LIMIT_INSTALL_UNKNOWN || SAFETY_Z_UP_INSTALLATION > SAFETY_LIMIT_INSTALLED || \
    SAFETY_Z_DOWN_INSTALLATION < SAFETY_LIMIT_INSTALL_UNKNOWN || SAFETY_Z_DOWN_INSTALLATION > SAFETY_LIMIT_INSTALLED
#error Invalid Z limit installation setting
#endif

/* Diagnostic settling only. The pulse path always reads raw GPIO. */
#define SAFETY_Z_LIMIT_DEBOUNCE_MS 20u

#endif
