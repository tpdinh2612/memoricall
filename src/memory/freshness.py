"""Read-time freshness, with explicit internal TTL settings rather than a global expiry."""

from datetime import datetime, timedelta
from typing import Annotated

from pydantic import Field

from src.memory.models import Contract, Fact, FactKey


class FreshnessConfig(Contract):
    fact_ttl_days: dict[FactKey, Annotated[int, Field(ge=1)]] = Field(
        default_factory=lambda: {
            "budget_vnd": 30,
            "room_area_m2": 180,
            "has_children": 180,
            "size": 30,
            "color": 30,
            "blocker": 30,
            "selected_product": 30,
        }
    )
    history_warning_days: int = Field(default=180, ge=1)


def fresh_facts(
    facts: list[Fact], as_of: datetime, config: FreshnessConfig
) -> tuple[list[Fact], list[str]]:
    if as_of.utcoffset() is None:
        raise ValueError("AS_OF_TIMEZONE_REQUIRED")
    current = []
    warnings = []
    for fact in facts:
        ttl = config.fact_ttl_days.get(fact.key)
        valid = (
            fact.status not in ("pending", "stale")
            and fact.valid_from <= as_of
            and (fact.valid_to is None or fact.valid_to > as_of)
        )
        if not valid or fact.observed_at > as_of:
            warnings.append(f"invalid_fact:{fact.key}")
        elif ttl is not None and as_of - fact.observed_at >= timedelta(days=ttl):
            warnings.append(f"stale_fact:{fact.key}:confirm_again")
        elif fact.key in ("order_id", "payment"):
            warnings.append(f"business_fact:{fact.key}:refresh_from_tool")
        else:
            current.append(fact)
    return current, warnings
