---

description: "Actionable, dependency-ordered task list for Async Free-Threaded Open-Meteo Weather MCP Server"
---

# Tasks: Async Free-Threaded Open-Meteo Weather MCP Server

**Input**: Design documents from `/specs/001-async-mcp-weather/`

**Prerequisites**: [plan.md](./plan.md), [spec.md](./spec.md), [research.md](./research.md), [data-model.md](./data-model.md), [contracts/mcp-tools.md](./contracts/mcp-tools.md), [quickstart.md](./quickstart.md)

**Tests**: Included per Constitution Principle IV (NON-NEGOTIABLE) and `spec.md` US1–US3 offline deterministic verification requirements. Write tests FIRST inside each story phase and confirm they fail before implementing.

**Organization**: Tasks are grouped by user story (`US1`, `US2`, `US3`) to enable independent implementation, testing, and incremental delivery.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story label (`US1`, `US2`, `US3`) — used only in User Story phases
- All source and test paths are relative to `mcp-server-examples/open-meteo-weather/` unless prefixed otherwise

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize the `src/` package layout, install and pin free-threaded Python `3.14t`, approve dev tooling, and configure quality gates.

- [ ] T001 Create package directories `src/open-meteo-weather/`, `scripts/`, `tests/unit/`, `tests/contract/`, `tests/integration/`, and empty `src/open-meteo-weather/__init__.py` under `mcp-server-examples/open-meteo-weather/`
- [ ] T002 Install and pin free-threaded Python `3.14t` via `uv python install 3.14t` and `uv python pin 3.14t` in `mcp-server-examples/open-meteo-weather/.python-version` (verify macOS x86_64 `cp314t` wheel availability and confirm no GIL-re-enabling `RuntimeWarning` after importing `mcp`, `pydantic`, and `httpx`)
- [ ] T003 Obtain explicit user approval and PyPI verification for dev dependencies (`ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`) per `.specify/memory/constitution.md`, then update `requires-python = ">=3.14"`, `[project.scripts]` (`open-meteo-weather = "open_meteo_weather.__main__:main"`), build-system mapping importable package `open_meteo_weather` to literal folder `src/open-meteo-weather/` (hyphens are invalid Python identifiers), and `[dependency-groups] dev` in `mcp-server-examples/open-meteo-weather/pyproject.toml` and re-resolve `mcp-server-examples/open-meteo-weather/uv.lock` with `uv sync --python 3.14t --all-groups`
- [ ] T004 [P] Configure `[tool.ruff]` (including `T20` ban on `print()`), `[tool.mypy]` (strict typing, no `Any`), and `[tool.pytest.ini_options]` (offline defaults, coverage settings) in `mcp-server-examples/open-meteo-weather/pyproject.toml`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared error types, `stderr`-only structured logging, and core validated coordinate model required by all user stories.

**⚠️ CRITICAL**: Complete this phase before starting User Story 1, User Story 2, or User Story 3.

- [ ] T005 [P] Implement `ErrorCode` (`StrEnum` including `UNSUPPORTED_RUNTIME` and `POOL_SHUTDOWN`), `PublicError` (citing `data-model.md`: `PublicError.code`, `PublicError.message`), and `WeatherServiceError` exception wrapper in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/errors.py`
- [ ] T006 [P] Implement structured JSON/key-value `stderr`-only logging configuration with field redaction filter (prohibiting `stdout` output and secret/payload leaks) in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/logging_config.py`
- [ ] T007 [P] Implement frozen Pydantic base model `Coordinates` (citing `data-model.md`: `Coordinates.latitude`, `Coordinates.longitude`) in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/models.py`
- [ ] T008 Implement post-import free-threaded runtime check helper `assert_free_threaded()` and `RuntimeInfo` model builder (citing `data-model.md`: `RuntimeInfo.python_version`, `RuntimeInfo.gil_enabled`, `RuntimeInfo.free_threaded_active`, `RuntimeInfo.worker_count`, `RuntimeInfo.transport`) with injectable `gil_enabled_fn` for deterministic testing in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/runtime.py`

