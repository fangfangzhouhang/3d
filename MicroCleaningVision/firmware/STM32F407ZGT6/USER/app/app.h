/*
 * Foreground application lifecycle. CubeMX main calls this after HAL init.
 * Stage 3.1 retains the Stage 2 UART bench entry without motion commands.
 */
#ifndef MCV_APP_H
#define MCV_APP_H

#include <stdbool.h>

/** Initialize motion, encoder reservation and UART after MX init. Call once
 * in the foreground before any motion. No return value or serial handshake.
 */
void App_Init(void);
void App_BootIdInit(void);
/* 32 hex digits on success, PENDING or UNAVAILABLE otherwise. */
const char *App_GetBootId(void);
bool App_BootIdReady(void);

/** Service UART without blocking. Call in the main loop, including during
 * motion. No return value and no ISR use.
 */
void App_Service(void);

#endif
