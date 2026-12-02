"""Tests for the temporary pairing PIN."""

from __future__ import annotations

from custom_components.ha_linkbridge.pin import PinManager


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_pin_is_eight_digits_and_expires() -> None:
    clock = FakeClock()
    manager = PinManager(ttl=60, clock=clock, randbelow=lambda upper: upper - 1)

    pin = manager.generate()
    assert len(pin) == 8
    assert pin.isdigit()
    assert manager.current() == pin
    assert manager.as_int() == int(pin)
    assert manager.remaining() == 60

    clock.now += 61
    assert manager.current() is None
    assert manager.as_int() == 0
    assert manager.remaining() == 0
    assert manager.expires_at() == 0.0


def test_clear_invalidates_pin() -> None:
    manager = PinManager(ttl=60, clock=FakeClock(), randbelow=lambda upper: 0)
    pin = manager.generate()
    assert pin == "10000000"
    manager.clear()
    assert manager.current() is None


def test_generate_replaces_previous_pin() -> None:
    values = iter([1, 2, 3])
    clock = FakeClock()
    manager = PinManager(
        ttl=60,
        clock=clock,
        randbelow=lambda upper: next(values),
    )
    first = manager.generate()
    second = manager.generate()
    assert first != second
    assert manager.current() == second
    assert manager.remaining() == 60
