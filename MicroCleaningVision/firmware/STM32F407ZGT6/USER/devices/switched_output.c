#include "switched_output.h"
#include "safety.h"

static bool pin_is_push_pull_output(BoardPin_t pin)
{
  uint32_t mask = pin.pin;
  uint32_t shift = 0u;
  if (pin.port == 0 || mask == 0u || (mask & (mask - 1u)) != 0u) return false;
  while ((mask & 1u) == 0u) {
    mask >>= 1u;
    shift += 2u;
  }
  return ((pin.port->MODER >> shift) & 3u) == 1u &&
         (pin.port->OTYPER & pin.pin) == 0u;
}

static bool latch_matches(const SwitchedOutput *output, bool active)
{
  return ((output->pin.port->ODR & output->pin.pin) != 0u) == (active == output->active_high);
}

static SwitchedOutputResult_t write_level(SwitchedOutput *output, bool active)
{
  BoardPin_t pin = output->pin;
  bool high = active == output->active_high;
  HAL_GPIO_WritePin(pin.port, pin.pin, high ? GPIO_PIN_SET : GPIO_PIN_RESET);
  if (!latch_matches(output, active)) {
    output->state = SWITCH_OUTPUT_FAULT;
    return SWITCH_OUTPUT_READBACK_ERROR;
  }
  output->state = active ? SWITCH_OUTPUT_ON : SWITCH_OUTPUT_OFF;
  return SWITCH_OUTPUT_OK;
}

SwitchedOutputResult_t SwitchedOutput_Init(SwitchedOutput *output, BoardPin_t pin, bool active_high)
{
  SwitchedOutputResult_t result;
  output->pin = pin;
  output->active_high = active_high;
  output->initialized = false;
  output->state = SWITCH_OUTPUT_FAULT;
  if (!pin_is_push_pull_output(pin)) return SWITCH_OUTPUT_BAD_CONFIG;
  result = write_level(output, false);
  output->initialized = result == SWITCH_OUTPUT_OK;
  return result;
}

SwitchedOutputState_t SwitchedOutput_GetState(const SwitchedOutput *output)
{
  if (!output->initialized || output->state == SWITCH_OUTPUT_FAULT) return output->state;
  if (!pin_is_push_pull_output(output->pin) ||
      !latch_matches(output, output->state == SWITCH_OUTPUT_ON)) return SWITCH_OUTPUT_FAULT;
  return output->state;
}

SwitchedOutputResult_t SwitchedOutput_Set(SwitchedOutput *output, bool active)
{
  SwitchedOutputState_t state;
  SwitchedOutputResult_t result;
  uint32_t mask;
  if (!output->initialized) return SWITCH_OUTPUT_NOT_INITIALIZED;
  if (!pin_is_push_pull_output(output->pin)) {
    output->state = SWITCH_OUTPUT_FAULT;
    return SWITCH_OUTPUT_BAD_CONFIG;
  }
  state = SwitchedOutput_GetState(output);
  if (!active) {
    return state == SWITCH_OUTPUT_OFF ? SWITCH_OUTPUT_ALREADY : write_level(output, false);
  }
  if (state == SWITCH_OUTPUT_FAULT) {
    output->state = SWITCH_OUTPUT_FAULT;
    return SWITCH_OUTPUT_READBACK_ERROR;
  }

  /* Serialize the final permit check and activation against timer interrupts. */
  mask = __get_PRIMASK();
  __disable_irq();
  __DMB();
  if (Safety_CheckMotionPermit() != SAFETY_PERMIT_GRANTED) result = SWITCH_OUTPUT_BLOCKED;
  else result = state == SWITCH_OUTPUT_ON ? SWITCH_OUTPUT_ALREADY : write_level(output, true);
  __DMB();
  __set_PRIMASK(mask);
  return result;
}
