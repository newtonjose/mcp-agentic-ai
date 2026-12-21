"""Event-loop-per-thread worker pool tailored for free-threaded Python asyncio."""

import asyncio
import logging
import threading
from collections.abc import Callable, Coroutine
from concurrent.futures import Future
from enum import StrEnum
from typing import TypeVar

from open_meteo_weather.client import WeatherClient
from open_meteo_weather.errors import ErrorCode, WeatherServiceError
from open_meteo_weather.models import Coordinates, CurrentWeather, ForecastResponse

logger = logging.getLogger("open_meteo_weather.loop_pool")

T = TypeVar("T")
ClientFactory = Callable[[], WeatherClient]


class WorkerState(StrEnum):
    """Lifecycle states of a LoopWorker matching data-model.md."""

    CREATED = "CREATED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


class LoopWorker:
    """Thread-owned worker hosting one asyncio event loop and one WeatherClient."""

    def __init__(self, worker_id: int, client_factory: ClientFactory) -> None:
        self.worker_id = worker_id
        self._client_factory = client_factory
        self._state = WorkerState.CREATED
        self._state_lock = threading.Lock()
        self._ready = threading.Event()
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: WeatherClient | None = None
        self._thread: threading.Thread | None = None
        self._startup_error: BaseException | None = None

    @property
    def state(self) -> WorkerState:
        """Return current worker lifecycle state."""
        with self._state_lock:
            return self._state

    def _set_state(self, state: WorkerState) -> None:
        with self._state_lock:
            self._state = state

    def start(self, timeout: float = 10.0) -> None:
        """Start the dedicated worker thread and wait until loop/client are ready."""
        with self._state_lock:
            if self._state != WorkerState.CREATED:
                raise WeatherServiceError(
                    ErrorCode.POOL_SHUTDOWN,
                    f"Worker {self.worker_id} cannot start from state {self._state}.",
                )
            self._state = WorkerState.STARTING

        thread = threading.Thread(
            target=self._run_thread,
            name=f"weather-loop-{self.worker_id}",
            daemon=False,
        )
        self._thread = thread
        thread.start()
        if not self._ready.wait(timeout=timeout):
            self._set_state(WorkerState.FAILED)
            raise WeatherServiceError(
                ErrorCode.POOL_SHUTDOWN,
                f"Worker {self.worker_id} timed out during startup.",
            )
        if self._startup_error is not None:
            raise WeatherServiceError(
                ErrorCode.POOL_SHUTDOWN,
                f"Worker {self.worker_id} failed during startup.",
            ) from self._startup_error

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            loop.run_until_complete(self._worker_main())
        except (OSError, RuntimeError, ValueError, WeatherServiceError) as err:
            self._startup_error = err
            self._set_state(WorkerState.FAILED)
            logger.error(
                "worker_failed",
                extra={"worker_id": self.worker_id, "error_type": type(err).__name__},
            )
        finally:
            self._ready.set()
            try:
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            finally:
                loop.close()
                asyncio.set_event_loop(None)
                if self.state != WorkerState.FAILED:
                    self._set_state(WorkerState.STOPPED)

    async def _worker_main(self) -> None:
        stop_event = asyncio.Event()
        self._stop_event = stop_event
        self._client = self._client_factory()
        self._set_state(WorkerState.RUNNING)
        self._ready.set()
        try:
            await stop_event.wait()
        finally:
            self._set_state(WorkerState.STOPPING)
            await self._cancel_active_tasks()
            if self._client is not None:
                await self._client.aclose()
                self._client = None

    async def _cancel_active_tasks(self) -> None:
        current = asyncio.current_task()
        others = [t for t in asyncio.all_tasks() if t is not current and not t.done()]
        for task in others:
            task.cancel()
        if others:
            await asyncio.wait(others, timeout=5.0)

    def submit(
        self,
        coro_factory: Callable[[WeatherClient], Coroutine[object, object, T]],
    ) -> Future[T]:
        """Submit a coroutine bound to this worker's private loop and WeatherClient."""
        with self._state_lock:
            state = self._state
            loop = self._loop
            client = self._client
        if state != WorkerState.RUNNING or loop is None or client is None or loop.is_closed():
            raise WeatherServiceError(
                ErrorCode.POOL_SHUTDOWN,
                "Worker pool is not running.",
            )
        try:
            return asyncio.run_coroutine_threadsafe(coro_factory(client), loop)
        except RuntimeError as err:
            raise WeatherServiceError(
                ErrorCode.POOL_SHUTDOWN,
                "Worker event loop is closing.",
            ) from err

    def stop(self, timeout: float = 10.0) -> None:
        """Signal shutdown, close client/loop, and join the worker thread."""
        with self._state_lock:
            if self._state in (WorkerState.STOPPED, WorkerState.CREATED):
                self._state = WorkerState.STOPPED
                return
            self._state = WorkerState.STOPPING
            loop = self._loop
            stop_event = self._stop_event
            thread = self._thread

        if loop is not None and stop_event is not None and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(stop_event.set)
            except RuntimeError:
                logger.debug("worker_loop_already_closed", extra={"worker_id": self.worker_id})
        if thread is not None:
            thread.join(timeout=timeout)


