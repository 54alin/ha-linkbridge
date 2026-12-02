"""Tests for pure discovery filtering."""

from __future__ import annotations

from custom_components.ha_linkbridge.discovery import (
    filter_candidates,
    is_eligible,
    is_primary_control,
    is_xiaomi_home,
)
from custom_components.ha_linkbridge.models import EntityCandidate


def candidate(
    entity_id: str = "switch.demo",
    domain: str = "switch",
    platform: str = "xiaomi_home",
    config_entry_domain: str | None = "xiaomi_home",
    *,
    disabled: bool = False,
    category: str | None = None,
) -> EntityCandidate:
    return EntityCandidate(
        entity_id=entity_id,
        domain=domain,
        platform=platform,
        config_entry_domain=config_entry_domain,
        unique_id=f"unique_{entity_id}",
        name="Demo",
        disabled=disabled,
        entity_category=category,
    )


def test_source_detection_accepts_platform_or_config_entry() -> None:
    assert is_xiaomi_home("xiaomi_home", None)
    assert is_xiaomi_home("other", "xiaomi_home")
    assert not is_xiaomi_home("xiaomi_miot", "xiaomi_miot")
    assert not is_xiaomi_home(None, None)


def test_only_switch_fan_climate_from_xiaomi_home_are_eligible() -> None:
    assert is_eligible(candidate(domain="switch"))
    assert is_eligible(candidate(domain="fan", entity_id="fan.demo"))
    assert is_eligible(candidate(domain="climate", entity_id="climate.demo"))
    assert not is_eligible(candidate(domain="light", entity_id="light.demo"))
    assert not is_eligible(candidate(platform="xiaomi_miot", config_entry_domain="xiaomi_miot"))


def test_config_entities_are_not_bridged() -> None:
    entity = candidate(category="config")
    assert not is_primary_control(entity)
    assert not is_eligible(entity)


def test_disabled_entities_are_not_bridged() -> None:
    assert not is_eligible(candidate(disabled=True))


def test_automatic_mode_returns_every_eligible_entity() -> None:
    items = [
        candidate("switch.one"),
        candidate("fan.two", domain="fan"),
        candidate("light.three", domain="light"),
        candidate("switch.four", platform="other", config_entry_domain="other"),
    ]
    result = filter_candidates(items, None)
    assert [item.entity_id for item in result] == ["switch.one", "fan.two"]


def test_explicit_selection_restricts_result() -> None:
    items = [candidate("switch.one"), candidate("switch.two")]
    result = filter_candidates(items, ["switch.two"])
    assert [item.entity_id for item in result] == ["switch.two"]


def test_explicit_empty_selection_bridges_nothing() -> None:
    items = [candidate("switch.one"), candidate("switch.two")]
    assert filter_candidates(items, []) == []
