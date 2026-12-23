# Implementation Plan: Async Free-Threaded Open-Meteo Weather MCP Server

**Branch**: `001-async-mcp-weather` (`feature/async-mcp-weather`) | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

## Summary

Migrate `mcp-server-examples/open-meteo-weather` from a legacy flat `>=3.10` `server.py` example to a constitution-compliant `src/` Python package implementing the **event-loop-per-thread** `asyncio` pattern described in Quansight Labs' *"Scaling asyncio on Free-Threaded Python"* (Python 3.14+ / PEP 779). Each worker thread owns a dedicated `asyncio` event loop and scoped `httpx.AsyncClient`, serving hardened `get_current_weather`, `get_forecast`, and a new bounded `get_batch_forecast` tool (plus a `weather://runtime` diagnostic resource) over `stdio` by default with optional loopback-only `streamable-http` transport. Per updated `FR-009`, the server strictly targets free-threaded Python `3.14t+` (`uv python install 3.14t`, pinned in `.python-version`) and fails fast on GIL-enabled runtimes after dependency imports (`sys._is_gil_enabled() is False`).

## Technical Context

**Language/Version**: Python `>=3.14` (strictly satisfies Constitution Principle II's `>=3.12` floor), pinned to free-threaded CPython **`3.14t`** (PEP 779, `sys._is_gil_enabled() is False`) via `uv python install 3.14t` and `uv python pin 3.14t`. Production startup fails fast with `UNSUPPORTED_RUNTIME` on GIL-enabled builds or if a dependency re-enables the GIL.

**Primary Dependencies**: `httpx>=0.28.1`, `mcp[cli]>=1.4.1` (includes `pydantic` v2). Dev verification tools (pending explicit approval/PyPI verification before install): `ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`.

**Storage**: N/A (stateless read-only adapter over Open-Meteo public HTTPS API; no local DB or persistent cache).

**Testing**: `pytest` with `--cov`, offline & deterministic via `WeatherClient` `Protocol` fakes and `httpx.MockTransport`. Includes unit, contract (MCP tool schemas & error sanitization), and integration tests (multi-worker `LoopPool` lifecycle, cancellation, `stderr`-only logging).

**Target Platform**: macOS / Linux developer workstations and CI runners. Local machine currently has GIL-enabled Python `3.12.16`, `3.14.5`, `3.15.2` (x86_64 macOS); `3.14t` wheel availability on macOS x86_64 MUST be verified during `uv sync --python 3.14t`.

**Project Type**: Standalone Python MCP server package (`mcp-server-examples/open-meteo-weather/`).

**Performance Goals**: Clean concurrent execution across `1..min(cpu_count, 16)` isolated per-thread event loops with measurable multi-core scaling on `python3.14t` in the opt-in offline benchmark (`scripts/bench_loops.py`) for mixed async I/O + batch summary computation; zero event-loop blocking or connection-pool contention across threads.

**Constraints**:
- Fixed allowlisted upstream (`https://api.open-meteo.com/v1/forecast`), `follow_redirects=False`, structured `params={...}`, explicit timeouts (`connect=5s, read=15s, write=5s, pool=5s`), `MAX_RESPONSE_BYTES = 1_048_576`.
- `stdio` mode MUST keep `stdout` strictly free of logs/banners (`stderr` structured logging only).
- `streamable-http` mode defaults to loopback `127.0.0.1:8000` only.
- Bounded batch size (`1..50` locations, `1..16` forecast days).
- Zero secrets, zero dynamic execution primitives, zero blanket suppressions (`# noqa`, `# type: ignore`, `pytest.skip`, `except Exception: pass`).

**Scale/Scope**: Single example package migration (~6–8 small focused modules under `src/open-meteo-weather/`, ~3 test suites, 1 opt-in benchmark script). No changes to other example servers or repo-root tooling.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

### Pre-Design Evaluation

| Principle / Gate | Status | Notes |
|------------------|--------|-------|
| I. Spec-First Execution & Diff Hygiene | PASS | `spec.md` exists; plan created before tasks/implementation; scoped to `mcp-server-examples/open-meteo-weather/`. |
| II. Python Baseline, Layout & Type Integrity | PASS | Targets `>=3.14` / `3.14t` (strictly exceeds `>=3.12` floor), migrates to `src/` layout with `uv.lock`, full public typing, no `Any`, narrow exceptions with `WeatherServiceError`. |
| III. Async Correctness, I/O Safety & MCP Hygiene | PASS | Non-blocking handlers, per-loop `httpx.AsyncClient` lifecycle, `params={...}`, timeouts, bounded response bytes, `stderr`-only structured logging. |
| IV. Testing Discipline & Determinism | PASS | Offline `pytest --cov` using `WeatherClient` `Protocol` fakes and `httpx.MockTransport`; covers validation, errors, timeouts, schemas, and worker lifecycle. |
| V. Security & Untrusted Input Boundaries | PASS | Strict Pydantic bounds (`lat`, `lon`, `forecast_days`, batch size), fixed HTTPS host (no SSRF), no redirects, no secrets, no dynamic exec, sanitized `PublicError`. |
| Supply-Chain & Verification Gates | PASS (with approval gate) | No new runtime dependencies added; dev tools (`ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`) explicitly require user approval before installation during implementation. |

### Post-Design Re-Evaluation

- `research.md`, `data-model.md`, `contracts/mcp-tools.md`, and `quickstart.md` preserve every gate above with zero unapproved compromises.
- Note on `FR-007`, `FR-008`, `FR-009`: updated in [spec.md](./spec.md) and aligned across [research.md](./research.md) (`R-001`–`R-003`), [data-model.md](./data-model.md), [contracts/mcp-tools.md](./contracts/mcp-tools.md), and [quickstart.md](./quickstart.md) — `stdio` + `streamable-http`, batch multi-location/CPU-aggregation tool + benchmark harness, and strict `python3.14t+` via `uv`.
- Complexity note: Introducing `LoopPool` (event-loop-per-thread) instead of a single event loop is directly requested by the feature prompt and recorded under Complexity Tracking below.

## Project Structure

### Documentation (this feature)

```text
specs/001-async-mcp-weather/
├── spec.md                  # Feature specification
├── plan.md                  # This file (/speckit-plan output)
├── research.md              # Phase 0 research & resolved decisions
├── data-model.md            # Phase 1 entities, invariants, and state transitions
├── quickstart.md            # Phase 1 end-to-end validation guide
└── contracts/
    └── mcp-tools.md         # Phase 1 MCP tool/resource & Protocol contracts
```

### Source Code (`mcp-server-examples/open-meteo-weather/`)

```text
mcp-server-examples/open-meteo-weather/
├── pyproject.toml                   # requires-python >=3.14, src layout, ruff/mypy/pytest config
├── uv.lock                          # Committed lockfile (re-resolved cleanly for 3.14t + approved deps)
├── .python-version                  # Pinned to 3.14t (uv python pin 3.14t)
├── README.md                        # Updated run instructions (stdio, streamable-http, 3.14t)
├── scripts/
│   └── bench_loops.py               # Opt-in offline benchmark (1 vs N per-thread loops)
├── src/
│   └── open_meteo_weather/
│       ├── __init__.py              # Package metadata / public exports
│       ├── __main__.py              # CLI entrypoint (--transport, --host, --port, --workers)
│       ├── logging_config.py        # Structured stderr-only logging with redaction filter
│       ├── errors.py                # ErrorCode StrEnum, PublicError, WeatherServiceError
│       ├── models.py                # Pydantic v2 input/output/upstream validation models
│       ├── client.py                # WeatherClient Protocol + OpenMeteoClient (httpx)
│       ├── loop_pool.py             # LoopWorker + LoopPool (event-loop-per-thread executor)
│       ├── service.py               # WeatherService (single + batch orchestration & summary stats)
│       └── server.py                # FastMCP instance, lifespan, tools, weather://runtime resource
└── tests/
    ├── unit/
    │   ├── test_models.py           # Coordinate, batch, forecast, current weather validation
    │   ├── test_client.py           # MockTransport tests: params, timeout, size cap, content-type
    │   ├── test_service.py          # Partial failures, summary math, error sanitization
    │   └── test_loop_pool.py        # Per-thread loop isolation, cancellation, clean shutdown
    ├── contract/
    │   └── test_mcp_contracts.py    # FastMCP tool output schemas, resource shape, sanitized errors
    └── integration/
        └── test_server_lifecycle.py # Full lifespan startup/shutdown, concurrent batch, stderr hygiene
```

**Structure Decision**: Migrate `mcp-server-examples/open-meteo-weather/` in place using the constitution-mandated `src/` layout and clean separation between protocol validation (`models.py`), HTTP boundary (`client.py`), concurrency engine (`loop_pool.py`), domain aggregation (`service.py`), and MCP adapter (`server.py`). Legacy flat `server.py` is replaced by `src/open-meteo-weather/server.py` (with `README.md` updated to the new `uv run open-meteo-weather` and `mcp dev src/open-meteo-weather/server.py` commands).

## Complexity Tracking

| Violation / Deviation | Why Needed | Simpler Alternative Rejected Because |
|-----------------------|------------|-------------------------------------|
| Per-thread `LoopPool` (`loop_pool.py`) instead of single `asyncio` event loop | Explicitly required by feature request to implement Quansight Labs' *"Scaling asyncio on Free-Threaded Python"* event-loop-per-thread pattern and validate multi-core scaling with isolated per-loop `httpx.AsyncClient` instances. | Single shared event loop does not exercise multi-loop free-threaded `asyncio` scheduling across CPU cores. |
| Optional `streamable-http` transport alongside `stdio` | Enables concurrent multi-client MCP requests against the worker pool while keeping existing `stdio` Claude Desktop compatibility intact. | `stdio` only limits concurrent stress testing to batch tool calls within one client stream; HTTP only breaks existing `stdio` docs. |

## Risks & Verification Notes

1. **Free-threaded macOS x86_64 wheel gaps (higher risk under strict `3.14t+`)**: Even though `pydantic-core` and `cryptography` publish `cp314t` wheels, Intel macOS availability must be tested during `uv sync --python 3.14t`. Because `FR-009` strictly requires `3.14t+` with no GIL fallback, any dependency lacking a `cp314t` wheel (or triggering a GIL re-enable `RuntimeWarning`) blocks startup and must be resolved (build from source, upgrade, or swap) during implementation.
2. **`uv` lockfile & approval gate**: Installing `3.14t` via `uv python install 3.14t` and adding dev tools (`ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`) requires explicit user approval and PyPI check before editing `pyproject.toml`.
3. **Minor `spec.md` formatting cleanup**: `FR-007`–`FR-009` carry the user's decided values inline in prose; consider tidying phrasing/status in [spec.md](./spec.md) when reviewing.
