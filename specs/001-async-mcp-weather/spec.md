# Feature Specification: Async Free-Threaded Open-Meteo Weather MCP Server

**Feature Branch**: `feature/async-mcp-weather`

**Created**: 2026-12-19

**Status**: Draft

**Input**: User description: "lets migrate the open-meteo-weather to python \"https://labs.quansight.org/blog/scaling-asyncio-on-free-threaded-python\" idea"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retrieve Validated Current Weather and Forecast (Priority: P1)

As an MCP client user, I want to query current weather and multi-day forecasts for a geographic coordinate through the migrated `open-meteo-weather` MCP server with strict input validation, reliable async HTTP handling, and safe formatted responses.

**Why this priority**: Preserves and hardens the existing core capability of `mcp-server-examples/open-meteo-weather` while bringing it into compliance with the project constitution.

**Independent Test**: Invoke `get_current_weather` and `get_forecast` via MCP tool calls against a mocked HTTP transport and verify valid coordinate handling, structured responses, and sanitized errors on invalid inputs or upstream failures.

**Acceptance Scenarios**:

1. **Given** valid latitude (`[-90, 90]`) and longitude (`[-180, 180]`), **When** `get_forecast` is called, **Then** the server returns a formatted multi-day forecast using structured query parameters without f-string URL interpolation.
2. **Given** valid latitude and longitude, **When** `get_current_weather` is called, **Then** the server returns structured data matching its declared MCP output schema (fixing the existing `-> str` vs raw `dict` mismatch).
3. **Given** out-of-range coordinates or malformed upstream JSON, **When** either tool is called, **Then** the server returns a concise, sanitized error without leaking stack traces, internal paths, or raw payloads.

---

### User Story 2 - Multi-Loop Free-Threaded Async Execution (Priority: P2)

As an operator or developer exploring free-threaded Python `asyncio` (per Quansight Labs' event-loop-per-thread pattern), I want the server to execute concurrent weather workloads across dedicated per-thread event loops on free-threaded Python builds (`python3.14t+`) without shared mutable event-loop state.

**Why this priority**: Implements the core architectural motivation requested by the user while keeping single-request behavior intact.

**Independent Test**: Submit concurrent weather requests across multiple worker threads running isolated event loops (mocked transport) and verify thread-safe isolation, clean startup/shutdown, and deterministic results.

**Acceptance Scenarios**:

1. **Given** a free-threaded Python runtime (`sys._is_gil_enabled() == False`), **When** concurrent requests are dispatched to the worker pool, **Then** each worker thread owns an isolated `asyncio` event loop and manages its own client lifecycle cleanly.
2. **Given** a shutdown signal or request cancellation, **When** the server stops, **Then** all worker loops, pending tasks, and HTTP clients close cleanly without hanging threads or leaked sockets.

---

### User Story 3 - Deterministic Verification & Constitution Compliance (Priority: P3)

As a maintainer, I want the migrated package to pass offline tests, strict typing, linting, formatting, and dependency/security checks defined in the project constitution.

**Why this priority**: Ensures the migration is maintainable, secure, and verifiable in CI without live network access.

**Independent Test**: Run `ruff format --check .`, `ruff check .`, `mypy src tests`, and `pytest --cov` inside the migrated package with no network access.

**Acceptance Scenarios**:

1. **Given** the migrated `src/` package and offline test suite, **When** verification gates run, **Then** formatting, linting, strict typing, and tests pass without blanket suppressions or live HTTP calls.

---

### Edge Cases

- Coordinates outside `[-90, 90]` / `[-180, 180]`, `NaN`, or `inf`.
- Upstream Open-Meteo timeout, HTTP 4xx/5xx status, invalid content type, or oversized response payload.
- Unexpected or missing fields in upstream JSON (`daily`, `current`, array length mismatch).
- Running on a standard GIL-enabled Python build vs a free-threaded (`t`) build.
- Writing any log or banner to `stdout` when using MCP `stdio` transport (must be `stderr` only).
- Worker thread exception or cancellation during concurrent batch execution.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST provide validated MCP tools for current weather (`get_current_weather`) and forecast (`get_forecast`) with explicit input and output schemas matching runtime return types.
- **FR-002**: System MUST construct outbound Open-Meteo URLs using structured query parameter mappings (`params={...}`), enforce explicit connect/read/write timeouts, verify HTTP status and content type, and bound response payload size.
- **FR-003**: System MUST treat all tool arguments and upstream API payloads as untrusted input, validating coordinate bounds and schema fields before returning sanitized results or errors.
- **FR-004**: System MUST run an event-loop-per-thread execution architecture compatible with free-threaded Python `asyncio` (inspired by https://labs.quansight.org/blog/scaling-asyncio-on-free-threaded-python).
- **FR-005**: System MUST isolate HTTP client lifecycles and mutable state per event loop/thread, close all resources cleanly on shutdown, and direct structured logs exclusively to `stderr`.
- **FR-006**: System MUST follow the project constitution (`>=3.12` minimum floor or higher if free-threaded requires it, `src/` layout, `uv` + committed `uv.lock`, full public typing, no blanket suppressions, offline deterministic tests).
- **FR-007**: System MUST define the target MCP transport keep `stdio` and Streamable HTTP.
- **FR-008**: System MUST define the free-threaded workload scope add a batch multi-location/CPU-aggregation tool and benchmark harness.
- **FR-009**: System MUST define runtime behavior on standard GIL-enabled Python builds [update the python with uv] `python3.14t+` strictly.

### Key Entities

- **Coordinates**: Validated geographic location (`latitude` in `[-90, 90]`, `longitude` in `[-180, 180]`, finite floats).
- **CurrentWeather**: Typed snapshot of current weather measurements returned by `get_current_weather`.
- **DailyForecast**: Typed daily forecast entry (date, max/min temperature, precipitation sum, weather code) returned by `get_forecast`.
- **LoopWorker**: Thread-owned worker hosting a single `asyncio` event loop and its scoped async HTTP client lifecycle.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of existing weather tool behaviors remain available with strict input/output validation and zero f-string URL interpolation.
- **SC-002**: 100% of unit and contract tests run offline and deterministically with `pytest --cov` passing.
- **SC-003**: `ruff format --check .`, `ruff check .`, and `mypy src tests` exit with code 0 and zero blanket suppressions.
- **SC-004**: Concurrent workload execution completes across multiple per-thread event loops with zero leaked threads, unclosed clients, or `stdout` log pollution.

## Assumptions

- Data classification: Weather coordinates and Open-Meteo public forecasts are non-secret public data; no API keys or user credentials are required.
- Open-Meteo API (`https://api.open-meteo.com/v1/forecast`) remains the fixed allowlisted upstream host (no arbitrary user-supplied URLs).
- Migration preserves `mcp-server-examples/open-meteo-weather` as the target package location unless specified otherwise during planning.
- Free-threaded Python (`python3.14t` / `python3.15t`) is not currently installed locally; runtime checks and dependency wheel compatibility will be evaluated during planning.
