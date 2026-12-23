"""WeatherClient Protocol and hardened httpx OpenMeteoClient implementation."""

import json
from typing import Protocol

import httpx
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import (
    Coordinates,
    CurrentWeather,
    ForecastResponse,
    OpenMeteoCurrentEnvelope,
    OpenMeteoForecastEnvelope,
    format_forecast_summary,
)
from pydantic import ValidationError

OPENMETEO_API_URL = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "open-meteo-weather-mcp/0.2.0"
MAX_RESPONSE_BYTES = 1_048_576
DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)
CURRENT_FIELDS = (
    "temperature_2m,is_day,showers,cloud_cover,wind_speed_10m,wind_direction_10m,"
    "pressure_msl,snowfall,precipitation,relative_humidity_2m,apparent_temperature,"
    "rain,weather_code,surface_pressure,wind_gusts_10m"
)
DAILY_FIELDS = "temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode"


class WeatherClient(Protocol):
    """Protocol boundary isolating weather fetches for deterministic offline testing."""

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        """Fetch validated current weather for coordinates."""
        ...

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        """Fetch validated multi-day forecast for coordinates."""
        ...

    async def aclose(self) -> None:
        """Close underlying network resources cleanly."""
        ...


class OpenMeteoClient:
    """Async Open-Meteo client bound to a single event loop and thread."""

    def __init__(
        self,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: httpx.Timeout = DEFAULT_TIMEOUT,
        max_response_bytes: int = MAX_RESPONSE_BYTES,
    ) -> None:
        self._max_response_bytes = max_response_bytes
        self._client = httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
        )

    async def _get_json(self, params: dict[str, str | int | float]) -> object:
        """Perform a bounded, validated JSON GET against the fixed Open-Meteo endpoint."""
        try:
            async with self._client.stream("GET", OPENMETEO_API_URL, params=params) as response:
                if response.is_redirect:
                    raise WeatherServiceError(
                        ErrorCode.UPSTREAM_HTTP_ERROR,
                        f"Upstream returned unexpected redirect status {response.status_code}.",
                    )
                try:
                    response.raise_for_status()
                except httpx.HTTPStatusError as err:
                    raise WeatherServiceError(
                        ErrorCode.UPSTREAM_HTTP_ERROR,
                        f"Upstream weather API returned HTTP {err.response.status_code}.",
                    ) from err

                content_type = response.headers.get("content-type", "")
                if not content_type.lower().startswith("application/json"):
                    raise WeatherServiceError(
                        ErrorCode.INVALID_CONTENT_TYPE,
                        "Upstream weather API returned a non-JSON content type.",
                    )

                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > self._max_response_bytes:
                        raise WeatherServiceError(
                            ErrorCode.PAYLOAD_TOO_LARGE,
                            "Upstream weather response exceeded the maximum allowed size.",
                        )
        except httpx.TimeoutException as err:
            raise WeatherServiceError(
                ErrorCode.UPSTREAM_TIMEOUT,
                "Upstream weather request timed out.",
            ) from err
        except httpx.RequestError as err:
            raise WeatherServiceError(
                ErrorCode.UPSTREAM_UNAVAILABLE,
                "Unable to reach upstream weather API.",
            ) from err

        try:
            return json.loads(bytes(body))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            raise WeatherServiceError(
                ErrorCode.INVALID_UPSTREAM_SCHEMA,
                "Upstream weather API returned malformed JSON.",
            ) from err

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        """Fetch and validate current weather for the given coordinates."""
        payload = await self._get_json(
            {
                "latitude": coords.latitude,
                "longitude": coords.longitude,
                "current": CURRENT_FIELDS,
            }
        )
        try:
            envelope = OpenMeteoCurrentEnvelope.model_validate(payload)
            return envelope.current.to_domain(coords)
        except ValidationError as err:
            raise WeatherServiceError(
                ErrorCode.INVALID_UPSTREAM_SCHEMA,
                "Upstream current weather response failed schema validation.",
            ) from err

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        """Fetch and validate a multi-day forecast for the given coordinates."""
        payload = await self._get_json(
            {
                "latitude": coords.latitude,
                "longitude": coords.longitude,
                "daily": DAILY_FIELDS,
                "forecast_days": forecast_days,
                "timezone": "auto",
            }
        )
        try:
            envelope = OpenMeteoForecastEnvelope.model_validate(payload)
            days = envelope.daily.to_days()
        except ValidationError as err:
            raise WeatherServiceError(
                ErrorCode.INVALID_UPSTREAM_SCHEMA,
                "Upstream forecast response failed schema validation.",
            ) from err

        return ForecastResponse(
            coordinates=coords,
            timezone=envelope.timezone,
            days=days,
            summary=format_forecast_summary(coords, envelope.timezone, days),
        )

    async def aclose(self) -> None:
        """Close the underlying httpx.AsyncClient cleanly."""
        await self._client.aclose()
