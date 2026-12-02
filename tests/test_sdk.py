"""Tests for SDK platform resolution and packaging."""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest
from custom_components.ha_linkbridge.sdk import HilinkSdk, SdkUnavailable, _write_c_string


def test_non_linux_is_rejected() -> None:
    with pytest.raises(SdkUnavailable) as err:
        HilinkSdk.resolve_platform(machine="x86_64", system="win32")
    assert err.value.reason == "unsupported_os"


def test_unknown_architecture_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(SdkUnavailable) as err:
        HilinkSdk.resolve_platform(machine="mips", system="linux", sdk_root=tmp_path)
    assert err.value.reason == "unsupported_arch"


def test_resolve_amd64_and_aarch64(tmp_path: Path) -> None:
    for arch in ("amd64", "aarch64"):
        directory = tmp_path / arch
        directory.mkdir()
        (directory / "libhilink_bridge.so").write_bytes(b"not-a-real-library")
    amd64, amd64_path = HilinkSdk.resolve_platform(
        machine="x86_64", system="linux", sdk_root=tmp_path
    )
    aarch64, aarch64_path = HilinkSdk.resolve_platform(
        machine="aarch64", system="linux", sdk_root=tmp_path
    )
    assert amd64 == "amd64"
    assert amd64_path == tmp_path / "amd64" / "libhilink_bridge.so"
    assert aarch64 == "aarch64"
    assert aarch64_path == tmp_path / "aarch64" / "libhilink_bridge.so"


def test_missing_library_has_clear_reason(tmp_path: Path) -> None:
    with pytest.raises(SdkUnavailable) as err:
        HilinkSdk.resolve_platform(machine="x86_64", system="linux", sdk_root=tmp_path)
    assert err.value.reason == "sdk_missing"


def test_bundled_assets_exist() -> None:
    root = Path(__file__).resolve().parents[1] / "custom_components" / "ha_linkbridge" / "sdk"
    assert (root / "amd64" / "libhilink_bridge.so").is_file()
    assert (root / "aarch64" / "libhilink_bridge.so").is_file()
    assert (root / "config" / "hilink.cfg").is_file()
    assert (root / "config" / "hilink_bak.cfg").is_file()


def test_write_c_string_never_splits_utf8() -> None:
    buffer = ctypes.create_string_buffer(5)
    _write_c_string(ctypes.addressof(buffer), "你好世界", 5)
    raw = bytes(buffer)
    assert raw.endswith(b"\0")
    assert raw.rstrip(b"\0").decode("utf-8") == "你"
    assert len(raw.rstrip(b"\0")) <= 4


def test_write_c_string_handles_null_pointer() -> None:
    _write_c_string(None, "ignored", 10)

