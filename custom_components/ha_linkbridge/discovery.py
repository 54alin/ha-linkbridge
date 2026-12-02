"""Pure discovery rules for HA LinkBridge.

The functions in this module deliberately avoid importing Home Assistant so
they can be unit-tested without a running HA instance. The integration layer
builds :class:`EntityCandidate` objects from the registries and passes them
through :func:`filter_candidates`.
"""

from __future__ import annotations

from collections.abc import Iterable

from .const import SUPPORTED_DOMAINS
from .models import EntityCandidate, Product, product_for_domain


def is_xiaomi_home(platform: str | None, config_entry_domain: str | None) -> bool:
    """Return True when an entity originates from the Xiaomi Home integration."""
    return platform == "xiaomi_home" or config_entry_domain == "xiaomi_home"


def is_primary_control(candidate: EntityCandidate) -> bool:
    """Return True for normal, user-facing control entities.

    Xiaomi Home exposes device settings (child lock, indicator light, timer,
    ...) as config/diagnostic entities. They are not physical switches and
    must not be exposed to Huawei as separate devices.
    """
    if candidate.disabled:
        return False
    return candidate.entity_category is None


def is_eligible(candidate: EntityCandidate) -> bool:
    """Return True when a candidate should be bridged."""
    if candidate.domain not in SUPPORTED_DOMAINS:
        return False
    if product_for_domain(candidate.domain) is None:
        return False
    if not is_xiaomi_home(candidate.platform, candidate.config_entry_domain):
        return False
    return is_primary_control(candidate)


def filter_candidates(
    candidates: Iterable[EntityCandidate],
    configured_entities: Iterable[str] | None,
) -> list[EntityCandidate]:
    """Return eligible candidates, optionally restricted to a user selection.

    ``configured_entities is None`` means automatic mode: bridge every eligible
    entity. An empty iterable means the user explicitly deselected everything.
    """
    eligible = [candidate for candidate in candidates if is_eligible(candidate)]
    if configured_entities is None:
        return eligible

    allowed = set(configured_entities)
    return [candidate for candidate in eligible if candidate.entity_id in allowed]


def product_for(candidate: EntityCandidate) -> Product:
    """Return the Huawei product for a candidate, raising for unsupported ones."""
    product = product_for_domain(candidate.domain)
    if product is None:
        raise ValueError(f"unsupported domain: {candidate.domain}")
    return product
