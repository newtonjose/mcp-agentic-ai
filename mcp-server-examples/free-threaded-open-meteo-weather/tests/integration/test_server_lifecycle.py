"""Integration tests for FastMCP lifespan, LoopPool wiring, runtime guard, and stderr hygiene."""

import asyncio
import json

import pytest
from open_meteo_weather.__main__ import main
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import Coordinates, CurrentWeather, DailyForecast, ForecastResponse
from open_meteo_weather.runtime import assert_free_threaded
from open_meteo_weather.server import create_server


class IntegrationFakeClient:
    """Deterministic WeatherClient for integration lifecycle tests."""

    def __init__(self) -> None:
        self.closed = False

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        return CurrentWeather(
            coordinates=coords,
            observed_at="2026-12-19T12:00",
            temperature_c=17.0,
            apparent_temperature_c=16.0,
            relative_humidity_pct=65.0,
            is_day=True,
            precipitation_mm=0.0,
            rain_mm=0.0,
            showers_mm=0.0,
            snowfall_cm=0.0,
            cloud_cover_pct=30.0,
            pressure_msl_hpa=1014.0,
            surface_pressure_hpa=1010.0,
            wind_speed_kmh=10.0,
            wind_direction_deg=270.0,
            wind_gusts_kmh=15.0,
            weather_code=2,
        )

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        return ForecastResponse(
            coordinates=coords,
            timezone="UTC",
            days=tuple(
                DailyForecast(
                    date=f"2026-12-{19 + i:02d}",
                    temperature_max_c=14.0,
                    temperature_min_c=6.0,
                    precipitation_sum_mm=0.5,
                    weather_code=2,
                )
                for i in range(forecast_days)
            ),
            summary="Integration summary",
        )

    async def aclose(self) -> None:
        self.closed = True


def test_assert_free_threaded_rejects_gil_enabled() -> None:
    with pytest.raises(WeatherServiceError) as exc_info:
        assert_free_threaded(gil_enabled_fn=lambda: True)
    assert exc_info.value.public_error.code == ErrorCode.UNSUPPORTED_RUNTIME


def test_assert_free_threaded_accepts_gil_disabled() -> None:
    assert_free_threaded(gil_enabled_fn=lambda: False)


def test_runtime_resource_returns_expected_fields() -> None:
    mcp = create_server(client_factory=IntegrationFakeClient, worker_count=2, transport="stdio")

    async def run() -> None:
        resources = await mcp.list_resources()
        assert any(str(r.uri) == "weather://runtime" for r in resources)
        contents = await mcp.read_resource("weather://runtime")
        assert len(contents) == 1
        data = json.loads(contents[0].content)
        assert data["worker_count"] == 2
        assert data["transport"] == "stdio"
        assert "gil_enabled" in data
        assert "free_threaded_active" in data
        assert "python_version" in data

    asyncio.run(run())


def test_cli_fails_fast_on_gil_enabled_without_stdout_output(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("open_meteo_weather.runtime.is_gil_enabled", lambda _fn=None: True)
    exit_code = main(["--transport", "stdio", "--workers", "1"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "UNSUPPORTED_RUNTIME" in captured.err
