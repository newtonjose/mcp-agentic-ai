"""Validated Pydantic v2 domain, output, and untrusted upstream models."""

from typing import Literal

from open_meteo_weather.errors import PublicError
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Coordinates(BaseModel):
    """Validated WGS 84 geographic coordinate pair."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    latitude: float = Field(ge=-90.0, le=90.0, allow_inf_nan=False)
    longitude: float = Field(ge=-180.0, le=180.0, allow_inf_nan=False)


class CurrentWeather(BaseModel):
    """Validated current weather snapshot returned by get_current_weather."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    coordinates: Coordinates
    observed_at: str = Field(min_length=1)
    temperature_c: float = Field(allow_inf_nan=False)
    apparent_temperature_c: float = Field(allow_inf_nan=False)
    relative_humidity_pct: float = Field(ge=0.0, le=100.0, allow_inf_nan=False)
    is_day: bool
    precipitation_mm: float = Field(ge=0.0, allow_inf_nan=False)
    rain_mm: float = Field(ge=0.0, allow_inf_nan=False)
    showers_mm: float = Field(ge=0.0, allow_inf_nan=False)
    snowfall_cm: float = Field(ge=0.0, allow_inf_nan=False)
    cloud_cover_pct: float = Field(ge=0.0, le=100.0, allow_inf_nan=False)
    pressure_msl_hpa: float = Field(allow_inf_nan=False)
    surface_pressure_hpa: float = Field(allow_inf_nan=False)
    wind_speed_kmh: float = Field(ge=0.0, allow_inf_nan=False)
    wind_direction_deg: float = Field(ge=0.0, le=360.0, allow_inf_nan=False)
    wind_gusts_kmh: float = Field(ge=0.0, allow_inf_nan=False)
    weather_code: int = Field(ge=0)


class DailyForecast(BaseModel):
    """Single validated daily forecast entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    temperature_max_c: float = Field(allow_inf_nan=False)
    temperature_min_c: float = Field(allow_inf_nan=False)
    precipitation_sum_mm: float = Field(ge=0.0, allow_inf_nan=False)
    weather_code: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_temperature_order(self) -> DailyForecast:
        if self.temperature_max_c < self.temperature_min_c:
            raise ValueError("temperature_max_c must be >= temperature_min_c")
        return self


class ForecastResponse(BaseModel):
    """Validated multi-day forecast response returned by get_forecast."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    coordinates: Coordinates
    timezone: str = Field(min_length=1)
    days: tuple[DailyForecast, ...] = Field(min_length=1, max_length=16)
    summary: str = Field(min_length=1)


class OpenMeteoCurrentPayload(BaseModel):
    """Untrusted boundary model validating Open-Meteo `current` JSON object."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    time: str = Field(min_length=1)
    temperature_2m: float = Field(allow_inf_nan=False)
    apparent_temperature: float = Field(allow_inf_nan=False)
    relative_humidity_2m: float = Field(ge=0.0, le=100.0, allow_inf_nan=False)
    is_day: int | bool
    precipitation: float = Field(ge=0.0, allow_inf_nan=False)
    rain: float = Field(ge=0.0, allow_inf_nan=False)
    showers: float = Field(ge=0.0, allow_inf_nan=False)
    snowfall: float = Field(ge=0.0, allow_inf_nan=False)
    cloud_cover: float = Field(ge=0.0, le=100.0, allow_inf_nan=False)
    pressure_msl: float = Field(allow_inf_nan=False)
    surface_pressure: float = Field(allow_inf_nan=False)
    wind_speed_10m: float = Field(ge=0.0, allow_inf_nan=False)
    wind_direction_10m: float = Field(ge=0.0, le=360.0, allow_inf_nan=False)
    wind_gusts_10m: float = Field(ge=0.0, allow_inf_nan=False)
    weather_code: int = Field(ge=0)

    def to_domain(self, coordinates: Coordinates) -> CurrentWeather:
        """Convert validated upstream payload into the frozen domain model."""
        return CurrentWeather(
            coordinates=coordinates,
            observed_at=self.time,
            temperature_c=self.temperature_2m,
            apparent_temperature_c=self.apparent_temperature,
            relative_humidity_pct=self.relative_humidity_2m,
            is_day=bool(self.is_day),
            precipitation_mm=self.precipitation,
            rain_mm=self.rain,
            showers_mm=self.showers,
            snowfall_cm=self.snowfall,
            cloud_cover_pct=self.cloud_cover,
            pressure_msl_hpa=self.pressure_msl,
            surface_pressure_hpa=self.surface_pressure,
            wind_speed_kmh=self.wind_speed_10m,
            wind_direction_deg=self.wind_direction_10m,
            wind_gusts_kmh=self.wind_gusts_10m,
            weather_code=self.weather_code,
        )


class OpenMeteoDailyPayload(BaseModel):
    """Untrusted boundary model validating Open-Meteo `daily` JSON arrays."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    time: list[str] = Field(min_length=1, max_length=16)
    temperature_2m_max: list[float] = Field(min_length=1, max_length=16)
    temperature_2m_min: list[float] = Field(min_length=1, max_length=16)
    precipitation_sum: list[float] = Field(min_length=1, max_length=16)
    weathercode: list[int] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def _validate_equal_lengths(self) -> OpenMeteoDailyPayload:
        expected = len(self.time)
        lengths = {
            len(self.temperature_2m_max),
            len(self.temperature_2m_min),
            len(self.precipitation_sum),
            len(self.weathercode),
        }
        if lengths != {expected}:
            raise ValueError("Open-Meteo daily forecast arrays must have equal length")
        return self

    def to_days(self) -> tuple[DailyForecast, ...]:
        """Convert validated arrays into a tuple of DailyForecast domain models."""
        return tuple(
            DailyForecast(
                date=self.time[i],
                temperature_max_c=self.temperature_2m_max[i],
                temperature_min_c=self.temperature_2m_min[i],
                precipitation_sum_mm=self.precipitation_sum[i],
                weather_code=self.weathercode[i],
            )
            for i in range(len(self.time))
        )


