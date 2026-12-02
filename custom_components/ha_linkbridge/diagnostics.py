"""Diagnostics support for HA LinkBridge."""

from __future__ import annotations

from typing import Any

from .const import VERSION
from .sdk import HilinkSdk


async def async_get_config_entry_diagnostics(hass: Any, entry: Any) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    bridge = entry.runtime_data
    devices = [
        {
            "sn": device.sn,
            "entity_id": device.entity_id,
            "domain": device.domain,
            "pid": device.product.pid,
            "sdk_index": device.product.sdk_index,
            "name": device.name,
            "area": device.area_name,
            "online": device.get_online(),
            "disabled": device.disabled,
            "power": device.get_power(),
        }
        for device in sorted(bridge.devices, key=lambda item: item.entity_id)
    ]
    available, reason = HilinkSdk.preflight()
    return {
        "version": VERSION,
        "gateway_sn": bridge.gateway_sn,
        "gateway_online": bridge.gateway_online,
        "sdk_available": available,
        "sdk_unavailable_reason": reason,
        "options": dict(entry.options),
        "devices": devices,
        "known_device_count": len(bridge.known_devices()),
    }
