# Data Model: Async Free-Threaded Open-Meteo Weather MCP Server

**Feature**: `001-async-mcp-weather` | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

All models use Pydantic v2 (`BaseModel` with `ConfigDict(frozen=True, extra="forbid")` for internal/output models; `extra="ignore"` only on untrusted upstream Open-Meteo response parsing schemas to stay resilient to additive API fields while still validating every required field).

---

## 1. Input Entities

### `Coordinates`
Validated geographic point accepted by all weather tools.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `latitude` | `float` | finite (`allow_inf_nan=False`), `-90.0 <= value <= 90.0` | Decimal latitude (WGS 84). |
| `longitude` | `float` | finite (`allow_inf_nan=False`), `-180.0 <= value <= 180.0` | Decimal longitude (WGS 84). |

### `BatchForecastRequest`
Input payload for `get_batch_forecast`.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `locations` | `tuple[Coordinates, ...]` | `min_length=1`, `max_length=50` | Ordered list of coordinates to fetch concurrently. |
| `forecast_days` | `int` | `1 <= value <= 16`, default `7` | Number of daily forecast entries requested per location. |

---

## 2. Domain / Output Entities

### `CurrentWeather`
Structured snapshot returned by `get_current_weather` (fixes legacy `-> str` vs raw `dict` mismatch).

| Field | Type | Constraints / Unit | Description |
|-------|------|--------------------|-------------|
| `coordinates` | `Coordinates` | validated | Requested location (rounded/echoed from validated input). |
| `observed_at` | `str` | ISO-8601 string | Observation timestamp from upstream `current.time`. |
| `temperature_c` | `float` | finite float (°C) | `current.temperature_2m`. |
| `apparent_temperature_c` | `float` | finite float (°C) | `current.apparent_temperature`. |
| `relative_humidity_pct` | `float` | `0.0 <= value <= 100.0` | `current.relative_humidity_2m`. |
| `is_day` | `bool` | coerced from `0`/`1` | `current.is_day`. |
| `precipitation_mm` | `float` | `>= 0.0` | `current.precipitation`. |
| `rain_mm` | `float` | `>= 0.0` | `current.rain`. |
| `showers_mm` | `float` | `>= 0.0` | `current.showers`. |
| `snowfall_cm` | `float` | `>= 0.0` | `current.snowfall`. |
| `cloud_cover_pct` | `float` | `0.0 <= value <= 100.0` | `current.cloud_cover`. |
| `pressure_msl_hpa` | `float` | finite float (hPa) | `current.pressure_msl`. |
| `surface_pressure_hpa` | `float` | finite float (hPa) | `current.surface_pressure`. |
| `wind_speed_kmh` | `float` | `>= 0.0` | `current.wind_speed_10m`. |
| `wind_direction_deg` | `float` | `0.0 <= value <= 360.0` | `current.wind_direction_10m`. |
| `wind_gusts_kmh` | `float` | `>= 0.0` | `current.wind_gusts_10m`. |
| `weather_code` | `int` | `>= 0` | WMO weather interpretation code (`current.weather_code`). |

### `DailyForecast`
Single day forecast entry.

| Field | Type | Constraints / Unit | Description |
|-------|------|--------------------|-------------|
| `date` | `str` | `YYYY-MM-DD` pattern | Forecast date from upstream `daily.time[i]`. |
| `temperature_max_c` | `float` | finite float (°C) | `daily.temperature_2m_max[i]`. |
| `temperature_min_c` | `float` | finite float (°C) | `daily.temperature_2m_min[i]`. |
| `precipitation_sum_mm` | `float` | `>= 0.0` | `daily.precipitation_sum[i]`. |
| `weather_code` | `int` | `>= 0` | WMO code (`daily.weathercode[i]`). |

Validation invariant: `temperature_max_c >= temperature_min_c` (if upstream violates, raise `SchemaValidationError`).

### `ForecastResponse`
Structured output returned by `get_forecast`.

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `coordinates` | `Coordinates` | validated | Requested location. |
| `timezone` | `str` | non-empty string | Effective timezone returned by Open-Meteo (`timezone`). |
| `days` | `tuple[DailyForecast, ...]` | `min_length=1`, `max_length=16` | Ordered daily forecast entries. |
| `summary` | `str` | human-readable formatted text | Concise forecast summary for LLM readability. |

### `BatchLocationResult`
Outcome for one location inside a batch call (isolates partial failures without failing the whole batch).

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `index` | `int` | `>= 0` | Position in the input `locations` tuple. |
| `coordinates` | `Coordinates` | validated | Requested location. |
| `status` | `Literal["ok", "error"]` | enum | Fetch outcome. |
| `forecast` | `ForecastResponse | None` | required when `status == "ok"` | Parsed forecast data. |
| `error` | `PublicError | None` | required when `status == "error"` | Sanitized error info. |

Validation invariant: Exactly one of `forecast` or `error` is non-null, matching `status`.

