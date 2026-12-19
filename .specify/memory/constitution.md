<!--
Sync Impact Report
- Version change: (template placeholder) -> 1.0.0
- Ratified: 2026-12-19 | Last Amended: 2026-12-19
- Bump rationale: Initial ratification replacing the unfilled Spec Kit constitution template
  with project governance, Python best practices, MCP protocol hygiene, and security standards.
- Modified / populated principles:
  - [PRINCIPLE_1_NAME] -> I. Spec-First Execution & Diff Hygiene
  - [PRINCIPLE_2_NAME] -> II. Python Baseline, Project Layout & Type Integrity
  - [PRINCIPLE_3_NAME] -> III. Async Correctness, I/O Safety & MCP Protocol Hygiene
  - [PRINCIPLE_4_NAME] -> IV. Testing Discipline & Determinism (NON-NEGOTIABLE)
  - [PRINCIPLE_5_NAME] -> V. Security & Untrusted Input Boundaries (NON-NEGOTIABLE)
- Added sections:
  - Security, Privacy & Supply-Chain Constraints
  - Development Workflow & Verification Gates
- Removed sections:
  - Template placeholder comments only (no governance sections removed)
- Source inputs reconciled:
  - .todo/constituion.md (left unmodified per constitution scope guard)
  - Repository Python MCP examples (mcp-server-examples/open-meteo-weather, text-assist)
- Follow-up TODOs / deferred items:
  - Existing legacy examples (e.g., open-meteo-weather, text-assist) currently declare
    requires-python = ">=3.10" with flat server.py layouts and are grandfathered until
    modified or migrated under a dedicated feature spec.
  - No AGENTS.md exists at repository root yet; create one separately if agent-local
    tool flags are needed.
  - Remove this temporary HTML Sync Impact Report comment before committing if desired.
-->

# MCP Agentic AI Constitution

## Core Principles

### I. Spec-First Execution & Diff Hygiene

- Feature and refactor work MUST follow the order: `spec` -> `plan` -> `tasks` ->
  `implementation`. Each transition MUST be gated on human review, and tasks MUST remain
  independently testable.
- Contributors MUST read neighboring code, schemas, `pyproject.toml`, and tests before editing.
- Diffs MUST be strictly scoped to the approved task; drive-by refactors, unrelated renames,
  and formatting churn outside touched files are forbidden.
- Bug fixes MUST start with a failing regression test before changing production code. Tests
  MUST NOT be weakened, skipped, or deleted to achieve a passing run.
- Verification reports MUST list the exact commands executed and their pass/fail results;
  unverified claims such as "should work" are prohibited.

Rationale: Spec-driven, narrowly scoped changes keep agent-assisted and human development
auditable, reviewable, and easy to revert.

### II. Python Baseline, Project Layout & Type Integrity

- New Python packages and refactored MCP servers MUST target Python `>=3.12`, use a `src/`
  package layout, and keep runtime dependencies minimal. Untouched legacy example servers
  (e.g., existing `>=3.10` flat `server.py` examples) are exempt until explicitly modified or
  migrated.
- Environments MUST be managed with `uv` and a committed `uv.lock`. Library APIs MUST be
  verified against the active `.venv` rather than assumed from memory.
- All public functions, class methods, MCP tool handlers, and module boundaries MUST have
  complete type annotations. `Any` is prohibited unless justified with an inline comment
  explaining why a stricter type, `Protocol`, `TypedDict`, or Pydantic model cannot be used.
- Blanket suppressions (`# noqa`, `# type: ignore`, `pytest.skip`, `except Exception: pass`)
  and silent broad exception swallowing (e.g., returning `None` on `except Exception`) are
  prohibited. Code MUST catch specific exception types, preserve context via `raise ... from
  err` when re-raising, and surface explicit error states.
- Code MUST adhere to PEP 8 and provide concise, accurate docstrings on public APIs and MCP
  tools (whose docstrings and annotations form the tool schema exposed to models).

Rationale: Modern Python typing and disciplined error handling catch defects statically and
prevent silent failures in agentic tool pipelines.

### III. Async Correctness, I/O Safety & MCP Protocol Hygiene

- `async def` handlers MUST remain non-blocking. Blocking file I/O, `time.sleep`, synchronous
  HTTP clients, and CPU-heavy work MUST NOT run directly on the event loop; offload blocking
  operations or use async equivalents.
- HTTP and I/O clients (such as `httpx.AsyncClient`) MUST be managed with explicit context
  managers or server lifespans, configured with explicit connect/read/write timeouts, and
  closed cleanly on shutdown. Shared clients SHOULD be reused across requests to avoid socket
  exhaustion.
- Outbound URLs MUST be constructed with structured query parameters (e.g., `params={...}`),
  never via f-string interpolation of untrusted arguments.
- MCP servers using `stdio` transport MUST NOT write logs, banners, or debug prints to
  `stdout`. Structured logs (with secrets and PII redacted) MUST go to `stderr` only.
- External responses MUST be checked for status, expected content type, bounded size, and
  required schema fields before returning structured or formatted tool output.

Rationale: MCP servers are long-running protocol adapters; corrupting `stdout`, blocking the
event loop, or leaking connections breaks host integrations and reliability.

### IV. Testing Discipline & Determinism (NON-NEGOTIABLE)

- Unit tests MUST be offline and deterministic: no live network access, no dependence on the
  system clock or local timezone, and no reliance on host-specific paths or global state.
- External boundaries MUST be isolated behind `typing.Protocol` interfaces or injectable
  transports (e.g., `httpx.MockTransport`), and filesystem tests MUST use `tmp_path`.
