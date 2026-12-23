"""Opt-in offline benchmark comparing 1 vs N per-thread asyncio event loops."""

import argparse
import asyncio
import sys
import time

import httpx
from open_meteo_weather.client import OpenMeteoClient
from open_meteo_weather.loop_pool import LoopPool
from open_meteo_weather.models import Coordinates
from open_meteo_weather.runtime import is_gil_enabled
from open_meteo_weather.service import WeatherService

_SAMPLE_RESPONSE = {
    "timezone": "UTC",
    "daily": {
        "time": ["2026-12-19", "2026-12-20", "2026-12-21"],
        "temperature_2m_max": [14.0, 15.5, 16.0],
        "temperature_2m_min": [6.0, 7.0, 8.0],
        "precipitation_sum": [0.0, 1.2, 0.4],
        "weathercode": [1, 2, 61],
    },
}


def _mock_handler(_request: httpx.Request) -> httpx.Response:
    """Deterministic mock Open-Meteo handler with zero live network access."""
    return httpx.Response(
        200,
        headers={"content-type": "application/json"},
        json=_SAMPLE_RESPONSE,
    )


def _cpu_digest(values: list[float], iterations: int = 2_000) -> float:
    """Synthetic pure-Python computation simulating per-location analytics."""
    acc = 0.0
    for i in range(iterations):
        acc += values[i % len(values)] * 0.0001
    return acc


async def _run_benchmark(workers: int, requests: int, cpu_iters: int) -> tuple[float, float]:
    transport = httpx.MockTransport(_mock_handler)
    pool = LoopPool(
        workers=workers,
        client_factory=lambda: OpenMeteoClient(transport=transport),
    )
    await pool.start()
    try:
        service = WeatherService(pool)
        coords = [
            Coordinates(latitude=-60.0 + (i % 120), longitude=-120.0 + (i % 240))
            for i in range(requests)
        ]
        start = time.perf_counter()

        async def work(coord: Coordinates) -> float:
            forecast = await service.get_forecast(coord.latitude, coord.longitude, 3)
            temps = [d.temperature_max_c - d.temperature_min_c for d in forecast.days]
            return await asyncio.to_thread(_cpu_digest, temps, cpu_iters)

        await asyncio.gather(*(work(c) for c in coords))
        elapsed = time.perf_counter() - start
        throughput = requests / elapsed if elapsed > 0 else 0.0
        return elapsed, throughput
    finally:
        await pool.stop()


def main() -> int:
    """Parse CLI flags, run offline benchmark, and emit summary line."""
    parser = argparse.ArgumentParser(description="Offline LoopPool benchmark")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--cpu-iters", type=int, default=2000)
    args = parser.parse_args()

    elapsed, throughput = asyncio.run(_run_benchmark(args.workers, args.requests, args.cpu_iters))
    sys.stdout.write(
        f"workers={args.workers} requests={args.requests} "
        f"gil_enabled={is_gil_enabled()} elapsed_s={elapsed:.4f} "
        f"req_per_s={throughput:.1f}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
