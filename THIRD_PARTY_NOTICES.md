# Third-party notices

## Huawei HiLink bridge SDK

HA LinkBridge bundles the following unmodified binary assets:

| File | SHA-256 | Size |
| --- | --- | --- |
| `custom_components/ha_linkbridge/sdk/amd64/libhilink_bridge.so` | `0579e6f3cee0320d1533e5a96cc6d72a065a43050eff4edcb7afd6a9a52c7b58` | 2,383,384 bytes |
| `custom_components/ha_linkbridge/sdk/aarch64/libhilink_bridge.so` | `85ba2875c46bfa610e263d92952f8ec3f23b9765a70b6b106fecc157de9ec1e0` | 9,866,752 bytes |
| `custom_components/ha_linkbridge/sdk/config/hilink.cfg` | upstream file | 47 bytes |
| `custom_components/ha_linkbridge/sdk/config/hilink_bak.cfg` | upstream file | 47 bytes |

Source: <https://github.com/Wangxiaokang666-666/ha_hwhomebridge>

The upstream repository is distributed under the Apache License 2.0. The
binary is loaded through `ctypes` as an opaque SDK; HA LinkBridge does not
contain or claim authorship of the SDK source. The binary is included so that
users can install the integration through HACS without a separate build step.

The SDK is Linux-only (glibc). Home Assistant OS users may need the `gcompat`
package on musl-based images; Debian/Ubuntu based HA containers work as-is.

## No affiliation

This is an independent community project. It is not affiliated with, endorsed
by, or supported by Huawei Technologies Co., Ltd. or Xiaomi Corporation.
