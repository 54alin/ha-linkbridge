"""Dedicated executors for blocking HiLink SDK calls.

The Huawei SDK serialises most operations behind a single native mutex. It can
hold that mutex for a long time while batch-binding devices. Calling the SDK
from the Home Assistant event loop would therefore freeze the whole instance,
and calling it from an SDK callback thread can deadlock on the same non-
recursive mutex.

All blocking calls are submitted to one dedicated worker thread (FIFO, so
ordering is preserved). Callback bodies that need to call back into the SDK use
a second worker so a slow callback cannot block device registration.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
from collections.abc import Callable
from typing import Any

_LOGGER = logging.getLogger(__name__)

_QUEUE_WARN_THRESHOLD = 8


class NativeExecutor:
    """Serialise blocking native SDK calls outside the event loop."""

    def __init__(self, prefix: str = "ha-linkbridge") -> None:
        self._sdk = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix=f"{prefix}-sdk"
        )
        self._callback = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix=f"{prefix}-cb"
        )
        self._lock = threading.Lock()
        self._pending = 0
        self._warned = False
        self._closed = False

    def submit(self, func: Callable[..., Any], *args: Any) -> concurrent.futures.Future[Any] | None:
        """Queue a blocking SDK call and return immediately."""
        return self._submit(self._sdk, func, *args)

    def submit_callback(
        self, func: Callable[..., Any], *args: Any
    ) -> concurrent.futures.Future[Any] | None:
        """Queue a callback body that may need the SDK mutex."""
        return self._submit(self._callback, func, *args)

    def _submit(
        self,
        pool: concurrent.futures.ThreadPoolExecutor,
        func: Callable[..., Any],
        *args: Any,
    ) -> concurrent.futures.Future[Any] | None:
        if self._closed:
            _LOGGER.debug("Ignoring native call after executor shutdown")
            return None

        with self._lock:
            self._pending += 1
            if self._pending >= _QUEUE_WARN_THRESHOLD and not self._warned:
                self._warned = True
                _LOGGER.warning(
                    "SDK call queue reached %s items; the native library is holding "
                    "its internal lock for a long time",
                    self._pending,
                )

        future = pool.submit(func, *args)
        future.add_done_callback(self._done)
        return future

    def _done(self, future: concurrent.futures.Future[Any]) -> None:
        with self._lock:
            self._pending = max(0, self._pending - 1)
            if self._pending == 0:
                self._warned = False
        try:
            future.result()
        except Exception:  # pragma: no cover - logging only
            _LOGGER.exception("Native SDK call failed")

    def drain(self, timeout: float = 30.0) -> bool:
        """Wait until already queued SDK calls have finished."""
        if self._closed:
            return True
        try:
            self._sdk.submit(lambda: None).result(timeout=timeout)
            return True
        except concurrent.futures.TimeoutError:
            _LOGGER.warning("Timed out after %s seconds waiting for SDK calls", timeout)
            return False
        except Exception:  # pragma: no cover - logging only
            _LOGGER.exception("Error while draining SDK call queue")
            return False

    def shutdown(self, wait: bool = False) -> None:
        """Stop accepting work and shut down both workers."""
        if self._closed:
            return
        self._closed = True
        self._sdk.shutdown(wait=wait, cancel_futures=True)
        self._callback.shutdown(wait=wait, cancel_futures=True)
