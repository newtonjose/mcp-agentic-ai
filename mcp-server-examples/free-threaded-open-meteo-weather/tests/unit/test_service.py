"""Unit tests for WeatherService batch fan-out and aggregate summary computation."""

import asyncio

import pytest
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.loop_pool import LoopPool
from open_meteo_weather.models import Coordinates, CurrentWeather, DailyForecast, ForecastResponse
from open_meteo_weather.service import WeatherService


class SelectiveFakeClient:
    """Fake WeatherClient that fails deterministically for negative latitudes."""

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        raise WeatherServiceError(ErrorCode.UPSTREAM_UNAVAILABLE, f"unused {coords.latitude}")

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        if coords.latitude < 0:
            raise WeatherServiceError(ErrorCode.UPSTREAM_TIMEOUT, "Upstream weather timed out.")
        base = coords.latitude
        days = tuple(
            DailyForecast(
                date=f"2026-12-{19 + i:02d}",
                temperature_max_c=base + 10.0,
                temperature_min_c=base,
                precipitation_sum_mm=1.5,
                weather_code=1,
            )
            for i in range(forecast_days)
        )
        return ForecastResponse(
            coordinates=coords,
            timezone="UTC",
            days=days,
            summary="ok",
        )

    async def aclose(self) -> None:
        return None


def test_batch_forecast_isolates_partial_failures_and_aggregates() -> None:
    async def run() -> None:
        pool = LoopPool(workers=2, client_factory=SelectiveFakeClient)
        await pool.start()
        try:
            service = WeatherService(pool)
            summary = await service.get_batch_forecast(
                locations=[
                    Coordinates(latitude=10.0, longitude=0.0),
                    Coordinates(latitude=-5.0, longitude=0.0),
                    Coordinates(latitude=20.0, longitude=0.0),
                ],
                forecast_days=2,
                workers_used=2,
                gil_enabled=False,
            )
        finally:
            await pool.stop()

        assert summary.requested_count == 3
        assert summary.succeeded_count == 2
        assert summary.failed_count == 1
        assert summary.overall_min_temp_c == 10.0
        assert summary.overall_max_temp_c == 30.0
        assert summary.total_precipitation_mm == pytest.approx(6.0)
        assert summary.workers_used == 2
        assert summary.gil_enabled is False
        assert summary.results[1].status == "error"
        assert summary.results[1].error is not None
        assert summary.results[1].error.code == ErrorCode.UPSTREAM_TIMEOUT
        assert summary.results[1].forecast is None

    asyncio.run(run())


def test_batch_forecast_handles_all_failures() -> None:
    async def run() -> None:
        pool = LoopPool(workers=1, client_factory=SelectiveFakeClient)
        await pool.start()
        try:
            service = WeatherService(pool)
            summary = await service.get_batch_forecast(
                locations=[Coordinates(latitude=-1.0, longitude=0.0)],
                forecast_days=1,
                workers_used=1,
                gil_enabled=False,
            )
        finally:
            await pool.stop()

        assert summary.succeeded_count == 0
        assert summary.failed_count == 1
        assert summary.overall_min_temp_c is None
        assert summary.overall_max_temp_c is None
        assert summary.total_precipitation_mm is None

    asyncio.run(run())


def test_batch_forecast_rejects_empty_and_oversized_batches() -> None:
    async def run() -> None:
        pool = LoopPool(workers=1, client_factory=SelectiveFakeClient)
        await pool.start()
        try:
            service = WeatherService(pool)
            with pytest.raises(WeatherServiceError) as empty_err:
                await service.get_batch_forecast(locations=[], forecast_days=1)
            assert empty_err.value.public_error.code == ErrorCode.INVALID_INPUT

            too_many = [Coordinates(latitude=float(i % 90), longitude=0.0) for i in range(51)]
            with pytest.raises(WeatherServiceError) as big_err:
                await service.get_batch_forecast(locations=too_many, forecast_days=1)
            assert big_err.value.public_error.code == ErrorCode.INVALID_INPUT
        finally:
            await pool.stop()

    asyncio.run(run())
