"""Constants for the HA LinkBridge integration."""

from __future__ import annotations

DOMAIN = "ha_linkbridge"
NAME = "HA LinkBridge"
VERSION = "0.1.0"
MANUFACTURER = "ha-linkbridge"

# Only entities created by the Xiaomi Home integration are bridged.
SOURCE_INTEGRATION = "xiaomi_home"

# Huawei HiLink SDK built-in product profiles.
#
# The SDK exposes eight internal profiles through HilinkGetBrgSvcInfo().
# OnTypeCheckCB() returns the zero-based index of the profile, therefore the
# product id and the index are not the same value.
PID_SWITCH = "002"
PID_ACTUATOR = "008"

SDK_INDEX_SWITCH = 1  # PID 002, profile index 1
SDK_INDEX_ACTUATOR = 7  # PID 008, profile index 7

# The only HiLink service used by this project. Both profiles expose a
# switch service with an "on" characteristic; fan and climate are therefore
# intentionally reduced to on/off.
HILINK_SERVICE = "switch"
HILINK_CHARACTERISTIC = "on"

SUPPORTED_DOMAINS = ("switch", "fan", "climate")

# HiLink device status values passed to HilinkSyncBrgDevStatus().
STATUS_OFFLINE = 0
STATUS_ONLINE = 1
STATUS_DELETE = 2
STATUS_ADD = 3

CONF_ENTITIES = "entities"
CONF_AUTO_DISCOVERY = "auto_discovery"

GATEWAY_IDENTIFIER = "gateway"

# Pairing PIN lifetime. The PIN is intentionally short-lived and is never
# persisted; a new one is generated at every start.
PIN_LENGTH = 8
PIN_TTL_SECONDS = 600

DEFAULT_RESCAN_SECONDS = 300
ONLINE_RESYNC_DELAY_SECONDS = 10

SIGNAL_UPDATE = f"{DOMAIN}_update"
