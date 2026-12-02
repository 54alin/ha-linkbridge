"""Tests for product mapping and deterministic device identifiers."""

from __future__ import annotations

import hashlib

from custom_components.ha_linkbridge.const import PID_ACTUATOR, PID_SWITCH
from custom_components.ha_linkbridge.discovery import product_for_domain
from custom_components.ha_linkbridge.models import BridgeDevice, make_sn


def test_switch_uses_pid_002() -> None:
    product = product_for_domain("switch")
    assert product is not None
    assert product.pid == PID_SWITCH == "002"
    assert product.sdk_index == 1


def test_fan_and_climate_use_pid_008() -> None:
    for domain in ("fan", "climate"):
        product = product_for_domain(domain)
        assert product is not None
        assert product.pid == PID_ACTUATOR == "008"
        assert product.sdk_index == 7


def test_unknown_domain_has_no_product() -> None:
    assert product_for_domain("light") is None
    assert product_for_domain("sensor") is None


def test_sn_is_stable_and_has_expected_shape() -> None:
    first = make_sn("xiaomi_home:abc123")
    second = make_sn("xiaomi_home:abc123")
    other = make_sn("xiaomi_home:abc124")
    expected_digest = hashlib.sha256(b"xiaomi_home:abc123").hexdigest().upper()

    assert first == second
    assert first != other
    assert first == f"LB{expected_digest[:14]}"
    assert len(first) == 16
    assert first.startswith("LB")
    assert first[2:].isalnum()


def test_bridge_device_thread_safe_fields() -> None:
    product = product_for_domain("switch")
    assert product is not None
    device = BridgeDevice(
        sn="LB00000000000000",
        entity_id="switch.demo",
        domain="switch",
        product=product,
        name="Demo",
    )
    assert device.get_power() == 0
    device.set_power(1)
    assert device.get_power() == 1
    device.set_online(True)
    assert device.get_online() is True
    device.remember_mode("cool")
    assert device.get_last_active_mode() == "cool"
    device.remember_mode("off")
    assert device.get_last_active_mode() == "cool"
