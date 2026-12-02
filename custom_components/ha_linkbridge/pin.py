"""Thread-safe pairing PIN generation for HA LinkBridge."""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Callable

from .const import PIN_LENGTH, PIN_TTL_SECONDS


class PinManager:
    """Generate and validate the short-lived Huawei pairing PIN.

    The SDK calls the PIN callback from its own thread, while Home Assistant
    reads the same value from the event loop, so every access is guarded by a
    lock. PINs are never persisted on disk.
    """

    def __init__(
        self,
        ttl: int = PIN_TTL_SECONDS,
        clock: Callable[[], float] = time.time,
        randbelow: Callable[[int], int] = secrets.randbelow,
    ) -> None:
        self._ttl = ttl
        self._clock = clock
        self._randbelow = randbelow
        self._lock = threading.Lock()
        self._pin: str | None = None
        self._expires_at: float = 0.0

    def generate(self) -> str:
        """Generate a new PIN and return it."""
        minimum = 10 ** (PIN_LENGTH - 1)
        maximum = 10**PIN_LENGTH
        pin = str(self._randbelow(maximum - minimum) + minimum)
        with self._lock:
            self._pin = pin
            self._expires_at = self._clock() + self._ttl
        return pin

    def current(self) -> str | None:
        """Return the current PIN, or None when missing or expired."""
        with self._lock:
            if self._pin is None:
                return None
            if self._clock() >= self._expires_at:
                self._pin = None
                self._expires_at = 0.0
                return None
            return self._pin

    def as_int(self) -> int:
        """Return the PIN as an integer for the SDK callback (0 when expired)."""
        pin = self.current()
        return int(pin) if pin else 0

    def remaining(self) -> int:
        """Return remaining validity in whole seconds."""
        with self._lock:
            if self._pin is None or self._clock() >= self._expires_at:
                return 0
            return max(0, int(self._expires_at - self._clock()))

    def expires_at(self) -> float:
        """Return the expiry timestamp, or 0 when no PIN is active."""
        with self._lock:
            if self._pin is None:
                return 0.0
            return self._expires_at

    def clear(self) -> None:
        """Invalidate the current PIN."""
        with self._lock:
            self._pin = None
            self._expires_at = 0.0

    @property
    def ttl(self) -> int:
        """Return the PIN lifetime in seconds."""
        return self._ttl
