# Architecture

HA LinkBridge is deliberately small: three HA domains, two Huawei PID profiles
and one HiLink service (`switch` / `on`). The design keeps all Huawei-specific
state in one runtime object and all blocking native work on dedicated threads.

## Data flow

```text
HA entity registry                     Huawei HiLink SDK
        │                                      │
        │  _collect_candidates()               │  OnTypeCheckCB(sn)
        │  filter_candidates()                 │  OnGetRoomInfoCB(sn)
        ▼                                      │  OnGetCharStateCB(sn, svc)
  LinkBridge                                  │  OnDevStatusCB(sn, svc)
   ├─ BridgeDevice (one per entity)  ◄────────┤  OnPyActionCB(sn, payload)
   ├─ power cache (RLock)                     │
   ├─ UpdateHAStatus {"on": 0|1}  ───────────►│
   └─ HilinkSyncBrgDevStatus     ───────────►│
                                              │
HA switch/fan/climate services  ◄─────────────┘
```

## Lifecycle

1. **Config entry setup** — `LinkBridge.async_start()` generates a PIN, obtains
   the process-wide `SdkRuntime`, loads `libhilink_bridge.so`, starts `main()`
   and registers ctypes callbacks.
2. **HA startup** — if HA is still starting, discovery is deferred to
   `EVENT_HOMEASSISTANT_STARTED`; setup itself never blocks the startup event.
3. **Discovery** — the entity registry is scanned for `xiaomi_home` entities in
   `switch`, `fan` and `climate`, excluding disabled and config/diagnostic
   entities. Options may restrict the result to an explicit selection.
4. **Registration** — each selected entity gets a deterministic `LB...` SN and
   a `BridgeDevice`. New SNs are sent as `ADD` then `ONLINE`; known SNs only get
   `ONLINE`. Device name and room are served from cached metadata.
5. **State sync** — `EVENT_STATE_CHANGED` updates the cached power value and
   queues `UpdateHAStatus`. Climate `off` maps to 0; every other HVAC mode maps
   to 1.
6. **Control** — `OnPyActionCB` parses `{"on": 1}` (or nested/string variants)
   and schedules an HA service call. Switch/fan use `turn_on`/`turn_off`;
   climate picks an explicit non-off mode from `hvac_modes` and calls
   `climate.set_hvac_mode`, falling back to `turn_on`/`turn_off` only when
   `set_hvac_mode` is rejected.
7. **Reload** — unload reports every device offline, clears callbacks and keeps
   the SDK process alive. Setup re-registers callbacks and reconciles devices.
8. **Removal** — every known SN gets `DELETE`, the native queue drains, then
   `exit_brg()` runs and `.storage/ha_linkbridge/` is removed. A restart is
   required before re-adding because the SDK is a process singleton.

## Threading

| Context | Allowed work |
| --- | --- |
| HA event loop | registry access, service calls, state cache updates |
| `NativeExecutor._sdk` | `HilinkSyncBrgDevStatus`, `UpdateHAStatus`, `main`, `exit_brg` |
| `NativeExecutor._callback` | callback bodies that call `HILINK_GetDevStatus()` |
| SDK callback thread | decode, cache read, `call_soon_threadsafe` only |

`UpdateHAStatus` and `HilinkSyncBrgDevStatus` can block on a native,
non-recursive mutex. A single FIFO worker preserves ordering and keeps the HA
event loop responsive. Callback bodies use a second worker so a slow callback
cannot starve device registration.

## Persistence

| Path | Contents |
| --- | --- |
| `.storage/ha_linkbridge.<entry_id>.known` | SN → entity/unique id/name cache |
| `.storage/ha_linkbridge/device_ac` | 48-byte SDK account credential |
| `.storage/ha_linkbridge/*.cfg` | SDK runtime configuration |
| Config entry options | explicit entity selection, if configured |

The pairing PIN is intentionally **not** persisted.

## Discovery rules

```text
domain ∈ {switch, fan, climate}
AND platform == xiaomi_home OR config_entry.domain == xiaomi_home
AND disabled_by is None
AND entity_category is None
AND entity_id ∈ options["entities"] (when the option is present)
```

`entity_category is None` prevents child lock, indicator light and timer
switches from being exposed as separate physical devices. Users who need such
an entity can create a template switch with no category and select it.

## Product mapping

| HA domain | PID | SDK profile index | HA action |
| --- | --- | --- | --- |
| switch | 002 | 1 | `switch.turn_on/off` |
| fan | 008 | 7 | `fan.turn_on/off` |
| climate | 008 | 7 | `climate.turn_on/off`, fallback `set_hvac_mode` |

The index is what `OnTypeCheckCB` must return. It is not the PID string; this
is a common source of “device type not found” errors.
