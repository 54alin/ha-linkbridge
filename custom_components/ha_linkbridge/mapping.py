"""Pure value conversion helpers for HA LinkBridge."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Any

OFF_STATES = {"off", "0", "false", "closed", "idle", "standby"}
ON_STATES = {"on", "1", "true", "open", "running", "active"}
UNAVAILABLE_STATES = {"unavailable", "unknown", "none", ""}

_POWER_KEYS = ("on", "power", "switch", "value", "state")
_NESTED_KEYS = ("payload", "data", "params", "properties", "service", "switch", "cmd")


def _to_power(value: Any) -> int | None:
    """Convert a scalar to 0/1, returning None when it is not a power value."""
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return 1 if value != 0 else 0
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            return None
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ON_STATES:
            return 1
        if normalized in OFF_STATES:
            return 0
    return None


def extract_power(payload: Any) -> int | None:
    """Extract an on/off command from a HiLink action payload.

    The SDK normally sends ``{"on": 1}`` but older firmware and cloud
    translations occasionally wrap the payload. The parser therefore accepts
    JSON strings, nested dictionaries and scalar values, while never guessing
    when no power field is present.
    """
    return _extract_power(payload, depth=0)


def _extract_power(payload: Any, depth: int) -> int | None:
    if depth > 4 or payload is None:
        return None

    if isinstance(payload, bytes):
        try:
            payload = payload.decode("utf-8")
        except UnicodeDecodeError:
            return None

    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            return None
        scalar = _to_power(text)
        if scalar is not None:
            return scalar
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return None
        return _extract_power(parsed, depth + 1)

    if isinstance(payload, Mapping):
        for key in _POWER_KEYS:
            if key in payload:
                value = _to_power(payload[key])
                if value is not None:
                    return value
        for key in _NESTED_KEYS:
            if key in payload:
                value = _extract_power(payload[key], depth + 1)
                if value is not None:
                    return value
        for value in payload.values():
            if isinstance(value, (Mapping, list, tuple)):
                nested = _extract_power(value, depth + 1)
                if nested is not None:
                    return nested
        return None

    if isinstance(payload, Sequence) and not isinstance(payload, (str, bytes, bytearray)):
        for item in payload:
            value = _extract_power(item, depth + 1)
            if value is not None:
                return value
        return None

    return _to_power(payload)


def power_from_state(state: str | None, domain: str) -> int | None:
    """Map a Home Assistant entity state to a HiLink on/off value.

    For climate entities every non-off HVAC mode (heat, cool, auto, dry,
    fan_only, heat_cool, ...) is considered "on"; the bridge intentionally
    exposes no temperature or mode controls to Huawei.
    """
    if state is None:
        return None
    normalized = str(state).strip().lower()
    if normalized in UNAVAILABLE_STATES:
        return None
    if domain == "climate":
        return 0 if normalized == "off" else 1
    if normalized in ON_STATES:
        return 1
    if normalized in OFF_STATES:
        return 0
    return None


def choose_hvac_mode(
    current_mode: str | None,
    hvac_modes: Sequence[str] | None,
    last_active_mode: str | None,
) -> str | None:
    """Choose an HVAC mode to use when switching a climate entity on.

    Preference order:
    1. the current active mode (entity is already running),
    2. the last active mode observed by the bridge,
    3. a conservative built-in preference intersected with supported modes,
    4. the first non-off supported mode.
    """
    modes = [str(mode) for mode in (hvac_modes or []) if mode]
    supported = [mode for mode in modes if mode != "off"]

    if (
        current_mode
        and current_mode not in UNAVAILABLE_STATES
        and current_mode != "off"
        and (not supported or current_mode in supported)
    ):
        return current_mode

    if (
        last_active_mode
        and last_active_mode != "off"
        and (not supported or last_active_mode in supported)
    ):
        return last_active_mode

    for preferred in ("heat_cool", "auto", "cool", "heat", "dry", "fan_only"):
        if preferred in supported:
            return preferred

    return supported[0] if supported else None


def payload_for_power(power: int) -> dict[str, int]:
    """Build the HiLink characteristic payload for an on/off value."""
    return {"on": 1 if power else 0}
