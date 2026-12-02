"""Tests for HiLink payload parsing and Home Assistant state mapping."""

from __future__ import annotations

import pytest
from custom_components.ha_linkbridge.mapping import (
    choose_hvac_mode,
    extract_power,
    payload_for_power,
    power_from_state,
)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"on": 1}, 1),
        ({"on": 0}, 0),
        ({"on": True}, 1),
        ({"on": False}, 0),
        ({"on": "1"}, 1),
        ({"on": "off"}, 0),
        ({"power": 1}, 1),
        ({"switch": {"on": 1}}, 1),
        ({"payload": '{"on": 1}'}, 1),
        ({"data": {"state": "on"}}, 1),
        ('{"on": 0}', 0),
        (1, 1),
        (0, 0),
        ("ON", 1),
        ("off", 0),
        (None, None),
        ({}, None),
        ({"brightness": 50}, None),
        ({'{"on": 1}': "ignored"}, None),
    ],
)
def test_extract_power(payload: object, expected: int | None) -> None:
    assert extract_power(payload) == expected


def test_extract_power_handles_malformed_json() -> None:
    assert extract_power('{"on":') is None
    assert extract_power(b"\xff\xfe") is None


@pytest.mark.parametrize(
    ("state", "domain", "expected"),
    [
        ("on", "switch", 1),
        ("off", "switch", 0),
        ("unavailable", "switch", None),
        ("unknown", "switch", None),
        ("on", "fan", 1),
        ("off", "fan", 0),
        ("cool", "climate", 1),
        ("heat_cool", "climate", 1),
        ("fan_only", "climate", 1),
        ("off", "climate", 0),
        ("unavailable", "climate", None),
        ("unknown", "climate", None),
        ("bogus", "switch", None),
    ],
)
def test_power_from_state(state: str, domain: str, expected: int | None) -> None:
    assert power_from_state(state, domain) == expected


def test_choose_hvac_mode_prefers_current_then_last() -> None:
    assert choose_hvac_mode("cool", ["off", "heat", "cool"], "heat") == "cool"
    assert choose_hvac_mode("off", ["off", "heat", "cool"], "heat") == "heat"
    assert choose_hvac_mode("off", ["off", "heat", "cool"], None) == "cool"


def test_choose_hvac_mode_falls_back_to_supported_order() -> None:
    assert choose_hvac_mode("off", ["off", "fan_only", "dry"], None) == "dry"
    assert choose_hvac_mode("off", ["off", "fan_only"], None) == "fan_only"
    assert choose_hvac_mode("off", ["off"], None) is None
    assert choose_hvac_mode("off", None, None) is None


def test_choose_hvac_mode_ignores_unsupported_history() -> None:
    assert choose_hvac_mode("off", ["off", "heat"], "cool") == "heat"


def test_payload_for_power() -> None:
    assert payload_for_power(1) == {"on": 1}
    assert payload_for_power(0) == {"on": 0}
    assert payload_for_power(False) == {"on": 0}