class OpenMeteoCurrentEnvelope(BaseModel):
    """Top-level envelope for current-weather upstream responses."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    current: OpenMeteoCurrentPayload


class OpenMeteoForecastEnvelope(BaseModel):
    """Top-level envelope for forecast upstream responses."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    timezone: str = Field(min_length=1)
    daily: OpenMeteoDailyPayload


class BatchForecastRequest(BaseModel):
    """Validated input payload for concurrent batch forecast execution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    locations: tuple[Coordinates, ...] = Field(min_length=1, max_length=50)
    forecast_days: int = Field(default=7, ge=1, le=16)


class BatchLocationResult(BaseModel):
    """Outcome for a single location within a batch forecast request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    index: int = Field(ge=0)
    coordinates: Coordinates
    status: Literal["ok", "error"]
    forecast: ForecastResponse | None = None
    error: PublicError | None = None

    @model_validator(mode="after")
    def _validate_outcome_pair(self) -> BatchLocationResult:
        if self.status == "ok" and (self.forecast is None or self.error is not None):
            raise ValueError("status 'ok' requires forecast and forbids error")
        if self.status == "error" and (self.error is None or self.forecast is not None):
            raise ValueError("status 'error' requires error and forbids forecast")
        return self


class BatchForecastSummary(BaseModel):
    """Aggregate statistics and ordered results for a batch forecast request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    requested_count: int = Field(ge=1, le=50)
    succeeded_count: int = Field(ge=0, le=50)
    failed_count: int = Field(ge=0, le=50)
    overall_min_temp_c: float | None = Field(default=None, allow_inf_nan=False)
    overall_max_temp_c: float | None = Field(default=None, allow_inf_nan=False)
    total_precipitation_mm: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    workers_used: int = Field(ge=1)
    gil_enabled: bool
    results: tuple[BatchLocationResult, ...]

    @model_validator(mode="after")
    def _validate_counts(self) -> BatchForecastSummary:
        if self.succeeded_count + self.failed_count != self.requested_count:
            raise ValueError("succeeded_count + failed_count must equal requested_count")
        if len(self.results) != self.requested_count:
            raise ValueError("results length must equal requested_count")
        if self.succeeded_count == 0 and (
            self.overall_min_temp_c is not None
            or self.overall_max_temp_c is not None
            or self.total_precipitation_mm is not None
        ):
            raise ValueError("aggregate metrics must be None when succeeded_count == 0")
        return self


def format_forecast_summary(
    coordinates: Coordinates, timezone: str, days: tuple[DailyForecast, ...]
) -> str:
    """Format validated forecast data into a concise, prompt-injection-safe summary."""
    lines = [
        f"Forecast for ({coordinates.latitude:.2f}, {coordinates.longitude:.2f}) [{timezone}]:"
    ]
    for day in days:
        lines.append(
            f"- {day.date}: {day.temperature_min_c:.1f}C to {day.temperature_max_c:.1f}C, "
            f"precip {day.precipitation_sum_mm:.1f} mm, WMO {day.weather_code}"
        )
    return "\n".join(lines)
