"""Unit tests for Pydantic weather models and upstream payload validation."""

import math
from typing import cast

import pytest
from open_meteo_weather.models import (
    Coordinates,
    CurrentWeather,
    DailyForecast,
    OpenMeteoCurrentPayload,
    OpenMeteoDailyPayload,
)
from pydantic import ValidationError


def test_coordinates_valid_bounds() -> None:
    coords = Coordinates(latitude=-90.0, longitude=180.0)
    assert coords.latitude == -90.0
    assert coords.longitude == 180.0


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (-90.1, 0.0),
        (90.1, 0.0),
        (0.0, -180.1),
        (0.0, 180.1),
        (math.nan, 0.0),
        (0.0, math.inf),
        (-math.inf, 0.0),
    ],
)
def test_coordinates_rejects_invalid_values(latitude: float, longitude: float) -> None:
    with pytest.raises(ValidationError):
        Coordinates(latitude=latitude, longitude=longitude)


def test_daily_forecast_rejects_inverted_temperatures() -> None:
    with pytest.raises(ValidationError):
        DailyForecast(
            date="2026-12-19",
            temperature_max_c=5.0,
            temperature_min_c=10.0,
            precipitation_sum_mm=0.0,
            weather_code=1,
        )


def test_daily_forecast_rejects_invalid_date_format() -> None:
    with pytest.raises(ValidationError):
        DailyForecast(
            date="19-12-2026",
            temperature_max_c=12.0,
            temperature_min_c=6.0,
            precipitation_sum_mm=0.0,
            weather_code=1,
        )


def test_open_meteo_daily_payload_rejects_length_mismatch() -> None:
    with pytest.raises(ValidationError):
        OpenMeteoDailyPayload(
            time=["2026-12-19", "2026-12-20"],
            temperature_2m_max=[12.0],
            temperature_2m_min=[5.0, 6.0],
            precipitation_sum=[0.0, 1.0],
            weathercode=[0, 1],
        )


def test_open_meteo_current_payload_coerces_is_day_and_ignores_extras() -> None:
    raw = {
        "time": "2026-12-19T12:00",
        "temperature_2m": 18.5,
        "apparent_temperature": 17.8,
        "relative_humidity_2m": 55.0,
        "is_day": 1,
        "precipitation": 0.0,
        "rain": 0.0,
        "showers": 0.0,
        "snowfall": 0.0,
        "cloud_cover": 20.0,
        "pressure_msl": 1015.0,
        "surface_pressure": 1010.0,
        "wind_speed_10m": 12.0,
        "wind_direction_10m": 180.0,
        "wind_gusts_10m": 22.0,
        "weather_code": 2,
        "unexpected_extra": "ignored",
    }
    parsed = OpenMeteoCurrentPayload.model_validate(raw)
    current = parsed.to_domain(Coordinates(latitude=52.52, longitude=13.41))
    assert isinstance(current, CurrentWeather)
    assert current.is_day is True
    assert current.temperature_c == 18.5
    assert current.weather_code == 2


def test_coordinates_is_frozen_and_forbids_extras() -> None:
    coords = Coordinates(latitude=10.0, longitude=20.0)
    for field_name in ("latitude",):
        with pytest.raises(ValidationError):
            setattr(coords, field_name, 11.0)
    with pytest.raises(ValidationError):
        Coordinates.model_validate(
            cast("dict[str, float]", {"latitude": 10, "longitude": 20, "x": 1})
        )