class LoopPool:
    """Thread-safe round-robin pool of isolated per-thread asyncio event loops."""

    def __init__(self, workers: int, client_factory: ClientFactory) -> None:
        if workers < 1:
            raise WeatherServiceError(
                ErrorCode.INVALID_INPUT,
                "Worker count must be at least 1.",
            )
        self._workers = tuple(LoopWorker(i, client_factory) for i in range(workers))
        self._dispatch_lock = threading.Lock()
        self._next_index = 0
        self._started = False

    @property
    def workers(self) -> tuple[LoopWorker, ...]:
        """Expose worker tuple for read-only lifecycle inspection."""
        return self._workers

    @property
    def worker_count(self) -> int:
        """Number of configured LoopWorker threads."""
        return len(self._workers)

    async def start(self) -> None:
        """Start all worker threads without blocking the caller event loop."""
        if self._started:
            return
        started: list[LoopWorker] = []
        try:
            for worker in self._workers:
                await asyncio.to_thread(worker.start)
                started.append(worker)
        except Exception:
            for worker in started:
                await asyncio.to_thread(worker.stop)
            raise
        self._started = True

    def _pick_worker(self) -> LoopWorker:
        with self._dispatch_lock:
            worker = self._workers[self._next_index]
            self._next_index = (self._next_index + 1) % len(self._workers)
            return worker

    async def _run_on_worker(
        self,
        coro_factory: Callable[[WeatherClient], Coroutine[object, object, T]],
    ) -> T:
        if not self._started:
            raise WeatherServiceError(
                ErrorCode.POOL_SHUTDOWN,
                "LoopPool has not been started.",
            )
        worker = self._pick_worker()
        concurrent_future = worker.submit(coro_factory)
        wrapped = asyncio.wrap_future(concurrent_future)
        try:
            return await wrapped
        except asyncio.CancelledError:
            concurrent_future.cancel()
            raise

    async def fetch_current(self, coords: Coordinates) -> CurrentWeather:
        """Dispatch current-weather fetch to the next isolated worker loop."""
        return await self._run_on_worker(lambda client: client.fetch_current(coords))

    async def fetch_forecast(self, coords: Coordinates, forecast_days: int) -> ForecastResponse:
        """Dispatch forecast fetch to the next isolated worker loop."""
        return await self._run_on_worker(
            lambda client: client.fetch_forecast(coords, forecast_days)
        )

    async def stop(self) -> None:
        """Stop all worker threads and wait for clean resource release."""
        self._started = False
        for worker in self._workers:
            await asyncio.to_thread(worker.stop)

    async def aclose(self) -> None:
        """Alias satisfying the WeatherClient Protocol."""
        await self.stop()
