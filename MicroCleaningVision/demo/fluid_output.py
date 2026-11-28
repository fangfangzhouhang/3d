"""Backend contract and kiosk composition for timed fluid output."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
import re
from typing import Protocol

from demo import SerialFactory
from microcleaning.contracts import ActionRequest, SafetyDecision
from microcleaning.control_system.orchestration.workbench_events import Cancellation


@dataclass(frozen=True)
class FluidOutputStatus:
    estop_latched: bool
    active: bool


@dataclass(frozen=True)
class FluidPulseResult:
    completed: bool
    reason_code: str | None = None
    output_may_be_active: bool = False


class FluidOutputSession(Protocol):
    def status(self) -> FluidOutputStatus: ...

    def pulse(self, request: ActionRequest, approval: SafetyDecision) -> FluidPulseResult:
        """Execute one finite approved output. A cancelled wait must unblock for stop()."""
        ...

    def stop(self) -> bool | None:
        """Stop over the active connection. None means there was no open connection."""
        ...


class FluidOutputBackend(Protocol):
    confirmation_lines: tuple[str, ...]

    def session(self, cancellation: Cancellation) -> AbstractContextManager[FluidOutputSession]: ...


@dataclass(frozen=True)
class FluidBackendContext:
    motion_port: str | None
    position_path: Path
    motion_serial_factory: SerialFactory | None


def load_fluid_backend(spec: object, context: FluidBackendContext) -> FluidOutputBackend:
    """Select an installed driver module from kiosk config, before any device I/O."""
    if not isinstance(spec, dict) or not spec.keys() <= {"driver", "options"}:
        raise ValueError("Invalid fluid_output_backend settings")
    driver, options = spec.get("driver", "f103"), spec.get("options", {})
    if (not isinstance(driver, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", driver)
            or not isinstance(options, dict)):
        raise ValueError("Invalid fluid output driver or options")
    module = import_module(f"demo.fluid_backends.{driver}")
    return module.create_backend(options, context)
