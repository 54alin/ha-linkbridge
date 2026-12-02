"""Diagnostic sensors for HA LinkBridge."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from .entity import LinkBridgeEntity


class PairingPinSensor(LinkBridgeEntity, SensorEntity):
    """Show the temporary eight-digit Huawei pairing PIN."""

    _attr_translation_key = "pairing_pin"
    _attr_icon = "mdi:pin"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "pairing_pin")

    @property
    def native_value(self) -> str | None:
        return self.bridge.pairing_pin

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "expires_in": self.bridge.pin_remaining,
            "gateway_sn": self.bridge.gateway_sn,
        }


class GatewaySnSensor(LinkBridgeEntity, SensorEntity):
    """Show the gateway serial number assigned by the Huawei SDK."""

    _attr_translation_key = "gateway_sn"
    _attr_icon = "mdi:identifier"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "gateway_sn")

    @property
    def native_value(self) -> str | None:
        return self.bridge.gateway_sn or None


class BridgedDeviceCountSensor(LinkBridgeEntity, SensorEntity):
    """Show how many entities are currently exposed to Huawei."""

    _attr_translation_key = "bridged_devices"
    _attr_icon = "mdi:devices"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "bridged_devices")

    @property
    def native_value(self) -> int:
        return self.bridge.device_count


async def async_setup_entry(hass: Any, entry: Any, async_add_entities: Any) -> None:
    """Set up diagnostic sensors."""
    bridge = entry.runtime_data
    async_add_entities(
        [
            PairingPinSensor(bridge),
            GatewaySnSensor(bridge),
            BridgedDeviceCountSensor(bridge),
        ]
    )
