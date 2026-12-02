# Troubleshooting

## Collect logs first

```yaml
logger:
  default: warning
  logs:
    custom_components.ha_linkbridge: debug
```

Restart HA, reproduce the issue, then look for:

- `Loading HiLink SDK`
- `HiLink SDK main() returned`
- `Bridging <entity> as <domain> (PID ..., SN ...)`
- `HiLink bridge status=... device_status=...`
- `HilinkSyncBrgDevStatus` / `UpdateHAStatus` warnings
- `Failed to turn on/off`

## Unsupported platform

The SDK is a Linux shared library. The config flow aborts with
`unsupported_os` on Windows/macOS and `unsupported_arch` on anything other than
amd64/aarch64.

On Alpine/musl HA containers install `gcompat`; Debian/Ubuntu containers need
no extra step.

## PIN rejected

- PINs expire after 10 minutes.
- Every HA restart generates a new PIN.
- Generate a new PIN from **Configure → Show pairing PIN** or the button.
- Make sure the Huawei App is adding an **HA gateway**, not a Xiaomi device.

## Gateway offline

- Verify outbound HTTPS/MQTT access from the HA host; no inbound port is needed.
- Check that only one HA-to-Huawei bridge is running.
- Remove the old gateway in Huawei Smart Life and pair again.
- Check the `gateway_sn` sensor: an empty SN means the SDK has not initialised.

## Entity missing

- The entity must belong to `xiaomi_home`; `xiaomi_miot` is intentionally not
  supported.
- The domain must be `switch`, `fan` or `climate`.
- Disabled entities and `config`/`diagnostic` entities are skipped.
- In explicit-selection mode, new entities are not auto-added; tick them in
  **Manage bridged entities**.
- Run **Rescan devices** and check the `Bridging ...` log line.

## State does not update

- Confirm the source entity changes in HA Developer Tools → States.
- Climate entities must report `off` or a normal HVAC mode; `unknown` and
  `unavailable` are treated as offline.
- If `UpdateHAStatus` logs a non-zero return code, the SDK rejected the
  service/characteristic id. This project only uses `switch` / `on`.

## HA becomes unresponsive during startup or pairing

This was a known problem in early bridge implementations: native calls were
made on the event loop while the SDK held its internal mutex. HA LinkBridge
queues every blocking call on a dedicated worker. If the queue warning appears,
the SDK is taking a long time to batch-bind; HA itself should remain responsive.

## Removing and re-adding

Deleting the config entry calls `exit_brg()`, which is not re-entrant. Restart
Home Assistant before adding the integration again.

## Reset local state

Stop HA and remove:

```text
config/.storage/ha_linkbridge.<entry_id>.known
config/.storage/ha_linkbridge/device_ac
config/.storage/ha_linkbridge/*.cfg
```

Then remove and re-add the integration. Deleting `device_ac` creates a new SDK
account credential; existing cloud bindings may need to be removed from Huawei
Smart Life first.
