"""Buttons for pairing and rescanning in HA LinkBridge."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from .entity import LinkBridgeEntity


class NewPairingPinButton(LinkBridgeEntity, ButtonEntity):
    """Generate a fresh Huawei pairing PIN."""

    _attr_translation_key = "new_pairing_pin"
    _attr_icon = "mdi:pin-outline"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "new_pairing_pin")

    async def async_press(self) -> None:
        self.bridge.regenerate_pin()


class RescanButton(LinkBridgeEntity, ButtonEntity):
    """Reconcile the bridged device list immediately."""

    _attr_translation_key = "rescan"
    _attr_icon = "mdi:refresh"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, bridge: Any) -> None:
        super().__init__(bridge, "rescan")

    async def async_press(self) -> None:
        await self.bridge.async_rescan("button")


async def async_setup_entry(hass: Any, entry: Any, async_add_entities: Any) -> None:
    """Set up the control buttons."""
    bridge = entry.runtime_data
    async_add_entities([NewPairingPinButton(bridge), RescanButton(bridge)])