**Checkpoint**: Foundation ready — user story implementation can proceed.

---

## Phase 3: User Story 1 - Retrieve Validated Current Weather and Forecast (Priority: P1) 🎯 MVP

**Goal**: Deliver hardened, strictly typed `get_current_weather` and `get_forecast` MCP tools backed by a `WeatherClient` `Protocol` and safe `OpenMeteoClient` (`httpx.AsyncClient` with `params={...}`, timeouts, `follow_redirects=False`, content-type check, and 1 MiB response cap), runnable over `stdio` and loopback `streamable-http`.

**Independent Test**: Invoke `get_current_weather` and `get_forecast` via MCP tool calls against `httpx.MockTransport` / fake `WeatherClient` and verify coordinate validation, structured output schemas, `params={...}` construction, and sanitized `PublicError` responses with zero live network access.

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST and verify they FAIL before implementing US1 production code.**

- [ ] T009 [P] [US1] Write offline unit tests for `Coordinates`, `CurrentWeather`, `DailyForecast`, `ForecastResponse`, and upstream payload validation (bounds, `NaN`/`inf`, array length mismatch, `temperature_max_c >= temperature_min_c`) in `mcp-server-examples/open-meteo-weather/tests/unit/test_models.py`
- [ ] T010 [P] [US1] Write offline `httpx.MockTransport` unit tests for `OpenMeteoClient` (structured `params={...}` with no f-string URL interpolation, `follow_redirects=False`, timeouts, HTTP 4xx/5xx, non-JSON content type, >1 MiB payload cap, malformed JSON, sanitized `WeatherServiceError`) in `mcp-server-examples/open-meteo-weather/tests/unit/test_client.py`
- [ ] T011 [P] [US1] Write contract tests verifying `get_current_weather` and `get_forecast` FastMCP input/output schemas (fixing legacy `-> str` vs `dict` mismatch), dual structured output, and sanitized error responses (no tracebacks/paths/payloads) in `mcp-server-examples/open-meteo-weather/tests/contract/test_mcp_contracts.py`

### Implementation for User Story 1

- [ ] T012 [US1] Add frozen Pydantic output and untrusted-boundary upstream models (`CurrentWeather`, `DailyForecast`, `ForecastResponse`, `OpenMeteoCurrentPayload`, `OpenMeteoDailyPayload`) citing `data-model.md` (`CurrentWeather.coordinates`, `CurrentWeather.observed_at`, `CurrentWeather.temperature_c`, `CurrentWeather.apparent_temperature_c`, `CurrentWeather.relative_humidity_pct`, `CurrentWeather.is_day`, `CurrentWeather.precipitation_mm`, `CurrentWeather.rain_mm`, `CurrentWeather.showers_mm`, `CurrentWeather.snowfall_cm`, `CurrentWeather.cloud_cover_pct`, `CurrentWeather.pressure_msl_hpa`, `CurrentWeather.surface_pressure_hpa`, `CurrentWeather.wind_speed_kmh`, `CurrentWeather.wind_direction_deg`, `CurrentWeather.wind_gusts_kmh`, `CurrentWeather.weather_code`, `DailyForecast.date`, `DailyForecast.temperature_max_c`, `DailyForecast.temperature_min_c`, `DailyForecast.precipitation_sum_mm`, `DailyForecast.weather_code`, `ForecastResponse.coordinates`, `ForecastResponse.timezone`, `ForecastResponse.days`, `ForecastResponse.summary`, and `OpenMeteoDailyPayload`/`OpenMeteoCurrentPayload` length/schema invariants) in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/models.py`
- [ ] T013 [US1] Implement `WeatherClient` `Protocol` and `OpenMeteoClient` (fixed `https://api.open-meteo.com/v1/forecast`, structured `params={...}`, `httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)`, `follow_redirects=False`, JSON `Content-Type` validation, streamed 1 MiB cap, narrow exception mapping to `WeatherServiceError`) per `contracts/mcp-tools.md` in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/client.py` (depends on T005, T012)
- [ ] T014 [US1] Implement `WeatherService` single-location orchestration (`get_current_weather`, `get_forecast`) with concise formatted summary builder containing only validated numeric/date/WMO fields in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/service.py` (depends on T012, T013)
- [ ] T015 [US1] Implement `FastMCP("weather")` server adapter with async lifespan managing `OpenMeteoClient` cleanup, `get_current_weather` and `get_forecast` tools matching `contracts/mcp-tools.md`, and sanitized MCP error conversion in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/server.py` (depends on T006, T008, T014)
- [ ] T016 [US1] Implement CLI entrypoint supporting `--transport stdio|streamable-http` (default `stdio`), `--host` (default `127.0.0.1`), `--port` (default `8000`, `1024..65535`), and `--workers` (`1..min(cpu_count, 16)`), enforcing post-import `assert_free_threaded()` and `stderr`-only logging in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/__main__.py` (depends on T006, T008, T015)

**Checkpoint**: User Story 1 (MVP) delivers validated, hardened `get_current_weather` and `get_forecast` over `stdio` and loopback `streamable-http`, fully testable offline.

---

## Phase 4: User Story 2 - Multi-Loop Free-Threaded Async Execution (Priority: P2)

**Goal**: Implement Quansight Labs' event-loop-per-thread `LoopPool` executor, wire `get_batch_forecast` (bounded fan-out + pure-Python summary stats + partial failure isolation) and `weather://runtime` resource, verify clean cancellation/shutdown and GIL-enabled rejection, and provide the opt-in offline benchmark harness `scripts/bench_loops.py`.

