"""CLI entrypoint for the Open-Meteo Weather MCP server."""

import argparse
import os
import sys
from collections.abc import Sequence

from open_meteo_weather.errors import WeatherServiceError, ErrorCode
from open_meteo_weather.logging_config import configure_logging
from open_meteo_weather.runtime import TransportMode, assert_free_threaded
from open_meteo_weather.server import create_server

MAX_WORKERS = 16


def _max_allowed_workers() -> int:
    return max(1, min(os.cpu_count() or 1, MAX_WORKERS))


def _default_workers() -> int:
    return max(1, min(os.cpu_count() or 1, 4))


def _parse_port(raw: str) -> int:
    value = int(raw)
    if not 1024 <= value <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1024 and 65535")
    return value


def _parse_workers(raw: str) -> int:
    value = int(raw)
    upper = _max_allowed_workers()
    if not 1 <= value <= upper:
        raise argparse.ArgumentTypeError(f"workers must be between 1 and {upper}")
    return value


def build_parser() -> argparse.ArgumentParser:
    """Build argument parser for CLI invocation."""
    parser = argparse.ArgumentParser(
        prog="open-meteo-weather",
        description="Run the Open-Meteo Weather MCP server on free-threaded Python 3.14t+.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default="stdio",
        help="MCP transport mode (default: stdio).",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for streamable-http transport (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=_parse_port,
        default=8000,
        help="Bind port for streamable-http transport (1024-65535, default: 8000).",
    )
    parser.add_argument(
        "--workers",
        type=_parse_workers,
        default=_default_workers(),
        help="Number of per-thread asyncio event loop workers.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Validate free-threaded runtime and start the MCP server."""
    logger = configure_logging()
    args = build_parser().parse_args(argv)
    transport: TransportMode = args.transport
    try:
        # Enforce free-threaded runtime strictly after importing all dependencies.
        assert_free_threaded()
    except WeatherServiceError as err:
        logger.error(
            err.public_error.message,
            extra={"code": str(err.public_error.code)},
        )
        sys.stderr.write(f"{err.public_error.code}: {err.public_error.message}\n")
        return 1

    server = create_server(
        worker_count=args.workers,
        transport=transport,
    )
    if transport == "streamable-http":
        server.run(transport="streamable-http", host=args.host, port=args.port)
    else:
        server.run(transport="stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
