"""Contract tests for MCPServer tool schemas, structured outputs, and sanitized errors."""

import asyncio

from mcp import Client
from mcp.types import TextContent
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import Coordinates, CurrentWeather, DailyForecast, ForecastResponse
from open_meteo_weather.server import create_server


class FakeWeatherClient:
    """Offline WeatherClient fake returning deterministic domain models."""

    def __init__(self, fail_with: WeatherServiceError | None = None) -> None:
        self.fail_with = fail_with
        self.closed = False

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        if self.fail_with is not None:
            raise self.fail_with
        return CurrentWeather(
            coordinates=coords,
            observed_at="2026-12-19T12:00",
            temperature_c=20.0,
            apparent_temperature_c=19.5,
            relative_humidity_pct=50.0,
            is_day=True,
            precipitation_mm=0.0,
            rain_mm=0.0,
            showers_mm=0.0,
            snowfall_cm=0.0,
            cloud_cover_pct=10.0,
            pressure_msl_hpa=1015.0,
            surface_pressure_hpa=1011.0,
            wind_speed_kmh=8.0,
            wind_direction_deg=120.0,
            wind_gusts_kmh=15.0,
            weather_code=0,
        )

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        if self.fail_with is not None:
            raise self.fail_with
        days = tuple(
            DailyForecast(
                date=f"2026-12-{19 + i:02d}",
                temperature_max_c=15.0 + i,
                temperature_min_c=8.0 + i,
                precipitation_sum_mm=0.5 * i,
                weather_code=1,
            )
            for i in range(min(forecast_days, 3))
        )
        return ForecastResponse(
            coordinates=coords,
            timezone="UTC",
            days=days,
            summary="Deterministic forecast summary",
        )

    async def aclose(self) -> None:
        self.closed = True


def _extract_text(content: list[object]) -> str:
    first = content[0]
    assert isinstance(first, TextContent)
    return first.text


def test_tools_and_resources_expose_structured_schemas() -> None:
    mcp = create_server(client_factory=FakeWeatherClient, worker_count=1, transport="stdio")

    async def run() -> None:
        tools = await mcp.list_tools()
        by_name = {tool.name: tool for tool in tools}
        assert "get_current_weather" in by_name
        assert "get_forecast" in by_name
        assert "get_batch_forecast" in by_name
        assert by_name["get_current_weather"].output_schema is not None
        assert by_name["get_forecast"].output_schema is not None
        assert by_name["get_batch_forecast"].output_schema is not None
        resources = await mcp.list_resources()
        assert any(str(r.uri) == "weather://runtime" for r in resources)

    asyncio.run(run())


def test_get_current_and_forecast_return_structured_content() -> None:
    mcp = create_server(client_factory=FakeWeatherClient, worker_count=2, transport="stdio")

    async def run() -> None:
        async with Client(mcp) as client:
            cur = await client.call_tool(
                "get_current_weather", {"latitude": 52.52, "longitude": 13.41}
            )
            assert cur.is_error is False
            assert cur.structured_content is not None
            assert cur.structured_content["temperature_c"] == 20.0

            fc = await client.call_tool(
                "get_forecast", {"latitude": 52.52, "longitude": 13.41, "forecast_days": 2}
            )
            assert fc.is_error is False
            assert fc.structured_content is not None
            assert len(fc.structured_content["days"]) == 2

            batch = await client.call_tool(
                "get_batch_forecast",
                {
                    "locations": [
                        {"latitude": 52.52, "longitude": 13.41},
                        {"latitude": 48.85, "longitude": 2.35},
                    ],
                    "forecast_days": 2,
                },
            )
            assert batch.is_error is False
            assert batch.structured_content is not None
            assert batch.structured_content["succeeded_count"] == 2
            assert batch.structured_content["workers_used"] == 2

    asyncio.run(run())


def test_get_current_weather_returns_sanitized_error_on_invalid_coords() -> None:
    mcp = create_server(client_factory=FakeWeatherClient, worker_count=1, transport="stdio")

    async def run() -> None:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "get_current_weather", {"latitude": 999.0, "longitude": 0.0}
            )
            assert result.is_error is True
            text = _extract_text(list(result.content))
            assert "INVALID_INPUT" in text
            assert "Traceback" not in text

    asyncio.run(run())


def test_get_forecast_sanitizes_upstream_errors() -> None:
    def failing_factory() -> FakeWeatherClient:
        return FakeWeatherClient(
            fail_with=WeatherServiceError(
                ErrorCode.UPSTREAM_TIMEOUT,
                "Upstream weather request timed out.",
            )
        )

    mcp = create_server(client_factory=failing_factory, worker_count=1, transport="stdio")

    async def run() -> None:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "get_forecast",
                {"latitude": 52.52, "longitude": 13.41, "forecast_days": 2},
            )
            assert result.is_error is True
            text = _extract_text(list(result.content))
            assert "UPSTREAM_TIMEOUT" in text
            assert "Traceback" not in text

    asyncio.run(run())
