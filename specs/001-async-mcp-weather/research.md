# Phase 0 Research: Async Free-Threaded Open-Meteo Weather MCP Server

**Feature**: `001-async-mcp-weather` | **Date**: 2026-12-19 | **Spec**: [spec.md](./spec.md)

## Research Tasks & Resolved Decisions

### R-001: Target MCP Transport (`FR-007`)

- **Decision**: Keep `stdio` as the default transport and support optional `streamable-http` via a CLI flag (`--transport stdio|streamable-http`, defaulting to `stdio`). Bind HTTP mode strictly to `127.0.0.1` by default with explicit port configuration.
- **Rationale**:
  - Preserves drop-in compatibility with existing Claude Desktop and MCP Inspector instructions in `mcp-server-examples/open-meteo-weather/README.md`.
  - Enables exercising concurrent multi-client requests over `streamable-http` when benchmarking or demonstrating multi-loop free-threaded execution, without breaking `stdio` users.
  - Defaulting HTTP binding to loopback (`127.0.0.1`) avoids accidentally exposing an unauthenticated server on network interfaces.
- **Alternatives considered**:
  - *`stdio` only*: Simplest, preserves existing README, but limits concurrent request stress testing to batch tool calls within a single client session.
  - *`streamable-http` only*: Breaks existing `stdio` Claude Desktop configuration and MCP course conventions.

### R-002: Free-Threaded Workload Scope (`FR-008`)

- **Decision**: Keep and harden `get_current_weather` and `get_forecast` (routed through the loop pool), and add a bounded `get_batch_forecast` tool (accepting up to 50 validated coordinate pairs) that fans out work across the event-loop-per-thread pool and computes pure-Python summary statistics (e.g., global min/max temperature, total precipitation, hottest/wettest locations). Also expose a read-only `weather://runtime` resource reporting Python version, `sys._is_gil_enabled()`, and active worker count. Include an opt-in offline benchmark script (`scripts/bench_loops.py`) comparing 1 vs N worker loops using a deterministic mock transport.
- **Rationale**:
  - Existing two tools are pure I/O against Open-Meteo; without concurrent fan-out and summary computation, there is no observable workload for Quansight Labs' event-loop-per-thread pattern.
  - Bounding batch size (`max_length=50`) prevents resource exhaustion / DoS against Open-Meteo and local memory.
  - Putting the benchmark behind an opt-in offline script keeps unit tests deterministic and fast while letting developers measure multi-core scaling on `python3.14t`.
- **Alternatives considered**:
  - *Wrap existing two tools only*: Little observable benefit from multiple event loops on single sequential `stdio` calls.
  - *Benchmark harness only (no batch tool)*: Leaves no MCP-accessible way to exercise concurrent per-thread execution end-to-end.

### R-003: Runtime Behavior on GIL-Enabled Builds (`FR-009`)

- **Decision**: Upgrade the project interpreter with `uv` (`uv python install 3.14t` and pin `.python-version` to `3.14t`), declare `requires-python = ">=3.14"` in `pyproject.toml`, and **strictly require** a free-threaded Python `3.14t+` runtime (`sys._is_gil_enabled() is False`). At server startup (after importing all dependencies, so C-extension GIL re-enablement is caught), verify free-threaded execution via `assert_free_threaded()`; if the GIL is enabled (or `sys._is_gil_enabled` is absent), log a concise structured error to `stderr` and exit non-zero instead of silently falling back to GIL-enabled mode.
- **Rationale**:
  - Directly honors the user's updated `FR-009` (`[update the python with uv] python3.14t+ strictly`).
  - Strictly satisfies Constitution Principle II's `>=3.12` floor (`3.14 >= 3.12`).
  - Post-import verification catches any binary extension that lacks free-threaded support and silently re-enables the GIL with a `RuntimeWarning`.
  - Keeping the GIL check behind an injectable predicate allows offline tests to verify both the free-threaded startup path and the fail-fast rejection path deterministically.
- **Alternatives considered**:
  - *Graceful fallback to GIL-enabled Python `>=3.12`*: Rejected by updated `FR-009`; hides misconfigured environments where the GIL is unexpectedly active.
  - *Import-time GIL check before loading dependencies*: Misses the case where importing a non-free-threaded C extension re-enables the GIL at runtime.

### R-004: Free-Threaded `asyncio` Pattern (Quansight Labs)

- **Decision**: Implement a dedicated `LoopPool` (`workers: int`, bounded to `1..min(cpu_count, 16)`) where each worker thread:
  1. Creates and owns a single private `asyncio` event loop (`asyncio.new_event_loop()` / `loop.run_until_complete(...)` or `asyncio.Runner()`).
  2. Creates and owns a single private `httpx.AsyncClient` bound to that loop (never shared across threads or loops).
  3. Receives immutable typed request objects via a thread-safe dispatch mechanism (`asyncio.run_coroutine_threadsafe` onto the target worker loop) and returns immutable Pydantic/dataclass results back through `concurrent.futures.Future` wrapped with `asyncio.wrap_future` for the caller loop.
  4. On shutdown, cancels pending tasks cleanly with a bounded grace timeout, closes the thread's `httpx.AsyncClient`, stops and closes the event loop, and joins the worker thread.
