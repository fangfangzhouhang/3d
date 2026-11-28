"""F103 timed fluid output using the existing MCV1 executor and STOP path."""

from contextlib import contextmanager

from demo.fluid_output import FluidBackendContext, FluidOutputStatus, FluidPulseResult
from microcleaning.control_system.serial.f103_session import F103SerialSession
from microcleaning.control_system.serial.resource_lease import ResourceLease, device_resources
from microcleaning.control_system.serial.stm32_serial import STM32SerialController


class F103FluidOutput:
    def __init__(self, context: FluidBackendContext):
        self._context = context
        self.confirmation_lines = (
            f"实机泵测试 · {context.motion_port} · 确认后将驱动真实流体输出。",
        )

    @contextmanager
    def session(self, cancellation):
        context = self._context
        with ResourceLease(device_resources(context.motion_port, context.position_path)):
            serial = F103SerialSession(port=context.motion_port, serial_factory=context.motion_serial_factory,
                                       cancellation=cancellation)
            controller = STM32SerialController(session=serial, arm_pump=True, max_pump_duration_ms=30000)
            try:
                yield F103FluidSession(serial, controller)
            finally:
                try:
                    controller.close()
                finally:
                    serial.close()


class F103FluidSession:
    def __init__(self, serial, controller):
        self._serial = serial
        self._controller = controller

    def status(self):
        status = self._controller.status()
        return FluidOutputStatus(estop_latched=status.estop_active, active=status.pump_active)

    def pulse(self, request, approval):
        receipt = self._controller.execute(request, approval, done_timeout=request.duration_ms / 1000 + 2)
        completed = receipt.success and receipt.controller_state == "DONE"
        inactive_or_rejected = receipt.error_code in {"ESTOP", "STOPPED", "BAD_DURATION", "BUSY"}
        return FluidPulseResult(completed, receipt.error_code, not (completed or inactive_or_rejected))

    def stop(self):
        if not self._serial.is_open:
            return None
        response = self._controller.stop()
        return response.kind == "DONE" and response.action_id == "STOP"


def create_backend(options, context):
    if options or not context.motion_port:
        raise ValueError("The F103 driver uses the existing explicit motion port and accepts no extra options")
    return F103FluidOutput(context)
