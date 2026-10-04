from __future__ import annotations

import asyncio
import threading
from typing import Any, Coroutine, Optional, TypeVar

T = TypeVar("T")


class BackgroundRunner:
    """Manages a persistent asyncio event loop running in a daemon thread.

    Provides safe synchronous dispatch of coroutines via run_coroutine_threadsafe.
    """

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._started = threading.Event()
        self._closed = False
        self._lock = threading.Lock()

        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name="anicli-background-runner",
        )
        self._thread.start()
        self._started.wait()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._started.set()
        try:
            self._loop.run_forever()
        finally:
            pass

    @property
    def is_running(self) -> bool:
        """Return True if background loop is active and running."""
        return not self._closed and self._loop.is_running()

    @property
    def is_closed(self) -> bool:
        """Return True if runner has been closed."""
        return self._closed

    def run(self, coro: Coroutine[Any, Any, T], timeout: Optional[float] = None) -> T:
        """Execute a coroutine on the background event loop and wait for result."""
        with self._lock:
            if self._closed or not self._loop.is_running():
                if hasattr(coro, "close"):
                    coro.close()
                raise RuntimeError("BackgroundRunner is closed or event loop is not running")

            future = asyncio.run_coroutine_threadsafe(coro, self._loop)

        return future.result(timeout=timeout)

    def close(self, timeout: Optional[float] = 5.0) -> None:
        """Cleanly cancel pending tasks and stop/close event loop and thread."""
        with self._lock:
            if self._closed:
                return
            self._closed = True

            if self._loop.is_running():
                try:
                    async def _cancel_pending_tasks() -> None:
                        current = asyncio.current_task()
                        tasks = [t for t in asyncio.all_tasks(self._loop) if t is not current]
                        for task in tasks:
                            task.cancel()
                        if tasks:
                            await asyncio.gather(*tasks, return_exceptions=True)

                    cancel_fut = asyncio.run_coroutine_threadsafe(_cancel_pending_tasks(), self._loop)
                    cancel_fut.result(timeout=timeout)
                except Exception:
                    pass

                self._loop.call_soon_threadsafe(self._loop.stop)
                self._thread.join(timeout=timeout)

            if not self._loop.is_closed():
                try:
                    self._loop.close()
                except Exception:
                    pass

    def __enter__(self) -> BackgroundRunner:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()


_shared_runner: Optional[BackgroundRunner] = None
_shared_lock = threading.Lock()


def get_shared_runner() -> BackgroundRunner:
    """Return a process-wide shared BackgroundRunner instance, creating it if needed."""
    global _shared_runner
    with _shared_lock:
        if _shared_runner is None or _shared_runner.is_closed or not _shared_runner.is_running:
            _shared_runner = BackgroundRunner()
        return _shared_runner


__all__ = ["BackgroundRunner", "get_shared_runner"]
