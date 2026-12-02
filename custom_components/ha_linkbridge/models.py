"""Data models and product mapping for HA LinkBridge."""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field

from .const import (
    HILINK_CHARACTERISTIC,
    HILINK_SERVICE,
    PID_ACTUATOR,
    PID_SWITCH,
    SDK_INDEX_ACTUATOR,
    SDK_INDEX_SWITCH,
)


@dataclass(frozen=True, slots=True)
class Product:
    """A Huawei HiLink built-in product profile used by the bridge."""

    pid: str
    sdk_index: int
    label: str
    source_domain: str

    @property
    def service(self) -> str:
        """Return the HiLink service id."""
        return HILINK_SERVICE

    @property
    def characteristic(self) -> str:
        """Return the HiLink characteristic that carries on/off state."""
        return HILINK_CHARACTERISTIC


PRODUCT_SWITCH = Product(
    pid=PID_SWITCH,
    sdk_index=SDK_INDEX_SWITCH,
    label="HiLink switch (PID 002)",
    source_domain="switch",
)
PRODUCT_ACTUATOR = Product(
    pid=PID_ACTUATOR,
    sdk_index=SDK_INDEX_ACTUATOR,
    label="HiLink on/off actuator (PID 008)",
    source_domain="fan/climate",
)

PRODUCT_BY_DOMAIN: dict[str, Product] = {
    "switch": PRODUCT_SWITCH,
    "fan": PRODUCT_ACTUATOR,
    "climate": PRODUCT_ACTUATOR,
}


def product_for_domain(domain: str) -> Product | None:
    """Return the Huawei product profile for a Home Assistant domain."""
    return PRODUCT_BY_DOMAIN.get(domain)


@dataclass(slots=True)
class EntityCandidate:
    """A Home Assistant entity that may be exposed to Huawei HiLink."""

    entity_id: str
    domain: str
    platform: str
    config_entry_domain: str | None
    unique_id: str | None
    name: str
    device_id: str | None = None
    area_name: str = ""
    area_id: str | None = None
    manufacturer: str = ""
    model: str = ""
    disabled: bool = False
    entity_category: str | None = None

    @property
    def source_key(self) -> str:
        """Return a stable key for SN generation.

        Registry unique ids are stable across entity renames. Fall back to the
        entity id when an integration does not provide one.
        """
        return f"{self.platform}:{self.unique_id or self.entity_id}"

    @property
    def product(self) -> Product | None:
        """Return the Huawei product profile for this entity."""
        return product_for_domain(self.domain)


def make_sn(source_key: str) -> str:
    """Build a deterministic 16 character HiLink SN.

    Prefixing the SHA-256 digest makes the SN stable for the lifetime of an
    entity, so the Huawei cloud binding survives Home Assistant restarts.
    """
    digest = hashlib.sha256(source_key.encode("utf-8")).hexdigest().upper()
    return f"LB{digest[:14]}"


@dataclass(slots=True)
class BridgeDevice:
    """A virtual Huawei device backed by one Home Assistant entity."""

    sn: str
    entity_id: str
    domain: str
    product: Product
    name: str
    area_name: str = ""
    source_area_id: str | None = None
    source_device_id: str | None = None
    source_unique_id: str | None = None
    manufacturer: str = ""
    model: str = ""
    online: bool = False
    power: int = 0
    disabled: bool = False
    added: bool = False
    last_active_mode: str | None = None
    bridge_device_id: str | None = None
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    def get_power(self) -> int:
        """Return the cached on/off value (thread-safe)."""
        with self._lock:
            return self.power

    def set_power(self, value: int) -> None:
        """Update the cached on/off value (thread-safe)."""
        with self._lock:
            self.power = 1 if value else 0

    def set_online(self, value: bool) -> None:
        """Update the online flag (thread-safe)."""
        with self._lock:
            self.online = bool(value)

    def get_online(self) -> bool:
        """Return the online flag (thread-safe)."""
        with self._lock:
            return self.online

    def remember_mode(self, mode: str | None) -> None:
        """Remember the last active HVAC mode for a later turn-on."""
        if mode and mode not in ("off", "unknown", "unavailable"):
            with self._lock:
                self.last_active_mode = mode

    def get_last_active_mode(self) -> str | None:
        """Return the last active HVAC mode (thread-safe)."""
        with self._lock:
            return self.last_active_mode