- **Rationale**:
  - Mirrors Quansight Labs' *"Scaling asyncio on Free-Threaded Python"* design (Python 3.14+ per-thread task linked lists, thread-local current-task storage, reduced lock contention by keeping one event loop per thread with no cross-thread loop mutation).
  - Avoids sharing `httpx.AsyncClient` connection pools or mutable state across threads.
  - Preserves graceful shutdown and cancellation hygiene required by Constitution Principle III.
- **Alternatives considered**:
  - *Single shared event loop + `ThreadPoolExecutor` for CPU work*: Does not use the event-loop-per-thread architecture requested in the feature prompt.
  - *`multiprocessing` / `ProcessPoolExecutor`*: Higher memory and IPC overhead; unnecessary when targeting free-threaded Python.

### R-005: Dependency & Free-Threaded Wheel Compatibility

- **Decision**: Retain minimal runtime dependencies: `httpx>=0.28.1` and `mcp[cli]>=1.4.1` (which brings `pydantic`). Dev dependencies (require explicit user approval per Constitution supply-chain rules before installation): `ruff`, `mypy`, `pytest`, `pytest-cov`, `pip-audit`. Do not add `uvloop`, `aiohttp`, or standalone `fastmcp`.
- **Rationale**:
  - Both `pydantic-core` and `cryptography` publish `cp314t` wheels on PyPI (verified via research for Python 3.14 free-threaded / PEP 779). However, **macOS x86_64** `cp314t` wheel availability MUST be verified empirically during implementation (`uv sync --python 3.14t`) because Intel macOS wheels sometimes lag behind arm64/Linux wheels.
  - Keeping runtime deps strictly to `httpx` and `mcp[cli]` minimizes supply-chain surface and avoids duplicating the existing course dependency set.
  - Note: Any native extension not declaring free-threaded safety triggers CPython to re-enable the GIL with a `RuntimeWarning`; startup enforces post-import `sys._is_gil_enabled() is False` so accidental GIL re-enablement fails fast with a clear diagnostic.
- **Alternatives considered**:
  - *Switch to standalone `fastmcp` package*: Unnecessary new dependency; the official `mcp` SDK already includes `mcp.server.fastmcp.FastMCP`.
  - *Add `uvloop`*: Adds an extra C extension risk on macOS x86_64 free-threaded Python without being required for the standard-library `asyncio` Quansight Labs pattern.

### R-006: `httpx` Safety, Validation & Error Handling

- **Decision**:
  - Fixed allowlisted base URL constant: `https://api.open-meteo.com/v1/forecast` (no user-provided URLs or hosts → eliminates SSRF by construction).
  - Structured query params passed via `params={...}` (never f-string URL interpolation).
  - Explicit `httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=5.0)` and `follow_redirects=False` (prevent unexpected redirect hops).
  - Enforce `Content-Type` starts with `application/json` and stream-read response bytes up to a hard cap (e.g., `MAX_RESPONSE_BYTES = 1_048_576`, 1 MiB) before `json.loads` / Pydantic validation.
  - Catch narrow exceptions only (`httpx.TimeoutException`, `httpx.HTTPStatusError`, `httpx.RequestError`, `ValueError`, `ValidationError`) and translate to explicit typed domain errors (`WeatherServiceError` with sanitized public message and machine-readable code). Never return `None` on `except Exception` and never include stack traces, raw headers, or full upstream payloads in MCP responses.
  - Validate coordinates with Pydantic (`latitude`: finite float in `[-90.0, 90.0]`; `longitude`: finite float in `[-180.0, 180.0]`).
- **Rationale**: Directly satisfies Constitution Principles II, III, and V.
- **Alternatives considered**:
  - *Keep `response.raise_for_status()` + `except Exception: return None`*: Violates Constitution Principle II and hides failure causes.
  - *Allow custom base URL env var*: Unnecessary surface; if added later for testing, prefer injecting `httpx.AsyncBaseTransport` (`MockTransport`) instead of overriding URLs.

### R-007: Logging & `stdio` Protocol Hygiene

- **Decision**: Configure standard-library `logging` writing structured JSON lines (or key-value formatted lines) exclusively to `sys.stderr`, with a filter/redaction helper ensuring no secrets or full payloads are logged. Prohibit `print()` calls in production modules (enforced via Ruff `T20` rule).
- **Rationale**: On MCP `stdio` transport, `stdout` carries JSON-RPC frames; any stray output corrupts the protocol stream (Constitution Principle III).
- **Alternatives considered**:
  - *Add `structlog`*: Extra runtime dependency unnecessary for a small MCP server.

### R-008: Package Layout & Testing Strategy

- **Decision**: Migrate `mcp-server-examples/open-meteo-weather/` in place to a `src/` layout (`src/open-meteo-weather/`, mapped to importable package `open_meteo_weather` in `pyproject.toml` because hyphens are invalid Python identifiers) with a console script entry point (`open-meteo-weather`) and updated run instructions in `README.md`. Configure `tests/unit/`, `tests/contract/`, and `tests/integration/` using `pytest`, `httpx.MockTransport`, `Protocol`-based client fakes, and `anyio`/`asyncio` offline tests.
- **Rationale**: Meets Constitution Principles II and IV (`src/` layout, `uv.lock`, `ruff`, `mypy --strict` / full typing, offline deterministic tests with `--cov`).
- **Alternatives considered**:
  - *Create a separate sibling directory*: Duplicates the example and leaves the original non-compliant server without clear migration path (spec assumes migrating `mcp-server-examples/open-meteo-weather` in place).
