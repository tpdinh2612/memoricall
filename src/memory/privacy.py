"""Focused Memory boundary guard; NLP remains responsible for full PII detection."""

import re
from typing import Any

# Includes formatted phone/account/CCCD digit sequences. Numeric prices remain numeric.
SENSITIVE = re.compile(
    r"(?<!\w)(?:\+?84|0)(?:[ .-]?\d){9,10}(?!\w)|(?<!\w)\d(?:[ .-]?\d){8,18}(?!\w)"
)
UUID_TOKEN = re.compile(
    r"(\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b)"
)
PRIVATE_KEYS = {
    "phone",
    "customer_phone",
    "zalo_id",
    "fb_id",
    "address",
    "customer_name",
    "name",
    "identities",
    "candidates",
    "sessions",
    "internal_price",
    "cost_price",
}
PUBLIC_TOOL_NAMES = {
    "crm.get_customer",
    "catalog.search",
    "inventory.check",
    "pricing.get_quote",
    "order.create",
    "order.status",
    "order.update",
    "schedule.callback",
    "handoff.transfer",
    "memory.read",
    "memory.write",
}


def redact_text(value: str) -> str:
    # Harness UUIDs can contain long all-digit groups separated by hyphens.
    # Split on complete UUIDs rather than weakening checks on formatted PII text.
    return "".join(
        part if index % 2 else SENSITIVE.sub("[REDACTED]", part)
        for index, part in enumerate(UUID_TOKEN.split(value))
    )


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {
            key: (
                item
                if key == "name" and isinstance(item, str) and item in PUBLIC_TOOL_NAMES
                else "[REDACTED]"
                if key in PRIVATE_KEYS
                else redact(item)
            )
            for key, item in value.items()
        }
    return value


def require_safe(value: Any) -> None:
    """Reject rather than persist unmasked free text. Errors never echo the input."""
    if isinstance(value, str) and redact_text(value) != value:
        raise ValueError("PII_UNMASKED")
    if isinstance(value, list):
        for item in value:
            require_safe(item)
    if isinstance(value, dict):
        for key, item in value.items():
            # `name` is also the public tool name in the strict ToolState model.
            if key in PRIVATE_KEYS - {"name"}:
                raise ValueError("PII_UNMASKED")
            require_safe(item)
