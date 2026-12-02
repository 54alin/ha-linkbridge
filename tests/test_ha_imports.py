"""Smoke-test the Home Assistant import path without launching Home Assistant.

This test is skipped when Home Assistant is not installed. CI installs only the
lightweight test tools, so the pure-logic tests remain the required gate; the
project's local `.venv` and the optional HA smoke job exercise these imports.
"""

from __future__ import annotations

import importlib

import pytest

pytest.importorskip("homeassistant")

MODULES = [
    "custom_components.ha_linkbridge",
    "custom_components.ha_linkbridge.bridge",
    "custom_components.ha_linkbridge.config_flow",
    "custom_components.ha_linkbridge.sensor",
    "custom_components.ha_linkbridge.binary_sensor",
    "custom_components.ha_linkbridge.button",
    "custom_components.ha_linkbridge.diagnostics",
]


def test_ha_modules_import() -> None:
    for module in MODULES:
        importlib.import_module(module)
