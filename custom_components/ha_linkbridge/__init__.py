"""HA LinkBridge integration entry point."""

from __future__ import annotations

import logging
from typing import Any

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: Any, entry: Any) -> bool:
    """Set up HA LinkBridge from a config entry."""
    from homeassistant.const import Platform
    from homeassistant.exceptions import ConfigEntryNotReady

    from . import bridge as bridge_module
    from .bridge import LinkBridge
    from .sdk import SdkError

    bridge = LinkBridge(hass, entry)
    entry.runtime_data = bridge
    bridge_module._LAST_BRIDGE = bridge
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = bridge

    try:
        await bridge.async_start()
    except SdkError as err:
        await bridge.async_stop()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        raise ConfigEntryNotReady(str(err)) from err
    except Exception:
        await bridge.async_stop()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        raise

    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _LOGGER.info("HA LinkBridge setup complete")
    return True


async def async_unload_entry(hass: Any, entry: Any) -> bool:
    """Unload a config entry without stopping the process-wide SDK."""
    from homeassistant.const import Platform

    bridge = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if bridge is not None:
        await bridge.async_stop()

    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON]
    unloaded = await hass.config_entries.async_unload_platforms(entry, platforms)
    if unloaded:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded


async def async_remove_entry(hass: Any, entry: Any) -> None:
    """Permanently remove the bridge, its cloud devices and SDK state."""
    from . import bridge as bridge_module

    bridge = getattr(entry, "runtime_data", None)
    if bridge is None:
        bridge = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if bridge is None:
        bridge = bridge_module._LAST_BRIDGE
    if bridge is not None:
        try:
            await bridge.async_remove()
            bridge_module._LAST_BRIDGE = None
        except Exception:  # pragma: no cover - cleanup must not crash HA
            _LOGGER.exception("Error while removing HA LinkBridge")


async def _async_update_listener(hass: Any, entry: Any) -> None:
    """Reload the entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)
