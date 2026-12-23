# Interface Contract: Open-Meteo Weather MCP Server

**Feature**: `001-async-mcp-weather` | **Date**: 2026-12-19 | **Data Model**: [data-model.md](../data-model.md)

## Server Identity & Transports

- **Server Name**: `weather`
- **Package / Entrypoint**: `open-meteo-weather` (`python -m open_meteo_weather` or `uv run open-meteo-weather`)
- **CLI Options**:
  - `--transport`: `stdio` (default) | `streamable-http`
  - `--host`: default `127.0.0.1` (only used with `streamable-http`; loopback default)
  - `--port`: default `8000` (valid range `1024..65535`, only used with `streamable-http`)
  - `--workers`: integer worker loop count (`1..min(os.cpu_count() or 1, 16)`, default `min(os.cpu_count() or 1, 4)`)
- **Runtime Requirement (Strict Free-Threaded)**:
  - Requires Python `3.14t+` with `sys._is_gil_enabled() is False` checked **after** dependency imports.
  - If started on a GIL-enabled interpreter (or if a C extension re-enables the GIL), exits non-zero with a sanitized `UNSUPPORTED_RUNTIME` message on `stderr` instructing the user to install/run with `uv python install 3.14t`.
- **Protocol Stream Hygiene**:
  - In `stdio` mode, `stdout` is strictly reserved for MCP JSON-RPC frames.
  - All structured logs go exclusively to `stderr`.

---

## MCP Tools

### 1. `get_current_weather`

Fetch validated current weather conditions for a single geographic coordinate.

- **Parameters**:
  - `latitude: float` (required, finite, `-90.0 <= latitude <= 90.0`)
  - `longitude: float` (required, finite, `-180.0 <= longitude <= 180.0`)
- **Output Type**: `CurrentWeather` (structured Pydantic model; FastMCP emits matching `outputSchema` and dual text/structured response).
- **Upstream Request**:
  - Method/URL: `GET https://api.open-meteo.com/v1/forecast`
  - Structured `params`:
    - `latitude`, `longitude`
    - `current`: `temperature_2m,is_day,showers,cloud_cover,wind_speed_10m,wind_direction_10m,pressure_msl,snowfall,precipitation,relative_humidity_2m,apparent_temperature,rain,weather_code,surface_pressure,wind_gusts_10m`
- **Errors**: Raises MCP tool error containing sanitized `PublicError` (`code` + concise `message`, max 240 chars). Never returns raw dicts, `None`, tracebacks, headers, or unredacted upstream payloads.

### 2. `get_forecast`

Fetch a validated multi-day daily weather forecast for a single geographic coordinate.

- **Parameters**:
  - `latitude: float` (required, finite, `-90.0 <= latitude <= 90.0`)
  - `longitude: float` (required, finite, `-180.0 <= longitude <= 180.0`)
  - `forecast_days: int` (optional, default `7`, range `1..16`)
- **Output Type**: `ForecastResponse` (includes typed `days` tuple plus concise human-readable `summary`).
- **Upstream Request**:
  - Method/URL: `GET https://api.open-meteo.com/v1/forecast`
  - Structured `params`:
    - `latitude`, `longitude`, `forecast_days`
    - `daily`: `temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode`
    - `timezone`: `auto`
- **Errors**: Same sanitized `PublicError` contract (`INVALID_INPUT`, `UPSTREAM_TIMEOUT`, `UPSTREAM_HTTP_ERROR`, `UPSTREAM_UNAVAILABLE`, `PAYLOAD_TOO_LARGE`, `INVALID_CONTENT_TYPE`, `INVALID_UPSTREAM_SCHEMA`, `POOL_SHUTDOWN`, `UNSUPPORTED_RUNTIME`).

### 3. `get_batch_forecast`

Fetch forecasts for multiple locations concurrently across the server's per-thread event-loop pool and return per-location outcomes plus aggregate weather statistics.

- **Parameters**:
  - `locations: list[Coordinates]` (required, `1..50` valid coordinate pairs)
  - `forecast_days: int` (optional, default `7`, range `1..16`)
- **Output Type**: `BatchForecastSummary`
  - Partial upstream failures are captured per item (`status="error"`, `error=PublicError`) rather than aborting the entire batch.
  - Invalid request-level inputs (empty list, `>50` locations, out-of-range coordinates, invalid `forecast_days`) fail fast with `INVALID_INPUT`.
- **Concurrency Contract**:
  - Requests are distributed across `LoopPool` workers (round-robin, isolated `asyncio` event loop and `httpx.AsyncClient` per worker thread).
  - Caller cancellation propagates cleanly to pending worker futures without leaving orphaned tasks.

---

## MCP Resources

### `weather://runtime`

Read-only diagnostic resource exposing runtime execution mode.

- **Output Type**: `RuntimeInfo` (JSON)
  - `python_version`
  - `gil_enabled` (post-import `sys._is_gil_enabled()`)
  - `free_threaded_active`
  - `worker_count`
  - `transport`
- **Security Note**: Contains no environment variables, secrets, filesystem paths, or hostnames.

---

## Internal Protocol Boundary (`WeatherClient`)

Dependency-inversion boundary used to isolate tests from live HTTP calls (Constitution Principle IV):

```python
class WeatherClient(Protocol):
    async def fetch_current(self, coords: Coordinates) -> CurrentWeather: ...
    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse: ...
    async def aclose(self) -> None: ...
```

- Production implementation: `OpenMeteoClient` (uses thread/loop-owned `httpx.AsyncClient` with `Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)`, `follow_redirects=False`, `MAX_RESPONSE_BYTES = 1_048_576`, `Content-Type` validation, and strict Pydantic parsing).
- Test implementation: fake `WeatherClient` or `OpenMeteoClient` backed by `httpx.MockTransport`.

---

## Outbound Security Guarantees

1. **No SSRF**: Upstream URL is a fixed constant (`https://api.open-meteo.com/v1/forecast`); redirects disabled (`follow_redirects=False`).
2. **No URL Injection**: Query parameters passed via `httpx` `params={...}` dict only.
3. **Bounded Payloads**: Stream-read capped at `1_048_576` bytes before JSON decoding.
4. **Prompt-Injection Hygiene**: Returned text summaries format validated numeric/date/WMO fields only—no raw upstream error messages or free-form untrusted strings echoed verbatim into LLM instructions.
5. **No Secrets**: Zero API keys, tokens, or auth headers used or logged.