**Independent Test**: Submit concurrent weather batch requests across multiple `LoopWorker` threads (mocked transport), verify per-thread loop/client isolation, partial-failure handling, caller cancellation, clean shutdown with zero leaked threads, `UNSUPPORTED_RUNTIME` rejection when `gil_enabled=True`, and run `scripts/bench_loops.py` offline.

### Tests for User Story 2 ⚠️

> **NOTE: Write these tests FIRST and verify they FAIL before implementing US2 production code.**

- [ ] T017 [P] [US2] Write unit tests for `LoopWorker` and `LoopPool` (state transitions from `data-model.md`, one unique OS thread + event loop + `WeatherClient` per worker, round-robin dispatch, cancellation propagation, `POOL_SHUTDOWN` on stopped/failed pool, clean shutdown with zero leaked threads) in `mcp-server-examples/open-meteo-weather/tests/unit/test_loop_pool.py`
- [ ] T018 [P] [US2] Write unit tests for `WeatherService.get_batch_forecast` (validates `BatchForecastRequest` limits, isolates partial upstream errors in `BatchLocationResult`, computes exact `BatchForecastSummary` aggregates when some or all succeed, handles `succeeded_count == 0`) in `mcp-server-examples/open-meteo-weather/tests/unit/test_service.py`
- [ ] T019 [P] [US2] Write integration tests covering full `FastMCP` lifespan startup/shutdown with `LoopPool`, concurrent `get_batch_forecast` calls, `weather://runtime` resource output, strict `assert_free_threaded()` failure path (`UNSUPPORTED_RUNTIME` when `gil_enabled=True`), and `stdout` cleanliness (zero stray logs) in `mcp-server-examples/open-meteo-weather/tests/integration/test_server_lifecycle.py`

### Implementation for User Story 2