### `BatchForecastSummary`
Aggregate statistics computed across successful batch items (pure-Python CPU work exercised across threads/loops).

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `requested_count` | `int` | `1..50` | Total locations requested. |
| `succeeded_count` | `int` | `0..requested_count` | Locations fetched cleanly. |
| `failed_count` | `int` | `0..requested_count` | Locations returning sanitized errors. |
| `overall_min_temp_c` | `float | None` | `None` if `succeeded_count == 0` | Minimum daily low across successful locations. |
| `overall_max_temp_c` | `float | None` | `None` if `succeeded_count == 0` | Maximum daily high across successful locations. |
| `total_precipitation_mm` | `float | None` | `None` if `succeeded_count == 0` | Sum of precipitation across returned days and locations. |
| `workers_used` | `int` | `>= 1` | Worker loop count configured in `LoopPool`. |
| `gil_enabled` | `bool` | runtime snapshot | `sys._is_gil_enabled()` at execution time. |
| `results` | `tuple[BatchLocationResult, ...]` | length == `requested_count` | Ordered per-location results. |

### `RuntimeInfo`
Read-only runtime diagnostic payload exposed by `weather://runtime`.

| Field | Type | Description |
|-------|------|-------------|
| `python_version` | `str` | `platform.python_version()`. |
| `gil_enabled` | `bool` | Post-import `sys._is_gil_enabled()` result (`False` required at production startup on `3.14t+`). |
| `free_threaded_active` | `bool` | `not gil_enabled`. |
| `worker_count` | `int` | Active `LoopWorker` threads in `LoopPool`. |
| `transport` | `Literal["stdio", "streamable-http"]` | Active MCP transport mode. |

---

## 3. Upstream Validation Models (Untrusted Boundary)

### `OpenMeteoCurrentPayload` / `OpenMeteoDailyPayload`
Internal boundary models (`extra="ignore"`) validating raw JSON returned from `https://api.open-meteo.com/v1/forecast`:
- `OpenMeteoDailyPayload` enforces that `time`, `temperature_2m_max`, `temperature_2m_min`, `precipitation_sum`, and `weathercode` all exist, are non-empty, and share identical length (`array length mismatch` rejected with `SchemaValidationError`).
- `OpenMeteoCurrentPayload` validates every field listed in `CurrentWeather` before constructing the frozen output model.

---

## 4. Error Entities

### `ErrorCode` (`StrEnum`)
- `INVALID_INPUT` — Coordinate out of range, `NaN`/`inf`, batch size violated.
- `UPSTREAM_TIMEOUT` — Connect/read/write/pool timeout talking to Open-Meteo.
- `UPSTREAM_HTTP_ERROR` — Non-2xx response from Open-Meteo.
- `UPSTREAM_UNAVAILABLE` — DNS/TLS/network failure talking to Open-Meteo.
- `PAYLOAD_TOO_LARGE` — Response exceeded `MAX_RESPONSE_BYTES` (1 MiB).
- `INVALID_CONTENT_TYPE` — Missing or non-`application/json` content type.
- `INVALID_UPSTREAM_SCHEMA` — Invalid JSON or failed Pydantic schema/length validation.
- `POOL_SHUTDOWN` — Request submitted while `LoopPool` is stopping or stopped.
- `UNSUPPORTED_RUNTIME` — Runtime is not free-threaded Python `3.14t+` (GIL is enabled or post-import C extension re-enabled it).

### `PublicError`
Sanitized error safe for LLM/MCP client exposure (no tracebacks, paths, headers, or raw bodies).

| Field | Type | Constraints | Description |
|-------|------|-------------|-------------|
| `code` | `ErrorCode` | enum | Stable machine-readable error code. |
| `message` | `str` | max 240 chars, sanitized | Concise human-readable explanation. |

---

## 5. Concurrency & Lifecycle State Model

### `LoopWorker` State Transitions

```text
CREATED ──start()──▶ STARTING ──loop & httpx client ready──▶ RUNNING
   │                    │                                       │
   │                    └──startup failure──▶ FAILED            │ stop()
   │                                                            ▼
   └──────────────────────────────────────────────────────▶ STOPPING
                                                                │
                                            tasks cancelled,    │
                                            client & loop closed▼
                                                             STOPPED
```

- **Ownership invariants**:
  - Exactly one OS thread per `LoopWorker`.
  - Exactly one `asyncio.AbstractEventLoop` per `LoopWorker`.
  - Exactly one `httpx.AsyncClient` per `LoopWorker`, created inside that worker's loop and closed inside that worker's loop during `STOPPING`.
  - Zero mutable weather cache or shared `httpx.AsyncClient` state across workers.
- **Dispatch rule**:
  - `LoopPool` selects worker index via an atomic/locked round-robin counter (thread-safe).
  - Submits coroutine with `asyncio.run_coroutine_threadsafe(coro, worker.loop)` and awaits via `asyncio.wrap_future(...)` on the caller loop.
  - Submissions in `STOPPING`, `STOPPED`, or `FAILED` states immediately raise `WeatherServiceError(ErrorCode.POOL_SHUTDOWN, ...)`.

## 6. Relationships

```text
BatchForecastRequest 1──* Coordinates
BatchForecastSummary 1──* BatchLocationResult
BatchLocationResult  1──0..1 ForecastResponse
BatchLocationResult  1──0..1 PublicError
ForecastResponse     1──* DailyForecast
CurrentWeather       1──1 Coordinates
LoopPool             1──* LoopWorker
LoopWorker           1──1 WeatherClient (Protocol -> OpenMeteoClient)
```
