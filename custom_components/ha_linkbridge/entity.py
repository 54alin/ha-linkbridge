"""Shared entity base for HA LinkBridge diagnostics."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, GATEWAY_IDENTIFIER, MANUFACTURER, VERSION


class LinkBridgeEntity(Entity):
    """Base class for entities that expose bridge diagnostics."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, bridge: Any, key: str) -> None:
        self.bridge = bridge
        self._attr_unique_id = f"{bridge.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, bridge.entry.entry_id, GATEWAY_IDENTIFIER)},
            name="HA LinkBridge",
            manufacturer=MANUFACTURER,
            model="HiLink virtual gateway",
            sw_version=VERSION,
            configuration_url="https://github.com/54alin/ha-linkbridge",
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to bridge updates."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self.bridge.signal, self._handle_bridge_update
            )
        )

    @callback
    def _handle_bridge_update(self) -> None:
        self.async_write_ha_state()
