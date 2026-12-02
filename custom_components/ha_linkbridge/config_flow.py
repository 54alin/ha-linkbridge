"""Config and options flow for HA LinkBridge."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_AUTO_DISCOVERY,
    CONF_ENTITIES,
    DOMAIN,
    NAME,
    SOURCE_INTEGRATION,
    SUPPORTED_DOMAINS,
)
from .sdk import HilinkSdk

_LOGGER = logging.getLogger(__name__)


class LinkBridgeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial configuration."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        """Create the single bridge entry after a platform preflight."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        available, reason = HilinkSdk.preflight()
        if not available:
            return self.async_abort(reason=reason)

        if user_input is not None:
            return self.async_create_entry(title=NAME, data={})

        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LinkBridgeOptionsFlow:
        """Return the options flow handler."""
        return LinkBridgeOptionsFlow()


class LinkBridgeOptionsFlow(OptionsFlow):
    """Manage the entity selection and pairing helpers."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> Any:
        """Show the options menu."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["entities", "pairing", "rescan"],
        )

    def _bridge(self) -> Any:
        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)

    async def async_step_entities(self, user_input: dict[str, Any] | None = None) -> Any:
        """Select which Xiaomi Home entities are exposed to Huawei."""
        bridge = self._bridge()
        if bridge is None:
            return self.async_abort(reason="not_loaded")

        eligible = bridge.eligible_entities()
        eligible_ids = {candidate.entity_id for candidate in eligible}
        configured = self.config_entry.options.get(CONF_ENTITIES)
        auto_discovery = configured is None
        if configured is None:
            default = sorted(eligible_ids)
        elif isinstance(configured, str):
            default = [item for item in configured.split(",") if item]
        else:
            default = [item for item in configured if item in eligible_ids]

        errors: dict[str, str] = {}
        if user_input is not None:
            selected = list(user_input.get(CONF_ENTITIES) or [])
            auto_discovery = bool(user_input.get(CONF_AUTO_DISCOVERY, auto_discovery))
            invalid = set(selected) - eligible_ids
            if invalid and not auto_discovery:
                errors["base"] = "not_xiaomi_home"
            else:
                options = dict(self.config_entry.options)
                if auto_discovery:
                    options.pop(CONF_ENTITIES, None)
                else:
                    options[CONF_ENTITIES] = selected
                return self.async_create_entry(title="", data=options)

        schema = vol.Schema(
            {
                vol.Optional(CONF_AUTO_DISCOVERY, default=auto_discovery): bool,
                vol.Optional(CONF_ENTITIES, default=default): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=list(SUPPORTED_DOMAINS),
                        integration=SOURCE_INTEGRATION,
                        multiple=True,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="entities",
            data_schema=schema,
            errors=errors,
            description_placeholders={"count": str(len(eligible))},        )

    async def async_step_pairing(self, user_input: dict[str, Any] | None = None) -> Any:
        """Generate and display a new pairing PIN."""
        bridge = self._bridge()
        if bridge is None:
            return self.async_abort(reason="not_loaded")

        if user_input is not None:
            return self.async_abort(reason="pairing_complete")

        pin = bridge.regenerate_pin()
        return self.async_show_form(
            step_id="pairing",
            data_schema=vol.Schema({}),
            description_placeholders={
                "pin": pin,
                "minutes": str(max(1, bridge.pin_remaining // 60)),
                "gateway_sn": bridge.gateway_sn or "-",
            },
        )

    async def async_step_rescan(self, user_input: dict[str, Any] | None = None) -> Any:
        """Reconcile devices now and show a summary."""
        bridge = self._bridge()
        if bridge is None:
            return self.async_abort(reason="not_loaded")

        if user_input is not None:
            return self.async_abort(reason="rescan_complete")

        result = await bridge.async_rescan("options")
        return self.async_show_form(
            step_id="rescan",
            data_schema=vol.Schema({}),
            description_placeholders={
                "eligible": str(result.get("eligible", 0)),
                "bridged": str(result.get("bridged", 0)),
                "removed": str(result.get("removed", 0)),
            },
        )
