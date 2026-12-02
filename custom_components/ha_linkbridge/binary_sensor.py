"""Connectivity binary sensor for HA LinkBridge."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .entity import LinkBridgeEntity


class GatewayOnlineBinarySensor(LinkBridgeEntity, BinarySensorEntity):
    """Whether the Huawei HiLink gateway is online."""

    _attr_translation_key = "gateway_online"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "gateway_online")

    @property
    def is_on(self) -> bool:
        return self.bridge.gateway_online


async def async_setup_entry(hass: Any, entry: Any, async_add_entities: Any) -> None:
    """Set up the gateway connectivity sensor."""
    async_add_entities([GatewayOnlineBinarySensor(entry.runtime_data)])