- [ ] T020 [US2] Add frozen Pydantic batch models (`BatchForecastRequest`, `BatchLocationResult`, `BatchForecastSummary`) citing `data-model.md` (`BatchForecastRequest.locations`, `BatchForecastRequest.forecast_days`, `BatchLocationResult.index`, `BatchLocationResult.coordinates`, `BatchLocationResult.status`, `BatchLocationResult.forecast`, `BatchLocationResult.error`, `BatchForecastSummary.requested_count`, `BatchForecastSummary.succeeded_count`, `BatchForecastSummary.failed_count`, `BatchForecastSummary.overall_min_temp_c`, `BatchForecastSummary.overall_max_temp_c`, `BatchForecastSummary.total_precipitation_mm`, `BatchForecastSummary.workers_used`, `BatchForecastSummary.gil_enabled`, `BatchForecastSummary.results`) in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/models.py`
- [ ] T021 [US2] Implement `LoopWorker` and `LoopPool` following `data-model.md` state transitions (`CREATED`, `STARTING`, `RUNNING`, `STOPPING`, `STOPPED`, `FAILED`), creating one private `asyncio` event loop and one scoped `WeatherClient` per worker thread, dispatching via thread-safe round-robin + `asyncio.run_coroutine_threadsafe` / `asyncio.wrap_future`, cancelling pending tasks and closing clients on shutdown in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/loop_pool.py` (depends on T005, T013)
- [ ] T022 [US2] Extend `WeatherService` with `get_batch_forecast` dispatching concurrent `fetch_forecast` calls across `LoopPool`, isolating per-location `WeatherServiceError` into `BatchLocationResult`, and computing pure-Python `BatchForecastSummary` aggregates in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/service.py` (depends on T020, T021)
- [ ] T023 [US2] Wire `LoopPool` into `FastMCP` lifespan, route `get_current_weather` and `get_forecast` through `LoopPool`, register `get_batch_forecast` tool and `weather://runtime` resource (matching `contracts/mcp-tools.md`), and extend `tests/contract/test_mcp_contracts.py` for the new tool and resource schemas in `mcp-server-examples/open-meteo-weather/src/open-meteo-weather/server.py` (depends on T015, T022)
- [ ] T024 [P] [US2] Implement opt-in offline benchmark script comparing `--workers 1` vs `--workers N` using deterministic `httpx.MockTransport` plus synthetic summary CPU computation, printing elapsed time, throughput, `workers`, and post-import `gil_enabled` in `mcp-server-examples/open-meteo-weather/scripts/bench_loops.py` (depends on T021, T022)

**Checkpoint**: User Stories 1 and 2 work end-to-end across isolated per-thread event loops on free-threaded Python `3.14t+`, with offline scaling benchmark ready.

---

## Phase 5: User Story 3 - Deterministic Verification & Constitution Compliance (Priority: P3)

**Goal**: Verify every constitution gate locally with zero live network calls, zero blanket suppressions, zero secret/vulnerability issues, and confirmed strict `3.14t+` runtime enforcement.

**Independent Test**: Run all five constitution verification gates plus the negative GIL-enabled check inside `mcp-server-examples/open-meteo-weather/` and confirm every command exits cleanly with exact recorded output.

- [ ] T025 [US3] Audit `mcp-server-examples/open-meteo-weather/src/` and `tests/` for blanket suppressions (`# noqa`, `# type: ignore`, `pytest.skip`, `except Exception: pass`), unjustified `Any`, `print()` calls, and f-string URL interpolation; fix any findings without weakening tests
- [ ] T026 [US3] Run `uv run ruff format --check .`, `uv run ruff check .`, and `uv run mypy src tests` inside `mcp-server-examples/open-meteo-weather/` and resolve any formatting, lint, or strict typing failures (depends on T025)
- [ ] T027 [US3] Run offline `uv run pytest --cov` inside `mcp-server-examples/open-meteo-weather/` and confirm 100% deterministic pass with coverage of validation, error, timeout, cancellation, and runtime-guard paths (depends on T025)
- [ ] T028 [US3] Run `uv run pip-audit` and secret scan against `mcp-server-examples/open-meteo-weather/` and record exact pass/fail results (depends on T003)

**Checkpoint**: All constitution verification gates pass with exact command outputs documented.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Remove obsolete legacy entrypoint, update documentation, and execute end-to-end quickstart validation.

