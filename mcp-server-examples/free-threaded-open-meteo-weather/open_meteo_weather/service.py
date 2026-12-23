"""Application service orchestrating single and batch weather queries."""

import asyncio
from collections.abc import Sequence

from open_meteo_weather.client import WeatherClient
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import (
    BatchForecastRequest,
    BatchForecastSummary,
    BatchLocationResult,
    Coordinates,
    CurrentWeather,
    ForecastResponse,
)
from open_meteo_weather.runtime import is_gil_enabled
from pydantic import ValidationError


def validate_coordinates(latitude: float, longitude: float) -> Coordinates:
    """Validate raw coordinate arguments into a frozen Coordinates model."""
    try:
        return Coordinates(latitude=latitude, longitude=longitude)
    except ValidationError as err:
        raise WeatherServiceError(
            ErrorCode.INVALID_INPUT,
            "Latitude must be in [-90, 90] and longitude must be in [-180, 180] (finite floats).",
        ) from err


def validate_forecast_days(forecast_days: int) -> int:
    """Validate forecast_days integer bounds [1, 16]."""
    if isinstance(forecast_days, bool) or not 1 <= forecast_days <= 16:
        raise WeatherServiceError(
            ErrorCode.INVALID_INPUT,
            "forecast_days must be an integer between 1 and 16.",
        )
    return forecast_days


def _summarize_batch(
    results: tuple[BatchLocationResult, ...],
    *,
    workers_used: int,
    gil_enabled: bool,
) -> BatchForecastSummary:
    """Compute aggregate temperature and precipitation statistics over successful items."""
    mins: list[float] = []
    maxs: list[float] = []
    total_precip = 0.0
    succeeded = 0
    for item in results:
        if item.status == "ok" and item.forecast is not None:
            succeeded += 1
            for day in item.forecast.days:
                mins.append(day.temperature_min_c)
                maxs.append(day.temperature_max_c)
                total_precip += day.precipitation_sum_mm

    failed = len(results) - succeeded
    return BatchForecastSummary(
        requested_count=len(results),
        succeeded_count=succeeded,
        failed_count=failed,
        overall_min_temp_c=min(mins) if succeeded > 0 else None,
        overall_max_temp_c=max(maxs) if succeeded > 0 else None,
        total_precipitation_mm=round(total_precip, 3) if succeeded > 0 else None,
        workers_used=workers_used,
        gil_enabled=gil_enabled,
        results=results,
    )


class WeatherService:
    """High-level orchestration over a WeatherClient (or LoopPool) boundary."""

    def __init__(self, client: WeatherClient) -> None:
        self._client = client

    async def get_current_weather(self, latitude: float, longitude: float) -> CurrentWeather:
        """Validate inputs and retrieve current weather."""
        coords = validate_coordinates(latitude, longitude)
        return await self._client.fetch_current(coords)

    async def get_forecast(
        self,
        latitude: float,
        longitude: float,
        forecast_days: int = 7,
    ) -> ForecastResponse:
        """Validate inputs and retrieve a multi-day weather forecast."""
        coords = validate_coordinates(latitude, longitude)
        days = validate_forecast_days(forecast_days)
        return await self._client.fetch_forecast(coords, days)

    async def get_batch_forecast(
        self,
        locations: Sequence[Coordinates],
        forecast_days: int = 7,
        *,
        workers_used: int = 1,
        gil_enabled: bool | None = None,
    ) -> BatchForecastSummary:
        """Validate a batch request, fan out concurrently, and aggregate summary stats."""
        try:
            request = BatchForecastRequest(
                locations=tuple(locations),
                forecast_days=forecast_days,
            )
        except ValidationError as err:
            raise WeatherServiceError(
                ErrorCode.INVALID_INPUT,
                "locations must contain 1 to 50 valid coordinates and forecast_days must be 1..16.",
            ) from err

        async def fetch_one(index: int, coords: Coordinates) -> BatchLocationResult:
            try:
                forecast = await self._client.fetch_forecast(coords, request.forecast_days)
            except WeatherServiceError as err:
                return BatchLocationResult(
                    index=index,
                    coordinates=coords,
                    status="error",
                    error=err.public_error,
                )
            return BatchLocationResult(
                index=index,
                coordinates=coords,
                status="ok",
                forecast=forecast,
            )

        results = tuple(
            await asyncio.gather(
                *(fetch_one(i, coords) for i, coords in enumerate(request.locations))
            )
        )
        effective_gil = is_gil_enabled() if gil_enabled is None else gil_enabled
        return _summarize_batch(results, workers_used=workers_used, gil_enabled=effective_gil)
