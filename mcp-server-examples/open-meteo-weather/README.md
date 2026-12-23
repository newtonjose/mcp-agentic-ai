# Weather MCP Server Powered by the Open-Meteo API

Hardened Python MCP server for the [Open-Meteo API](https://open-meteo.com/en/docs), migrated to a `src/` layout using the **event-loop-per-thread `asyncio` pattern** on **free-threaded Python `3.14t+`** (inspired by Quansight Labs' [*Scaling asyncio on Free-Threaded Python*](https://labs.quansight.org/blog/scaling-asyncio-on-free-threaded-python)).

## Requirements

- [uv](https://docs.astral.sh/uv/)
- **Free-threaded Python `3.14t+`** (`sys._is_gil_enabled() is False` is enforced at startup after importing dependencies)

## Setup

```bash
uv python install 3.14t
uv python pin 3.14t
uv sync --python 3.14t --all-groups
```

Verify free-threaded mode:

```bash
uv run python -c "import sys; print(sys.version); print('gil_enabled=', sys._is_gil_enabled())"
```

## Running the Server

### `stdio` transport (default)

```bash
uv run open-meteo-weather --transport stdio --workers 4
```

### `streamable-http` transport (loopback-only default)

```bash
uv run open-meteo-weather --transport streamable-http --host 127.0.0.1 --port 8000 --workers 4
```

### MCP Inspector

```bash
uv run mcp dev open_meteo_weather/open-meteo-weather/server.py
```

## Available Tools & Resources

- **`get_current_weather(latitude, longitude)`** — validated `CurrentWeather` snapshot.
- **`get_forecast(latitude, longitude, forecast_days=7)`** — validated `ForecastResponse` (`1..16` days).
- **`get_batch_forecast(locations, forecast_days=7)`** — bounded concurrent fan-out (`1..50` locations) across per-thread event loops with partial-failure isolation and aggregate stats (`BatchForecastSummary`).
- **`weather://runtime`** — read-only runtime diagnostic resource (`python_version`, `gil_enabled`, `free_threaded_active`, `worker_count`, `transport`).

## Verification Gates (Offline)

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy open_meteo_weather/open-meteo-weather tests
uv run pytest --cov
uv run pip-audit
```

## Offline Multi-Loop Benchmark

```bash
uv run python scripts/bench_loops.py --workers 1 --requests 200
uv run python scripts/bench_loops.py --workers 4 --requests 200
```

## Claude Desktop Configuration

```json
{
  "mcpServers": {
    "weather": {
      "command": "/absolute/path/to/uv",
      "args": [
        "run",
        "--directory",
        "/absolute/path/to/mcp-server-examples/open-meteo-weather",
        "open-meteo-weather",
        "--transport",
        "stdio",
        "--workers",
        "4"
      ]
    }
  }
}
```