- [ ] T029 Remove legacy flat `mcp-server-examples/open-meteo-weather/server.py` once `src/open-meteo-weather/server.py` and `open-meteo-weather` CLI entrypoint pass all tests (depends on T026, T027)
- [ ] T030 [P] Update `mcp-server-examples/open-meteo-weather/README.md` with Python `3.14t` setup (`uv python install 3.14t`), `uv run open-meteo-weather` (`stdio` & `streamable-http`), updated `mcp dev src/open-meteo-weather/server.py`, Claude Desktop config, and offline benchmark commands
- [ ] T031 Run full validation steps from `specs/001-async-mcp-weather/quickstart.md` (including `gil_enabled= False` check on `3.14t`, negative `UNSUPPORTED_RUNTIME` check on GIL-enabled `3.14`, MCP smoke checks, and `scripts/bench_loops.py --workers 1` vs `--workers 4`) and capture exact command/result summary (depends on T026, T027, T028, T029)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1 (Setup)**: No dependencies — start immediately.
- **Phase 2 (Foundational)**: Depends on Phase 1 completion — blocks US1, US2, and US3.
- **Phase 3 (US1 - P1 MVP)**: Depends on Phase 2. Delivers validated `get_current_weather` & `get_forecast`.
- **Phase 4 (US2 - P2)**: Depends on Phase 2 and reuses US1 `models.py`, `client.py`, `service.py`, and `server.py` (`T012`–`T015`).
- **Phase 5 (US3 - P3)**: Depends on US1 and US2 implementation being complete.
- **Phase 6 (Polish)**: Depends on US3 verification passing.

### Parallel Opportunities

- **Setup**: `T004` can run in parallel with `T002`/`T003` configuration edits once `pyproject.toml` baseline is decided.
- **Foundational**: `T005`, `T006`, and `T007` touch distinct files and can run in parallel.
- **US1 Tests**: `T009`, `T010`, and `T011` can run in parallel before `T012`–`T016`.
- **US2 Tests**: `T017`, `T018`, and `T019` can run in parallel before `T020`–`T024`.
- **US2 Polish**: `T024` (`scripts/bench_loops.py`) can run in parallel with `T023` (`server.py` wiring) once `T021` and `T022` complete.
- **Polish**: `T030` (`README.md`) can run in parallel with `T029` (legacy `server.py` removal).

---

## Parallel Example: User Story 1

```bash
# Write US1 offline tests in parallel first (verify they fail before implementation):
T009: mcp-server-examples/open-meteo-weather/tests/unit/test_models.py
T010: mcp-server-examples/open-meteo-weather/tests/unit/test_client.py
T011: mcp-server-examples/open-meteo-weather/tests/contract/test_mcp_contracts.py
```

## Parallel Example: User Story 2

```bash
# Write US2 offline tests in parallel first:
T017: mcp-server-examples/open-meteo-weather/tests/unit/test_loop_pool.py
T018: mcp-server-examples/open-meteo-weather/tests/unit/test_service.py
T019: mcp-server-examples/open-meteo-weather/tests/integration/test_server_lifecycle.py
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete **Phase 1: Setup** (`T001`–`T004`, including user approval of dev deps & `3.14t` wheel verification).
2. Complete **Phase 2: Foundational** (`T005`–`T008`).
3. Complete **Phase 3: User Story 1** (`T009`–`T016`).
4. **STOP and VALIDATE**: Confirm `get_current_weather` and `get_forecast` pass offline unit/contract tests before adding multi-loop fan-out.

### Incremental Delivery

1. Setup + Foundational → package skeleton, `3.14t` runtime guard, error & logging primitives.
2. User Story 1 (MVP) → hardened single-location weather tools over `stdio` + `streamable-http`.
3. User Story 2 → event-loop-per-thread `LoopPool`, `get_batch_forecast`, `weather://runtime`, offline benchmark harness.
4. User Story 3 + Polish → full constitution gate verification (`ruff`, `mypy`, `pytest --cov`, `pip-audit`, secret scan), legacy `server.py` removal, `README.md`, and `quickstart.md` validation.

---

## Notes

- Remember the explicit constitution approval gate in `T003` before installing dev dependencies or modifying `pyproject.toml`.
- Keep commits scoped strictly to `mcp-server-examples/open-meteo-weather/` and `specs/001-async-mcp-weather/`.
- Path naming note: the inner folder is literally `src/open-meteo-weather/` per user choice; because hyphens are invalid in Python import identifiers, `T003` maps importable package `open_meteo_weather` to `src/open-meteo-weather/` in `pyproject.toml`.
- Verify tests fail before implementing production code; never weaken, skip, or delete tests to pass.
