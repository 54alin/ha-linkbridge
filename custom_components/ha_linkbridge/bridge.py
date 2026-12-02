"""Runtime bridge between Home Assistant entities and Huawei HiLink."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (
    CONF_AUTO_DISCOVERY,
    CONF_ENTITIES,
    DEFAULT_RESCAN_SECONDS,
    DOMAIN,
    GATEWAY_IDENTIFIER,
    HILINK_SERVICE,
    MANUFACTURER,
    ONLINE_RESYNC_DELAY_SECONDS,
    SIGNAL_UPDATE,
    STATUS_ADD,
    STATUS_DELETE,
    STATUS_OFFLINE,
    STATUS_ONLINE,
    SUPPORTED_DOMAINS,
    VERSION,
)
from .discovery import filter_candidates, is_eligible
from .mapping import choose_hvac_mode, extract_power, payload_for_power, power_from_state
from .models import BridgeDevice, EntityCandidate, make_sn
from .native import NativeExecutor
from .pin import PinManager
from .sdk import HilinkSdk, SdkCallbacks

_LOGGER = logging.getLogger(__name__)

GATEWAY_NAME = "HA LinkBridge Gateway"
_RUNTIME: SdkRuntime | None = None
_RUNTIME_LOCK = asyncio.Lock()
_LAST_BRIDGE: LinkBridge | None = None


class SdkRuntime:
    """Process-wide owner of the SDK and its native executors.

    The SDK is a singleton: it may only be started once per process and should
    survive a config-entry reload. Keeping it here means an options change can
    reload the integration without restarting the native main loop.
    """

    def __init__(self, config_dir: str) -> None:
        self.native = NativeExecutor()
        self.sdk = HilinkSdk(config_dir, self.native)

    async def async_load(self, hass: HomeAssistant) -> None:
        """Load the shared library and configure its signatures."""
        await hass.async_add_executor_job(self.sdk.load)

    async def async_start(self, hass: HomeAssistant) -> None:
        """Start the SDK main loop in a worker thread."""
        if not self.sdk.started:
            await hass.async_add_executor_job(self.sdk.start)

    async def async_stop(self, hass: HomeAssistant) -> None:
        """Stop the SDK and its workers permanently."""
        await hass.async_add_executor_job(self.native.drain, 20.0)
        await hass.async_add_executor_job(self.sdk.stop)
        await hass.async_add_executor_job(self.native.shutdown)
        await hass.async_add_executor_job(self._cleanup_config)

    def _cleanup_config(self) -> None:
        try:
            shutil.rmtree(self.sdk.config_dir, ignore_errors=True)
        except OSError:
            _LOGGER.exception("Unable to remove SDK runtime directory")


async def async_get_runtime(hass: HomeAssistant) -> SdkRuntime:
    """Return the singleton SDK runtime, starting it on first use."""
    global _RUNTIME
    async with _RUNTIME_LOCK:
        if _RUNTIME is None:
            runtime = SdkRuntime(hass.config.path(".storage", DOMAIN))
            await runtime.async_load(hass)
            _RUNTIME = runtime
        return _RUNTIME


async def async_reset_runtime(hass: HomeAssistant) -> None:
    """Stop and forget the singleton runtime (permanent integration removal)."""
    global _RUNTIME
    async with _RUNTIME_LOCK:
        runtime = _RUNTIME
        _RUNTIME = None
    if runtime is not None:
        await runtime.async_stop(hass)


class LinkBridge:
    """Bridge the configured Xiaomi Home entities to Huawei HiLink."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._runtime: SdkRuntime | None = None
        self.runtime: SdkRuntime | None = None
        self._pin = PinManager()
        self._devices: dict[str, BridgeDevice] = {}
        self._sn_by_entity: dict[str, str] = {}
        self._bridge_id_to_sn: dict[str, str] = {}
        self._known: dict[str, dict[str, Any]] = {}
        self._store: Store[dict[str, Any]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}.known"
        )
        self._unsubs: list[Any] = []
        self._rescan_lock = asyncio.Lock()
        self._started = False
        self._removing = False
        self._gateway_sn = ""
        self._gateway_online = False
        self._resync_cancel: Any = None
        self._pin_cancel: Any = None
        self._pending_discovery: Any = None
        self._callbacks = SdkCallbacks(
            action=self._on_action,
            type_index=self._on_type_index,
            dev_status=self._on_dev_status,
            bridge_status=self._on_bridge_status,
            char_state=self._on_char_state,
            pin=self._on_pin,
            room_info=self._on_room_info,
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_start(self) -> None:
        """Start the SDK and schedule discovery."""
        self._pin.generate()
        self.runtime = await async_get_runtime(self.hass)
        self._runtime = self.runtime
        await self._async_load_known()
        self.runtime.sdk.register_callbacks(self._callbacks)
        await self.runtime.async_start(self.hass)
        self._gateway_sn = self.runtime.sdk.gateway_sn()

        self._unsubs.append(
            self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._async_handle_started
            )
        )

        if self.hass.is_running:
            await self._async_handle_started(None)

    async def _async_handle_started(self, _event: Event | None) -> None:
        """Run discovery after Home Assistant has finished starting."""
        if self._started or self._removing:
            return
        self._started = True
        _LOGGER.info("Home Assistant started; discovering Xiaomi Home entities")

        self._unsubs.append(
            self.hass.bus.async_listen(EVENT_STATE_CHANGED, self._handle_state_event)
        )
        self._unsubs.append(
            self.hass.bus.async_listen(
                EVENT_DEVICE_REGISTRY_UPDATED, self._handle_device_registry_updated
            )
        )
        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._async_periodic,
                timedelta(seconds=DEFAULT_RESCAN_SECONDS),
            )
        )

        await self._async_ensure_gateway_device()
        await self.async_rescan("startup")
        self._schedule_pin_expiry()

    async def async_stop(self) -> None:
        """Detach from the SDK without stopping the process-wide runtime."""
        self._started = False
        for unsub in self._unsubs:
            try:
                unsub()
            except Exception:  # pragma: no cover - HA unsubs are best effort
                _LOGGER.debug("Error while removing listener", exc_info=True)
        self._unsubs.clear()

        for cancel_attr in ("_resync_cancel", "_pin_cancel", "_pending_discovery"):
            cancel = getattr(self, cancel_attr)
            if cancel is not None:
                try:
                    cancel()
                except Exception:  # pragma: no cover
                    _LOGGER.debug("Error while cancelling timer", exc_info=True)
                setattr(self, cancel_attr, None)

        if self.runtime is not None:
            for device in list(self._devices.values()):
                if device.get_online():
                    self.runtime.sdk.sync_device(device.sn, STATUS_OFFLINE)
                    device.set_online(False)
            try:
                await self.hass.async_add_executor_job(self.runtime.native.drain, 5.0)
            except Exception:  # pragma: no cover
                _LOGGER.debug("Timed out draining SDK calls on unload", exc_info=True)
            self.runtime.sdk.unregister_callbacks()
        _LOGGER.info("HA LinkBridge unloaded")

    async def async_remove(self) -> None:
        """Delete cloud devices, stop the SDK and clean local runtime data."""
        self._removing = True
        await self.async_stop()

        if self.runtime is not None:
            sns = set(self._known) | set(self._devices)
            for sn in sns:
                self.runtime.sdk.sync_device(sn, STATUS_DELETE)
            try:
                await self.hass.async_add_executor_job(self.runtime.native.drain, 20.0)
            except Exception:  # pragma: no cover
                _LOGGER.debug("Timed out deleting cloud devices", exc_info=True)

        await async_reset_runtime(self.hass)
        try:
            await self._store.async_remove()
        except Exception:  # pragma: no cover - storage may be absent
            _LOGGER.debug("Unable to remove known-device store", exc_info=True)

        await self._async_notify_restart()
        _LOGGER.info("HA LinkBridge removed and gateway reset")

    async def _async_notify_restart(self) -> None:
        language = (self.hass.config.language or "en").lower()
        if language.startswith("zh"):
            title = "请重启 Home Assistant"
            message = (
                "HA LinkBridge 已删除，网关已从华为侧注销。"
                "如要重新添加本集成，请先重启 Home Assistant。"
            )
        else:
            title = "Please restart Home Assistant"
            message = (
                "HA LinkBridge has been removed and its gateway was unbound. "
                "Restart Home Assistant before adding the integration again."
            )
        try:
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": title,
                    "message": message,
                    "notification_id": f"{DOMAIN}_restart_required",
                },
                blocking=False,
            )
        except Exception:  # pragma: no cover - notification is best effort
            _LOGGER.debug("Unable to create restart notification", exc_info=True)

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    async def _async_ensure_gateway_device(self) -> None:
        """Create the virtual gateway device used as via_device for children."""
        dev_reg = dr.async_get(self.hass)
        gateway = dev_reg.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers={(DOMAIN, self.entry.entry_id, GATEWAY_IDENTIFIER)},
            name=GATEWAY_NAME,
            manufacturer=MANUFACTURER,
            model="HiLink virtual gateway",
            sw_version=VERSION,
            configuration_url="https://github.com/54alin/ha-linkbridge",
        )
        _LOGGER.debug("Gateway device entry: %s", gateway.id)

    def _collect_candidates(self) -> list[EntityCandidate]:
        """Build candidates from the Home Assistant entity and device registries."""
        ent_reg = er.async_get(self.hass)
        dev_reg = dr.async_get(self.hass)
        area_reg = ar.async_get(self.hass)
        candidates: list[EntityCandidate] = []

        for entry in ent_reg.entities.values():
            if entry.domain not in SUPPORTED_DOMAINS:
                continue
            if entry.disabled_by is not None:
                continue
            if entry.entity_category is not None:
                continue

            config_entry = None
            if entry.config_entry_id:
                config_entry = self.hass.config_entries.async_get_entry(entry.config_entry_id)
            config_entry_domain = config_entry.domain if config_entry else None

            device_entry = dev_reg.async_get(entry.device_id) if entry.device_id else None
            state = self.hass.states.get(entry.entity_id)
            area_id = getattr(entry, "area_id", None) or (
                device_entry.area_id if device_entry else None
            )
            area = area_reg.async_get_area(area_id) if area_id else None
            name = (
                (state.name if state and state.name else None)
                or entry.name
                or entry.original_name
                or entry.entity_id
            )
            category = getattr(entry, "entity_category", None)
            category_value = getattr(category, "value", category)

            candidates.append(
                EntityCandidate(
                    entity_id=entry.entity_id,
                    domain=entry.domain,
                    platform=entry.platform,
                    config_entry_domain=config_entry_domain,
                    unique_id=entry.unique_id,
                    name=name,
                    device_id=entry.device_id,
                    area_name=area.name if area else "",
                    area_id=area_id,
                    manufacturer=(device_entry.manufacturer if device_entry else "") or "",
                    model=(device_entry.model if device_entry else "") or "",
                    disabled=False,
                    entity_category=category_value,
                )
            )
        return candidates

    def eligible_entities(self) -> list[EntityCandidate]:
        """Return currently eligible Xiaomi Home entities."""
        return sorted(
            (candidate for candidate in self._collect_candidates() if is_eligible(candidate)),
            key=lambda candidate: candidate.entity_id,
        )

    async def async_rescan(self, reason: str = "manual") -> dict[str, int]:
        """Reconcile the Huawei device list with the current entity registry."""
        if not self._started or self._removing or self.runtime is None:
            return {"eligible": 0, "bridged": 0, "removed": 0}

        async with self._rescan_lock:
            try:
                candidates = self._collect_candidates()
            except Exception:
                _LOGGER.exception("Unable to read Home Assistant registries; keeping devices")
                return {"eligible": 0, "bridged": len(self._devices), "removed": 0}

            configured = self._configured_entities()
            selected = filter_candidates(candidates, configured)
            eligible_count = sum(1 for candidate in candidates if is_eligible(candidate))
            selected_sns: set[str] = set()
            added = 0

            for candidate in selected:
                device = self._devices.get(make_sn(candidate.source_key))
                if device is None:
                    device = self._build_device(candidate)
                    self._devices[device.sn] = device
                    self._sn_by_entity[device.entity_id] = device.sn
                    added += 1
                    _LOGGER.info(
                        "Bridging %s as %s (PID %s, SN %s)",
                        candidate.entity_id,
                        candidate.domain,
                        device.product.pid,
                        device.sn,
                    )
                else:
                    self._update_device_metadata(device, candidate)

                selected_sns.add(device.sn)
                is_new = device.sn not in self._known
                if not is_new:
                    device.added = True
                self._known[device.sn] = {
                    "entity_id": device.entity_id,
                    "unique_id": device.source_unique_id,
                    "domain": device.domain,
                    "name": device.name,
                }
                self._ensure_bridge_device(device)
                was_online = device.get_online()

                if not device.disabled:
                    if is_new:
                        self.runtime.sdk.sync_device(device.sn, STATUS_ADD)
                        self.runtime.sdk.sync_device(device.sn, STATUS_ONLINE)
                        device.added = True
                        device.set_online(True)
                    elif not device.get_online():
                        if not device.added:
                            self.runtime.sdk.sync_device(device.sn, STATUS_ADD)
                            device.added = True
                        self.runtime.sdk.sync_device(device.sn, STATUS_ONLINE)
                        device.set_online(True)
                    if is_new or not was_online:
                        self._schedule_report(device)

            removed = await self._async_reconcile_removed(selected_sns)
            await self._save_known()
            self._dispatch_update()
            if self._gateway_online:
                self._schedule_online_resync()
            _LOGGER.debug(
                "Rescan (%s): eligible=%s bridged=%s added=%s removed=%s",
                reason,
                eligible_count,
                len(selected_sns),
                added,
                removed,
            )
            return {
                "eligible": eligible_count,
                "bridged": len(selected_sns),
                "removed": removed,
            }

    def _configured_entities(self) -> list[str] | None:
        """Return the explicit entity selection, or None in automatic mode."""
        options = self.entry.options
        if options.get(CONF_AUTO_DISCOVERY):
            return None
        if CONF_ENTITIES not in options:
            return None
        configured = options.get(CONF_ENTITIES) or []
        if isinstance(configured, str):
            return [item for item in configured.split(",") if item]
        return list(configured)

    def _build_device(self, candidate: EntityCandidate) -> BridgeDevice:
        product = candidate.product
        if product is None:  # guarded by is_eligible
            raise ValueError(f"Unsupported domain: {candidate.domain}")
        return BridgeDevice(
            sn=make_sn(candidate.source_key),
            entity_id=candidate.entity_id,
            domain=candidate.domain,
            product=product,
            name=candidate.name or candidate.entity_id,
            area_name=candidate.area_name,
            source_area_id=candidate.area_id,
            source_device_id=candidate.device_id,
            source_unique_id=candidate.unique_id,
            manufacturer=candidate.manufacturer,
            model=candidate.model,
        )

    def _update_device_metadata(
        self, device: BridgeDevice, candidate: EntityCandidate
    ) -> None:
        changed = False
        if candidate.entity_id != device.entity_id:
            self._sn_by_entity.pop(device.entity_id, None)
            device.entity_id = candidate.entity_id
            self._sn_by_entity[candidate.entity_id] = device.sn
            changed = True
        if candidate.name and candidate.name != device.name:
            device.name = candidate.name
            changed = True
        if candidate.area_name != device.area_name:
            device.area_name = candidate.area_name
            device.source_area_id = candidate.area_id
            changed = True
        if candidate.manufacturer and candidate.manufacturer != device.manufacturer:
            device.manufacturer = candidate.manufacturer
            changed = True
        if candidate.model and candidate.model != device.model:
            device.model = candidate.model
            changed = True
        if changed and device.get_online() and not device.disabled and self.runtime:
            # Re-running the online transition makes the SDK query the room
            # and name callbacks again.
            self.runtime.sdk.sync_device(device.sn, STATUS_ONLINE)

    async def _async_reconcile_removed(self, selected_sns: set[str]) -> int:
        """Delete or disconnect devices that are no longer bridged."""
        if self.runtime is None:
            return 0
        configured = self._configured_entities()
        ent_reg = er.async_get(self.hass)
        removed = 0
        for sn in list(self._known):
            if sn in selected_sns:
                continue
            info = self._known.get(sn) or {}
            entity_id = info.get("entity_id")
            registry_entry = ent_reg.async_get(entity_id) if entity_id else None
            explicitly_deselected = configured is not None and entity_id not in configured
            if registry_entry is None or explicitly_deselected:
                self.runtime.sdk.sync_device(sn, STATUS_DELETE)
                self._known.pop(sn, None)
                self._drop_runtime_device(sn)
                self._remove_bridge_device(sn)
                removed += 1
            else:
                # The entity still exists but is disabled, config-category or
                # otherwise not eligible. Keep the binding but report offline.
                self.runtime.sdk.sync_device(sn, STATUS_OFFLINE)
                self._drop_runtime_device(sn)
                self._remove_bridge_device(sn)
        return removed

    def _drop_runtime_device(self, sn: str) -> None:
        device = self._devices.pop(sn, None)
        if device is not None:
            self._sn_by_entity.pop(device.entity_id, None)
            if device.bridge_device_id:
                self._bridge_id_to_sn.pop(device.bridge_device_id, None)

    # ------------------------------------------------------------------
    # Device registry
    # ------------------------------------------------------------------

    def _ensure_bridge_device(self, device: BridgeDevice) -> None:
        dev_reg = dr.async_get(self.hass)
        entry = dev_reg.async_get_or_create(
            config_entry_id=self.entry.entry_id,
            identifiers={(DOMAIN, self.entry.entry_id, device.sn)},
            name=device.name or device.entity_id,
            manufacturer=device.manufacturer or "Xiaomi",
            model=f"{device.product.label} · {device.domain}",
            via_device=(DOMAIN, self.entry.entry_id, GATEWAY_IDENTIFIER),
            configuration_url="https://github.com/54alin/ha-linkbridge",
        )
        device.bridge_device_id = entry.id
        self._bridge_id_to_sn[entry.id] = device.sn
        if entry.disabled_by is not None and not device.disabled:
            device.disabled = True
            device.set_online(False)
            if self.runtime:
                self.runtime.sdk.sync_device(device.sn, STATUS_OFFLINE)

    def _remove_bridge_device(self, sn: str) -> None:
        dev_reg = dr.async_get(self.hass)
        entry = dev_reg.async_get_device(
            identifiers={(DOMAIN, self.entry.entry_id, sn)}
        )
        if entry is not None:
            dev_reg.async_remove_device(entry.id)
        self._bridge_id_to_sn.pop(entry.id if entry else "", None)

    @callback
    def _handle_device_registry_updated(self, event: Event) -> None:
        """Apply user enable/disable and rename actions on bridge devices."""
        if event.data.get("action") != "update":
            return
        device_id = event.data.get("device_id")
        sn = self._bridge_id_to_sn.get(device_id)
        if not sn:
            return
        device = self._devices.get(sn)
        if device is None or self.runtime is None:
            return

        entry = dr.async_get(self.hass).async_get(device_id)
        if entry is None:
            return
        changes = event.data.get("changes") or {}
        disabled = entry.disabled_by is not None

        if disabled != device.disabled:
            device.disabled = disabled
            if disabled:
                device.set_online(False)
                self.runtime.sdk.sync_device(sn, STATUS_OFFLINE)
                _LOGGER.info("Bridge device %s disabled; reported offline", sn)
            else:
                device.set_online(True)
                if not device.added:
                    self.runtime.sdk.sync_device(sn, STATUS_ADD)
                    device.added = True
                self.runtime.sdk.sync_device(sn, STATUS_ONLINE)
                self._schedule_report(device)
                _LOGGER.info("Bridge device %s enabled; reported online", sn)

        if "name_by_user" in changes and entry.name_by_user:
            device.name = entry.name_by_user
            self.runtime.sdk.sync_device(sn, STATUS_ONLINE)
        if "area_id" in changes:
            area = (
                ar.async_get(self.hass).async_get_area(entry.area_id)
                if entry.area_id
                else None
            )
            device.area_name = area.name if area else ""
            self.runtime.sdk.sync_device(sn, STATUS_ONLINE)

    # ------------------------------------------------------------------
    # State and command handling
    # ------------------------------------------------------------------

    @callback
    def _handle_state_event(self, event: Event) -> None:
        entity_id = event.data.get("entity_id")
        if not entity_id:
            return
        device = self._device_for_entity(entity_id)
        if device is None or device.disabled or self.runtime is None:
            return

        new_state: State | None = event.data.get("new_state")
        old_state: State | None = event.data.get("old_state")
        if new_state is None:
            return

        if new_state.state == STATE_UNAVAILABLE:
            if device.get_online():
                device.set_online(False)
                self.runtime.sdk.sync_device(device.sn, STATUS_OFFLINE)
                _LOGGER.info("%s became unavailable; reported offline", entity_id)
            return

        power = power_from_state(new_state.state, device.domain)
        if power is None:
            return

        if device.domain == "climate" and power:
            device.remember_mode(new_state.state)

        if (
            old_state
            and old_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            and not device.get_online()
        ):
            device.set_online(True)
            self.runtime.sdk.sync_device(device.sn, STATUS_ONLINE)
            _LOGGER.info("%s recovered; reported online", entity_id)

        previous = device.get_power()
        device.set_power(power)
        if (
            device.get_online()
            and old_state is not None
            and old_state.state == new_state.state
            and previous == power
        ):
            return

        if device.get_online():
            self.runtime.sdk.update_status(
                device.sn, HILINK_SERVICE, payload_for_power(power)
            )

    def _device_for_entity(self, entity_id: str) -> BridgeDevice | None:
        sn = self._sn_by_entity.get(entity_id)
        return self._devices.get(sn) if sn else None

    def _on_action(self, sn: str, payload: str) -> None:
        """Handle a HiLink control command (SDK thread)."""
        device = self._devices.get(sn)
        if device is None:
            _LOGGER.warning("Ignoring command for unknown SN %s: %s", sn, payload)
            return
        if device.disabled:
            _LOGGER.debug("Ignoring command for disabled device %s", sn)
            return
        power = extract_power(payload)
        if power is None:
            _LOGGER.warning("Cannot extract on/off command for %s: %s", sn, payload)
            return
        self.hass.loop.call_soon_threadsafe(self._schedule_power_apply, sn, power)

    @callback
    def _schedule_power_apply(self, sn: str, power: int) -> None:
        self.hass.async_create_task(
            self._async_apply_power(sn, power),
            f"{DOMAIN} apply power {sn}",
        )

    async def _async_apply_power(self, sn: str, power: int) -> None:
        device = self._devices.get(sn)
        if device is None or device.disabled or self._removing:
            return
        device.set_power(power)
        if self.runtime and device.get_online():
            self.runtime.sdk.update_status(
                device.sn, HILINK_SERVICE, payload_for_power(power)
            )

        try:
            if device.domain in ("switch", "fan"):
                await self.hass.services.async_call(
                    device.domain,
                    "turn_on" if power else "turn_off",
                    {"entity_id": device.entity_id},
                    blocking=True,
                )
            elif device.domain == "climate":
                await self._async_set_climate(device, power)
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.error(
                "Failed to %s %s: %s", "turn on" if power else "turn off", device.entity_id, err
            )
            await self._async_report_actual_state(device)
        except Exception:
            _LOGGER.exception("Unexpected error controlling %s", device.entity_id)
            await self._async_report_actual_state(device)

    async def _async_set_climate(self, device: BridgeDevice, power: int) -> None:
        """Switch a climate entity on/off with an explicit HVAC mode.

        Home Assistant's default ``climate.turn_on`` only tries heat_cool,
        heat and cool, or the sole non-off mode when exactly two modes are
        present. A Xiaomi air conditioner that exposes modes such as
        ``["off", "auto"]`` or only dry/fan_only therefore does not turn on.
        Always pick an explicit non-off mode from ``hvac_modes`` and use
        ``climate.set_hvac_mode``; ``turn_on`` is only a last resort when the
        entity does not expose modes at all.
        """
        state = self.hass.states.get(device.entity_id)
        hvac_modes = state.attributes.get("hvac_modes") if state is not None else None

        if not power:
            _LOGGER.info("Set %s to HVAC mode off (HiLink power=0)", device.entity_id)
            await self._async_call_climate_mode(device, "off")
            return

        mode = choose_hvac_mode(
            state.state if state else None,
            hvac_modes,
            device.get_last_active_mode(),
        )
        if mode is None:
            # No hvac_modes attribute: fall back to the climate.turn_on service.
            await self.hass.services.async_call(
                "climate",
                "turn_on",
                {"entity_id": device.entity_id},
                blocking=True,
            )
            return

        await self._async_call_climate_mode(device, mode)
        device.remember_mode(mode)
        _LOGGER.info("Set %s to HVAC mode %s (HiLink power=1)", device.entity_id, mode)

    async def _async_call_climate_mode(self, device: BridgeDevice, mode: str) -> None:
        """Set an explicit HVAC mode, with a turn_on/turn_off fallback."""
        _LOGGER.debug("Calling climate.set_hvac_mode(%s) for %s", mode, device.entity_id)
        try:
            await self.hass.services.async_call(
                "climate",
                "set_hvac_mode",
                {"entity_id": device.entity_id, "hvac_mode": mode},
                blocking=True,
            )
        except HomeAssistantError:
            if mode == "off":
                await self.hass.services.async_call(
                    "climate",
                    "turn_off",
                    {"entity_id": device.entity_id},
                    blocking=True,
                )
            else:
                await self.hass.services.async_call(
                    "climate",
                    "turn_on",
                    {"entity_id": device.entity_id},
                    blocking=True,
                )

    async def _async_report_actual_state(self, device: BridgeDevice) -> None:
        if self._removing:
            return
        state = self.hass.states.get(device.entity_id)
        if state is None:
            return
        power = power_from_state(state.state, device.domain)
        if power is None:
            return
        device.set_power(power)
        if self.runtime and device.get_online():
            self.runtime.sdk.update_status(
                device.sn, HILINK_SERVICE, payload_for_power(power)
            )

    def _schedule_report(self, device: BridgeDevice) -> None:
        self.hass.async_create_task(
            self._async_report_actual_state(device),
            f"{DOMAIN} report state {device.sn}",
        )

    # ------------------------------------------------------------------
    # SDK callbacks (thread-safe, must not block)
    # ------------------------------------------------------------------

    def _on_type_index(self, sn: str) -> int:
        device = self._devices.get(sn)
        return device.product.sdk_index if device else -1

    def _on_dev_status(self, sn: str, service: str) -> int:
        device = self._devices.get(sn)
        if device is None or (service and service != HILINK_SERVICE):
            return 0
        return device.get_power()

    def _on_char_state(self, sn: str, service: str) -> str | None:
        if service and service != HILINK_SERVICE:
            return None
        device = self._devices.get(sn)
        if device is None:
            return None
        return json.dumps(
            {device.product.characteristic: device.get_power()},
            separators=(",", ":"),
        )

    def _on_pin(self) -> int:
        return self._pin.as_int()

    def _on_room_info(self, sn: str) -> tuple[str, str]:
        device = self._devices.get(sn)
        if device is None:
            return ("", "")
        room = device.area_name or "Home Assistant"
        name = device.name or device.entity_id
        return (room, name)

    def _on_bridge_status(self, status: int) -> None:
        if self.runtime is None:
            return
        # Never call back into the SDK from this thread; it may hold a native
        # lock. Read the status on the callback worker and return to the loop.
        self.runtime.native.submit_callback(self._process_bridge_status, status)

    def _process_bridge_status(self, status: int) -> None:
        if self.runtime is None:
            return
        try:
            dev_status = self.runtime.sdk.get_dev_status()
        except Exception:
            _LOGGER.exception("Unable to read HiLink device status")
            dev_status = 0
        self.hass.loop.call_soon_threadsafe(
            self._apply_bridge_status, status, dev_status
        )

    @callback
    def _apply_bridge_status(self, status: int, dev_status: int) -> None:
        online = dev_status == 1
        _LOGGER.info("HiLink bridge status=%s device_status=%s", status, dev_status)
        changed = online != self._gateway_online
        self._gateway_online = online
        old_sn = self._gateway_sn
        if online and self.runtime is not None:
            self._gateway_sn = self.runtime.sdk.gateway_sn() or self._gateway_sn
        if changed or old_sn != self._gateway_sn:
            self._dispatch_update()

        if online:
            self._schedule_online_resync()
            return

        if status == 9 or dev_status == 9:
            # The gateway was unbound/reset in Huawei Smart Life. Cloud device
            # bindings are gone, so re-add them the next time it comes online.
            _LOGGER.warning("HiLink gateway was reset; clearing local binding cache")
            for device in self._devices.values():
                device.set_online(False)
            self._known.clear()
            self.hass.async_create_task(self._save_known(), f"{DOMAIN} clear known")

    # ------------------------------------------------------------------
    # Synchronisation timers
    # ------------------------------------------------------------------

    def _schedule_online_resync(self) -> None:
        if self._resync_cancel is not None:
            self._resync_cancel()
        self._resync_cancel = async_call_later(
            self.hass,
            ONLINE_RESYNC_DELAY_SECONDS,
            self._async_run_online_resync,
        )

    @callback
    def _async_run_online_resync(self, _now: Any) -> None:
        self._resync_cancel = None
        self.hass.async_create_task(self._async_resync_all(), f"{DOMAIN} online resync")

    async def _async_resync_all(self) -> None:
        if not self._gateway_online or self.runtime is None:
            return
        for device in list(self._devices.values()):
            if device.disabled:
                continue
            if not device.get_online():
                device.set_online(True)
                if not device.added:
                    self.runtime.sdk.sync_device(device.sn, STATUS_ADD)
                    device.added = True
                self.runtime.sdk.sync_device(device.sn, STATUS_ONLINE)
            await self._async_report_actual_state(device)

    async def _async_periodic(self, _now: Any) -> None:
        if not self._started or self._removing:
            return
        await self.async_rescan("periodic")
        if self._gateway_online:
            for device in list(self._devices.values()):
                if device.get_online() and not device.disabled:
                    await self._async_report_actual_state(device)

    # ------------------------------------------------------------------
    # PIN
    # ------------------------------------------------------------------

    @property
    def pairing_pin(self) -> str | None:
        """Return the active pairing PIN, if any."""
        return self._pin.current()

    @property
    def pin_remaining(self) -> int:
        """Return the remaining PIN validity in seconds."""
        return self._pin.remaining()

    def regenerate_pin(self) -> str:
        """Generate, publish and schedule expiry for a new pairing PIN."""
        pin = self._pin.generate()
        self._schedule_pin_expiry()
        self._dispatch_update()
        _LOGGER.info("New pairing PIN generated (valid %s seconds)", self._pin.ttl)
        return pin

    def _schedule_pin_expiry(self) -> None:
        if self._pin_cancel is not None:
            self._pin_cancel()
            self._pin_cancel = None
        remaining = self._pin.remaining()
        if remaining <= 0:
            return
        self._pin_cancel = async_call_later(
            self.hass, remaining + 1, self._handle_pin_expired
        )

    @callback
    def _handle_pin_expired(self, _now: Any) -> None:
        self._pin_cancel = None
        self._dispatch_update()

    # ------------------------------------------------------------------
    # Helpers and diagnostics
    # ------------------------------------------------------------------

    @property
    def gateway_sn(self) -> str:
        """Return the gateway serial number."""
        return self._gateway_sn

    @property
    def gateway_online(self) -> bool:
        """Return whether the Huawei gateway is online."""
        return self._gateway_online

    @property
    def device_count(self) -> int:
        """Return the number of bridged devices."""
        return len(self._devices)

    @property
    def devices(self) -> list[BridgeDevice]:
        """Return a snapshot of bridged devices."""
        return list(self._devices.values())

    @property
    def signal(self) -> str:
        """Return the dispatcher signal for this config entry."""
        return f"{SIGNAL_UPDATE}_{self.entry.entry_id}"

    def _dispatch_update(self) -> None:
        async_dispatcher_send(self.hass, self.signal)

    async def _save_known(self) -> None:
        try:
            await self._store.async_save({"devices": self._known})
        except Exception:  # pragma: no cover - storage failures are non-fatal
            _LOGGER.exception("Unable to save known device cache")

    async def _async_load_known(self) -> None:
        try:
            data = await self._store.async_load()
        except Exception:  # pragma: no cover
            _LOGGER.exception("Unable to load known device cache")
            return
        if not isinstance(data, dict):
            return
        devices = data.get("devices")
        if isinstance(devices, dict):
            self._known = {
                str(sn): dict(info) for sn, info in devices.items() if isinstance(info, dict)
            }

    # ------------------------------------------------------------------
    # Test / diagnostic hooks
    # ------------------------------------------------------------------

    def known_devices(self) -> dict[str, dict[str, Any]]:
        """Return a copy of the persisted known-device cache."""
        return {sn: dict(info) for sn, info in self._known.items()}

    async def async_initialize(self) -> None:
        """Load persistence before the first scan."""
        await self._async_load_known()


__all__ = [
    "LinkBridge",
    "SdkRuntime",
    "async_get_runtime",
    "async_reset_runtime",
    "_LAST_BRIDGE",
]
