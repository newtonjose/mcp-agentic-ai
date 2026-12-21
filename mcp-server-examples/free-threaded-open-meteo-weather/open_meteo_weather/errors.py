"""Typed error codes, sanitized public error models, and service exceptions."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ErrorCode(StrEnum):
    """Machine-readable error codes safe for MCP client exposure."""

    INVALID_INPUT = "INVALID_INPUT"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    UPSTREAM_HTTP_ERROR = "UPSTREAM_HTTP_ERROR"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    PAYLOAD_TOO_LARGE = "PAYLOAD_TOO_LARGE"
    INVALID_CONTENT_TYPE = "INVALID_CONTENT_TYPE"
    INVALID_UPSTREAM_SCHEMA = "INVALID_UPSTREAM_SCHEMA"
    POOL_SHUTDOWN = "POOL_SHUTDOWN"
    UNSUPPORTED_RUNTIME = "UNSUPPORTED_RUNTIME"


class PublicError(BaseModel):
    """Sanitized error payload safe for LLM and MCP client consumption."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: ErrorCode
    message: str = Field(min_length=1, max_length=240)


class WeatherServiceError(Exception):
    """Domain exception carrying a sanitized PublicError payload."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        sanitized = message.strip().replace("\n", " ")[:240] or code.value
        self.public_error = PublicError(code=code, message=sanitized)
        super().__init__(f"{self.public_error.code}: {self.public_error.message}")
