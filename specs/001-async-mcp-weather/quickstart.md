# Quickstart Validation Guide: Async Free-Threaded Open-Meteo Weather MCP Server

**Feature**: `001-async-mcp-weather` | **Date**: 2026-12-19 | **Plan**: [plan.md](./plan.md)

This guide defines the end-to-end validation steps to run once implementation completes. For schema and interface details, see [data-model.md](./data-model.md) and [contracts/mcp-tools.md](./contracts/mcp-tools.md).

## 1. Prerequisites

- [`uv`](https://docs.astral.sh/uv/) installed.
- **Python `3.14t+` (free-threaded, no-GIL)** — strictly required by `FR-009` (`sys._is_gil_enabled() is False`).
- Note: Dev dependencies (`ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`) require explicit approval and PyPI verification before adding to `pyproject.toml` per [constitution.md](../../.specify/memory/constitution.md).

## 2. Environment Setup

Run from `mcp-server-examples/open-meteo-weather/`:

```bash
uv python install 3.14t
uv python pin 3.14t
uv sync --python 3.14t --all-groups
uv run python -c "import sys; print(sys.version); print('gil_enabled=', sys._is_gil_enabled())"
```

Expected: prints `free-threading build` and `gil_enabled= False` (confirm no `RuntimeWarning` re-enabled the GIL after importing `mcp`, `pydantic`, and `httpx`).

Negative check (confirm fail-fast guard rejects a GIL-enabled interpreter):

```bash
uv run --python 3.14 python -m open_meteo_weather --transport stdio
```

Expected: exits non-zero with a sanitized `UNSUPPORTED_RUNTIME` message on `stderr` and nothing on `stdout`.

## 3. Constitution Verification Gates (Offline)

Run inside `mcp-server-examples/open-meteo-weather/`:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy open_meteo_weather tests
uv run pytest --cov
uv run pip-audit
```

Expected:
- All 5 commands exit `0`.
- `pytest --cov` runs completely offline using `Protocol` fakes / `httpx.MockTransport` with zero live network requests.
- Zero unexplained `# noqa`, `# type: ignore`, or `pytest.skip` markers.

## 4. MCP Server Smoke Checks

### A. `stdio` transport (default)

```bash
uv run open-meteo-weather --transport stdio --workers 4
```

Or inspect interactively with MCP Inspector:

```bash
uv run mcp dev open_meteo_weather/open-meteo-weather/server.py
```

Validate:
1. `weather://runtime` returns `RuntimeInfo` with expected `python_version`, `gil_enabled`, `worker_count=4`, `transport="stdio"`.
2. `get_current_weather(latitude=52.52, longitude=13.41)` returns structured `CurrentWeather` matching its `outputSchema`.
3. `get_forecast(latitude=52.52, longitude=13.41, forecast_days=3)` returns `ForecastResponse` with 3 daily entries and concise `summary`.
4. `get_batch_forecast` with 5 valid locations returns `BatchForecastSummary` with `succeeded_count=5`, `failed_count=0`, and aggregate stats.
5. `get_forecast(latitude=999, longitude=0)` fails with sanitized `INVALID_INPUT` error (no traceback).
6. All startup/runtime logs appear on `stderr` only; `stdout` carries valid JSON-RPC only.

### B. `streamable-http` transport (optional local concurrency check)

```bash
uv run open-meteo-weather --transport streamable-http --host 127.0.0.1 --port 8000 --workers 4
```

Expected: binds strictly to `127.0.0.1:8000`, accepts concurrent MCP client sessions, and shuts down all worker loops cleanly on `SIGINT`/`SIGTERM`.

## 5. Offline Multi-Loop Scaling Check (Opt-In Benchmark)

```bash
uv run python scripts/bench_loops.py --workers 1 --requests 200
uv run python scripts/bench_loops.py --workers 4 --requests 200
```

Expected:
- Runs offline against deterministic mock transport plus synthetic summary computation.
- Reports elapsed wall time, throughput, `workers`, and post-import `gil_enabled`.
- On `python3.14t` across multiple cores, multi-worker runs scale concurrent CPU + async work without errors, leaked threads, or unclosed clients.
