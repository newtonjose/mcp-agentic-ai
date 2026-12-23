"""Offline unit tests for OpenMeteoClient using httpx.MockTransport."""

import asyncio
import json

import httpx
import pytest
from open_meteo_weather.client import MAX_RESPONSE_BYTES, OPENMETEO_API_URL, OpenMeteoClient
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import Coordinates

SAMPLE_CURRENT_PAYLOAD = {
    "current": {
        "time": "2026-12-19T12:00",
        "temperature_2m": 19.0,
        "apparent_temperature": 18.0,
        "relative_humidity_2m": 60.0,
        "is_day": 1,
        "precipitation": 0.0,
        "rain": 0.0,
        "showers": 0.0,
        "snowfall": 0.0,
        "cloud_cover": 15.0,
        "pressure_msl": 1016.2,
        "surface_pressure": 1012.4,
        "wind_speed_10m": 10.5,
        "wind_direction_10m": 90.0,
        "wind_gusts_10m": 18.0,
        "weather_code": 1,
    }
}

SAMPLE_FORECAST_PAYLOAD = {
    "timezone": "Europe/Berlin",
    "daily": {
        "time": ["2026-12-19", "2026-12-20"],
        "temperature_2m_max": [11.5, 13.0],
        "temperature_2m_min": [4.0, 5.2],
        "precipitation_sum": [0.0, 2.4],
        "weathercode": [1, 61],
    },
}


def test_fetch_forecast_uses_structured_query_params() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            200,
            headers={"content-type": "application/json; charset=utf-8"},
            json=SAMPLE_FORECAST_PAYLOAD,
        )

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            forecast = await client.fetch_forecast(
                Coordinates(latitude=52.52, longitude=13.41),
                forecast_days=2,
            )
            assert len(forecast.days) == 2
            assert forecast.timezone == "Europe/Berlin"
            assert forecast.days[0].date == "2026-12-19"
        finally:
            await client.aclose()

    asyncio.run(run())
    assert len(captured_requests) == 1
    req = captured_requests[0]
    assert f"{req.url.scheme}://{req.url.host}{req.url.path}" == OPENMETEO_API_URL
    assert req.url.params["latitude"] == "52.52"
    assert req.url.params["longitude"] == "13.41"
    assert req.url.params["forecast_days"] == "2"
    assert req.url.params["timezone"] == "auto"


def test_fetch_current_returns_typed_domain_model() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json=SAMPLE_CURRENT_PAYLOAD,
        )

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            current = await client.fetch_current(Coordinates(latitude=52.52, longitude=13.41))
            assert current.temperature_c == 19.0
            assert current.is_day is True
        finally:
            await client.aclose()

    asyncio.run(run())


def test_client_rejects_redirect_without_following() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/steal"})

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(WeatherServiceError) as exc_info:
                await client.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
            assert exc_info.value.public_error.code == ErrorCode.UPSTREAM_HTTP_ERROR
        finally:
            await client.aclose()

    asyncio.run(run())


def test_client_maps_timeout_to_sanitized_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("secret-internal-host-timeout", request=request)

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(WeatherServiceError) as exc_info:
                await client.fetch_forecast(Coordinates(latitude=0.0, longitude=0.0), 3)
            assert exc_info.value.public_error.code == ErrorCode.UPSTREAM_TIMEOUT
            assert "secret-internal" not in exc_info.value.public_error.message
        finally:
            await client.aclose()

    asyncio.run(run())


def test_client_rejects_non_json_content_type() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<html>err</html>")

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(WeatherServiceError) as exc_info:
                await client.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
            assert exc_info.value.public_error.code == ErrorCode.INVALID_CONTENT_TYPE
        finally:
            await client.aclose()

    asyncio.run(run())


def test_client_enforces_max_response_bytes() -> None:
    oversized = json.dumps({"pad": "x" * (MAX_RESPONSE_BYTES + 10)}).encode("utf-8")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=oversized,
        )

    async def run() -> None:
        client = OpenMeteoClient(transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(WeatherServiceError) as exc_info:
                await client.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
            assert exc_info.value.public_error.code == ErrorCode.PAYLOAD_TOO_LARGE
        finally:
            await client.aclose()

    asyncio.run(run())


def test_client_rejects_malformed_json_and_schema() -> None:
    def bad_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/json"}, text="{bad")

    def bad_schema(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"timezone": "UTC", "daily": {"time": []}},
        )

    async def run() -> None:
        c1 = OpenMeteoClient(transport=httpx.MockTransport(bad_json))
        c2 = OpenMeteoClient(transport=httpx.MockTransport(bad_schema))
        try:
            with pytest.raises(WeatherServiceError) as e1:
                await c1.fetch_current(Coordinates(latitude=0.0, longitude=0.0))
            assert e1.value.public_error.code == ErrorCode.INVALID_UPSTREAM_SCHEMA

            with pytest.raises(WeatherServiceError) as e2:
                await c2.fetch_forecast(Coordinates(latitude=0.0, longitude=0.0), 3)
            assert e2.value.public_error.code == ErrorCode.INVALID_UPSTREAM_SCHEMA
        finally:
            await c1.aclose()
            await c2.aclose()

    asyncio.run(run())
