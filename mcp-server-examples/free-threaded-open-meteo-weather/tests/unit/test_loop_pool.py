"""Unit tests for LoopWorker and LoopPool event-loop-per-thread execution."""

import asyncio
import threading

import pytest
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.loop_pool import LoopPool, WorkerState
from open_meteo_weather.models import Coordinates, CurrentWeather, DailyForecast, ForecastResponse


class ThreadRecordingClient:
    """Fake WeatherClient recording owning thread and event loop IDs."""

    def __init__(self) -> None:
        self.created_thread_id = threading.get_ident()
        self.created_loop_id = id(asyncio.get_running_loop())
        self.call_thread_ids: list[int] = []
        self.call_loop_ids: list[int] = []
        self.closed = False
        self.closed_thread_id: int | None = None

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        self.call_thread_ids.append(threading.get_ident())
        self.call_loop_ids.append(id(asyncio.get_running_loop()))
        return CurrentWeather(
            coordinates=coords,
            observed_at="2026-12-19T12:00",
            temperature_c=21.0,
            apparent_temperature_c=20.0,
            relative_humidity_pct=50.0,
            is_day=True,
            precipitation_mm=0.0,
            rain_mm=0.0,
            showers_mm=0.0,
            snowfall_cm=0.0,
            cloud_cover_pct=0.0,
            pressure_msl_hpa=1015.0,
            surface_pressure_hpa=1012.0,
            wind_speed_kmh=5.0,
            wind_direction_deg=180.0,
            wind_gusts_kmh=9.0,
            weather_code=0,
        )

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        self.call_thread_ids.append(threading.get_ident())
        self.call_loop_ids.append(id(asyncio.get_running_loop()))
        await asyncio.sleep(0.01)
        return ForecastResponse(
            coordinates=coords,
            timezone="UTC",
            days=(
                DailyForecast(
                    date="2026-12-19",
                    temperature_max_c=10.0 + forecast_days,
                    temperature_min_c=2.0,
                    precipitation_sum_mm=1.0,
                    weather_code=1,
                ),
            ),
            summary="ok",
        )

    async def aclose(self) -> None:
        self.closed = True
        self.closed_thread_id = threading.get_ident()


def test_loop_pool_isolates_threads_loops_and_clients() -> None:
    created: list[ThreadRecordingClient] = []

    def factory() -> ThreadRecordingClient:
        client = ThreadRecordingClient()
        created.append(client)
        return client

    async def run() -> None:
        pool = LoopPool(workers=3, client_factory=factory)
        assert all(w.state == WorkerState.CREATED for w in pool.workers)
        await pool.start()
        try:
            assert all(w.state == WorkerState.RUNNING for w in pool.workers)
            assert len(created) == 3
            assert len({c.created_thread_id for c in created}) == 3
            assert len({c.created_loop_id for c in created}) == 3

            results = await asyncio.gather(
                *[
                    pool.fetch_forecast(Coordinates(latitude=float(i), longitude=0.0), 1)
                    for i in range(6)
                ]
            )
            assert len(results) == 6
            for client in created:
                assert len(client.call_thread_ids) == 2
                assert set(client.call_thread_ids) == {client.created_thread_id}
                assert set(client.call_loop_ids) == {client.created_loop_id}
        finally:
            await pool.stop()

        assert all(w.state == WorkerState.STOPPED for w in pool.workers)
        assert all(c.closed and c.closed_thread_id == c.created_thread_id for c in created)

    asyncio.run(run())


def test_loop_pool_rejects_submission_after_stop() -> None:
    async def run() -> None:
        pool = LoopPool(workers=1, client_factory=ThreadRecordingClient)
        with pytest.raises(WeatherServiceError) as exc_info:
            await pool.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
        assert exc_info.value.public_error.code == ErrorCode.POOL_SHUTDOWN

        await pool.start()
        await pool.stop()
        with pytest.raises(WeatherServiceError) as exc_info2:
            await pool.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
        assert exc_info2.value.public_error.code == ErrorCode.POOL_SHUTDOWN

    asyncio.run(run())


def test_loop_pool_propagates_cancellation_and_shuts_down_cleanly() -> None:
    class SlowClient(ThreadRecordingClient):
        async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
            await asyncio.sleep(5.0)
            return await super().fetch_forecast(coords, forecast_days)

    async def run() -> None:
        pool = LoopPool(workers=2, client_factory=SlowClient)
        await pool.start()
        try:
            task = asyncio.create_task(
                pool.fetch_forecast(Coordinates(latitude=0.0, longitude=0.0), 1)
            )
            await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            await pool.stop()
        assert all(w.state == WorkerState.STOPPED for w in pool.workers)

    asyncio.run(run())
