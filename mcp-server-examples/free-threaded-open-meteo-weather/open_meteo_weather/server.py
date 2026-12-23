"""MCPServer adapter exposing validated Open-Meteo weather tools and diagnostics."""

import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from open_meteo_weather.client import OpenMeteoClient, WeatherClient
from open_meteo_weather.errors import WeatherServiceError
from open_meteo_weather.loop_pool import LoopPool
from open_meteo_weather.models import (
    BatchForecastSummary,
    Coordinates,
    CurrentWeather,
    ForecastResponse,
)
from open_meteo_weather.runtime import TransportMode, build_runtime_info
from open_meteo_weather.service import WeatherService

logger = logging.getLogger("open_meteo_weather.server")

ClientFactory = Callable[[], WeatherClient]


@dataclass(frozen=True)
class ServerAppContext:
    """Typed lifespan context holding the active LoopPool and WeatherService."""

    pool: LoopPool
    service: WeatherService
    worker_count: int
    transport: TransportMode


def _raise_tool_error(err: WeatherServiceError) -> None:
    """Raise a sanitized MCPServer ToolError with code and concise message."""
    raise ToolError(f"{err.public_error.code}: {err.public_error.message}") from err


def create_server(
    *,
    client_factory: ClientFactory | None = None,
    worker_count: int = 1,
    transport: TransportMode = "stdio",
) -> MCPServer[ServerAppContext]:
    """Create and configure the MCPServer weather instance backed by LoopPool."""
    factory: ClientFactory = client_factory if client_factory is not None else OpenMeteoClient

    @asynccontextmanager
    async def lifespan(_server: MCPServer[ServerAppContext]) -> AsyncIterator[ServerAppContext]:
        pool = LoopPool(workers=worker_count, client_factory=factory)
        await pool.start()
        service = WeatherService(pool)
        info = build_runtime_info(worker_count=pool.worker_count, transport=transport)
        logger.info(
            "server_starting",
            extra={
                "python_version": info.python_version,
                "gil_enabled": info.gil_enabled,
                "worker_count": info.worker_count,
                "transport": info.transport,
            },
        )
        try:
            yield ServerAppContext(
                pool=pool,
                service=service,
                worker_count=pool.worker_count,
                transport=transport,
            )
        finally:
            await pool.stop()
            logger.info("server_stopped")

    mcp: MCPServer[ServerAppContext] = MCPServer("weather", lifespan=lifespan)

    @mcp.tool()
    async def get_current_weather(
        latitude: float,
        longitude: float,
        ctx: Context[ServerAppContext, object],
    ) -> CurrentWeather:
        """Get validated current weather conditions for a geographic location.

        Args:
            latitude: Decimal latitude in [-90, 90].
            longitude: Decimal longitude in [-180, 180].
        """
        app_ctx = ctx.request_context.lifespan_context
        try:
            return await app_ctx.service.get_current_weather(latitude, longitude)
        except WeatherServiceError as err:
            _raise_tool_error(err)
            raise

    @mcp.tool()
    async def get_forecast(
        latitude: float,
        longitude: float,
        ctx: Context[ServerAppContext, object],
        forecast_days: int = 7,
    ) -> ForecastResponse:
        """Get a validated multi-day weather forecast for a geographic location.

        Args:
            latitude: Decimal latitude in [-90, 90].
            longitude: Decimal longitude in [-180, 180].
            forecast_days: Number of daily entries requested (1 to 16).
        """
        app_ctx = ctx.request_context.lifespan_context
        try:
            return await app_ctx.service.get_forecast(latitude, longitude, forecast_days)
        except WeatherServiceError as err:
            _raise_tool_error(err)
            raise

    @mcp.tool()
    async def get_batch_forecast(
        locations: list[Coordinates],
        ctx: Context[ServerAppContext, object],
        forecast_days: int = 7,
    ) -> BatchForecastSummary:
        """Fetch validated forecasts concurrently across per-thread event loops.

        Args:
            locations: Between 1 and 50 validated geographic coordinates.
            forecast_days: Number of daily entries requested per location (1 to 16).
        """
        app_ctx = ctx.request_context.lifespan_context
        try:
            return await app_ctx.service.get_batch_forecast(
                locations=locations,
                forecast_days=forecast_days,
                workers_used=app_ctx.worker_count,
            )
        except WeatherServiceError as err:
            _raise_tool_error(err)
            raise

    @mcp.resource("weather://runtime")
    def runtime_info() -> str:
        """Expose sanitized runtime diagnostics including GIL state and worker count."""
        info = build_runtime_info(worker_count=worker_count, transport=transport)
        return json.dumps(info.model_dump(), sort_keys=True)

    return mcp


server = create_server()
