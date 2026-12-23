"""Structured stderr-only logging configuration with field redaction."""

import json
import logging
import sys
from datetime import UTC, datetime

_REDACTED_KEYS = frozenset({"authorization", "cookie", "token", "api_key", "secret", "password"})
_STANDARD_LOG_ATTRS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def _redact_value(key: str, value: object) -> object:
    """Redact sensitive values or overly long raw strings."""
    if key.lower() in _REDACTED_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return value[:240]
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    return str(value)[:240]


class _StructuredStderrFormatter(logging.Formatter):
    """Format log records as compact JSON lines safe for MCP stdio stderr."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage()[:240],
        }
        for key, value in record.__dict__.items():
            if key in _STANDARD_LOG_ATTRS or key.startswith("_"):
                continue
            payload[key] = _redact_value(key, value)
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure root package logger to write structured JSON strictly to stderr."""
    logger = logging.getLogger("open_meteo_weather")
    logger.setLevel(level)
    logger.propagate = False
    for existing in list(logger.handlers):
        logger.removeHandler(existing)
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(_StructuredStderrFormatter())
    logger.addHandler(handler)
    return logger
