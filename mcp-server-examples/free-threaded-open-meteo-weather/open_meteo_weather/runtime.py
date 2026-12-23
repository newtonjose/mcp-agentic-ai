"""Free-threaded runtime checks and diagnostic model builder."""

import platform
import sys
from collections.abc import Callable
from typing import Literal

from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from pydantic import BaseModel, ConfigDict, Field

TransportMode = Literal["stdio", "streamable-http"]


class RuntimeInfo(BaseModel):
    """Read-only runtime diagnostics exposed via weather://runtime."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    python_version: str = Field(min_length=1)
    gil_enabled: bool
    free_threaded_active: bool
    worker_count: int = Field(ge=1)
    transport: TransportMode


def is_gil_enabled(gil_enabled_fn: Callable[[], bool] | None = None) -> bool:
    """Return True if the GIL is currently enabled (or unsupported in this build)."""
    if gil_enabled_fn is not None:
        return bool(gil_enabled_fn())
    checker = getattr(sys, "_is_gil_enabled", None)
    if callable(checker):
        return bool(checker())
    return True


def assert_free_threaded(gil_enabled_fn: Callable[[], bool] | None = None) -> None:
    """Fail fast unless running on a free-threaded Python 3.14t+ runtime."""
    if is_gil_enabled(gil_enabled_fn):
        raise WeatherServiceError(
            ErrorCode.UNSUPPORTED_RUNTIME,
            "Free-threaded Python 3.14t+ (GIL disabled) is required. "
            "Install and run with: uv python install 3.14t && uv run --python 3.14t",
        )


def build_runtime_info(
    worker_count: int,
    transport: TransportMode,
    gil_enabled_fn: Callable[[], bool] | None = None,
) -> RuntimeInfo:
    """Build a sanitized RuntimeInfo snapshot for diagnostics."""
    gil_enabled = is_gil_enabled(gil_enabled_fn)
    return RuntimeInfo(
        python_version=platform.python_version(),
        gil_enabled=gil_enabled,
        free_threaded_active=not gil_enabled,
        worker_count=worker_count,
        transport=transport,
    )
