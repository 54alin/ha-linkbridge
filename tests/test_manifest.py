"""Packaging metadata tests."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "ha_linkbridge"


def load(name: str) -> dict:
    return json.loads((COMPONENT / name).read_text(encoding="utf-8"))


def test_manifest_is_valid_for_hacs() -> None:
    manifest = load("manifest.json")
    assert manifest["domain"] == "ha_linkbridge"
    assert manifest["name"] == "HA LinkBridge"
    assert manifest["version"] == "0.1.0"
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "hub"
    assert manifest["iot_class"] == "cloud_push"
    assert manifest["after_dependencies"] == ["xiaomi_home"]
    assert manifest["requirements"] == []
    assert manifest["codeowners"] == ["@54alin"]


def test_hacs_metadata() -> None:
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs["name"] == "HA LinkBridge"
    assert hacs["render_readme"] is True
    assert hacs["content_in_root"] is False


def test_translations_cover_config_and_entities() -> None:
    for filename in ("strings.json", "translations/en.json", "translations/zh-Hans.json"):
        data = load(filename)
        assert "config" in data
        assert "options" in data
        assert "entity" in data
        assert "user" in data["config"]["step"]
        assert "pairing_pin" in data["entity"]["sensor"]
        assert "gateway_online" in data["entity"]["binary_sensor"]
        assert "new_pairing_pin" in data["entity"]["button"]


def test_license_and_third_party_notice_exist() -> None:
    assert (ROOT / "LICENSE").is_file()
    notice = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "0579e6f3" in notice
    assert "85ba2875" in notice
    assert "Apache" in notice


def test_no_reference_to_other_workspaces() -> None:
    """The project must be standalone and not reference other HA installations."""
    forbidden = ("HA-HuaweiHomeBridge", "Huawei HiLink Bridge", "HiLink Bridge")
    for path in ROOT.rglob("*"):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if {".venv", "venv", ".ruff_cache", ".pytest_cache"} & set(path.parts):
            continue
        if path == Path(__file__).resolve():
            continue
        if path.suffix in {".so", ".png", ".ico", ".jpg", ".webp"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for needle in forbidden:
            assert needle not in text, f"{needle!r} found in {path}"