- Every MCP tool, input validation rule, error path, timeout, malformed-response path, and
  authorization/permission failure MUST have automated test coverage.
- Contract or integration tests MUST verify MCP tool schemas, return structures, and
  inter-service boundaries whenever tool signatures or shared schemas change.

Rationale: Deterministic tests provide fast, trustworthy regression signals and prevent flaky
CI runs or accidental external API calls.

### V. Security & Untrusted Input Boundaries (NON-NEGOTIABLE)

- All external data—MCP tool arguments, repository files, issues, web pages, upstream API
  responses, and tool outputs—MUST be treated as untrusted input. Returned tool output MUST
  preserve clear data boundaries to reduce indirect prompt injection risk.
- All external inputs MUST be validated at the boundary for type, format, length, allowlisted
  values, and domain bounds (e.g., latitude in `[-90, 90]`, longitude in `[-180, 180]`) before
  any processing or outbound call.
- Least privilege MUST be enforced: explicit human approval is required for shell execution,
  outbound network access, package installation, secret access, and destructive deletions.
- Secrets, API keys, tokens, and credentials MUST NOT appear in source code, tests, fixtures,
  logs, error messages, or MCP tool responses.
- Dangerous execution and deserialization primitives are banned: `eval`, `exec`, `compile` on
  untrusted input, `pickle.load`/`loads`, unsafe `yaml.load` (use `SafeLoader`),
  `subprocess(..., shell=True)`, and string-interpolated SQL or shell commands.
- Filesystem tools MUST resolve paths with `Path.resolve()` and verify containment within an
  explicitly allowed root directory to prevent path traversal and symlink escapes.
- Outbound HTTP requests accepting user- or model-influenced URLs or hosts MUST enforce SSRF
  defenses: scheme/host allowlists, blocking private/loopback/link-local/metadata IP ranges
  unless explicitly allowlisted, safe redirect handling, and response size caps.
- Queries against databases or external search services MUST use parameterized APIs and
  bounded pagination/timeouts.

Rationale: MCP servers bridge LLM reasoning directly to local tools and external APIs, making
unvalidated input, secret leakage, and dynamic execution high-severity security risks.

## Security, Privacy & Supply-Chain Constraints

- **Dependency Approval**: Adding or upgrading runtime or dev dependencies MUST receive
  explicit approval and PyPI verification (package name, maintainer, release history, license).
  Prefer the Python standard library when it meets the requirement safely.
- **Lockfiles & Integrity**: Dependencies MUST be locked in committed `uv.lock` files. CI or
  pre-commit SHOULD verify lockfile consistency alongside vulnerability scanning.
- **Automated Scans**: Projects MUST run secret scanning, dependency vulnerability scanning
  (e.g., `pip-audit` or equivalent SCA), and license checks in CI or pre-commit before release.
- **Safe Error Exposure**: Errors returned from MCP tools MUST be concise and sanitized for
  LLM and user consumption—never expose stack traces, internal filesystem paths, raw request
  headers, tokens, or unredacted upstream payloads.
- **Protected Paths**: Changes under `migrations/`, `.github/workflows/`, `deploy/`, and
  `.specify/memory/constitution.md` require explicit human approval gates.
- **Privacy & Spec Records**: Feature specs for functionality touching user data, credentials,
  or external APIs MUST record data classification, retention rules, and auth/error test cases.
- **Multi-Language Note**: While Python governance is primary in this constitution, changes to
  TypeScript MCP examples or templates MUST uphold equivalent strict typing, lockfile pinning,
  input validation, and security boundary guarantees.

## Development Workflow & Verification Gates

All new or modified Python packages MUST pass the following verification gates locally and in
CI before merge (run within the target package directory when the repo holds multiple packages):

1. `uv run ruff format --check .`
2. `uv run ruff check .`
3. `uv run mypy src tests` (use the package's explicit module path only for grandfathered
   flat-layout examples)
4. `uv run pytest --cov`
5. Secret scan, dependency/license audit, and `uv run pip-audit` (or equivalent SCA gate)

Additional workflow expectations:

- Code reviews and PRs MUST verify compliance with Core Principles I–V, especially boundary
  validation, narrow error handling, no unexplained suppressions, no leaked secrets, and
  offline deterministic tests.
- Added complexity, new dependencies, or deviations from this constitution MUST be justified
  explicitly in the feature plan or PR description.

## Governance

- **Precedence**: Local tool-configuration files (`AGENTS.md` when present, and package-level
  `pyproject.toml`) override this constitution only on local tool flags and formatting options.
  They MUST NOT weaken non-negotiable security, testing, type-integrity, or supply-chain rules.
- **Conflict Resolution**: When a specification, implementation, and security policy disagree,
  the stricter gate MUST be enforced until the conflict is resolved explicitly.
- **Amendment Procedure**: Amendments require an explicit ADR, issue reference, or documented
  rationale in git commit history—silent drift is prohibited. Every amendment MUST increment
  the version and update `Last Amended` (`YYYY-MM-DD`).
- **Versioning Policy**: This constitution uses semantic versioning (`MAJOR.MINOR.PATCH`):
  - **MAJOR**: Backward-incompatible governance or principle removals/redefinitions.
  - **MINOR**: New principles/sections added or materially expanded guidance.
  - **PATCH**: Clarifications, wording improvements, typo fixes, or non-semantic refinements.
- **Compliance Review**: Feature specs, implementation plans, task lists, and PR reviews MUST
  include a constitution compliance check. Violations MUST be resolved or explicitly waived
  with documented rationale and expiration.

**Version**: 1.0.0 | **Ratified**: 2026-12-19 | **Last Amended**: 2026-12-19
