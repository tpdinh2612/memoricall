"""Conservative internal resolver. Does not change the raw BTC CRM tool."""

from __future__ import annotations

import re
from collections.abc import Callable

from src.memory.models import IdentityRequest, IdentityResult, Namespace

Lookup = Callable[[Namespace, str, str], set[str]]


def normalize_phone(value: str) -> str:
    # Accept canonical number and explicit VN country prefix, not fuzzy repair.
    number = value.strip()
    if number.startswith("+84"):
        number = "0" + number[3:]
    elif number.startswith("84") and len(number) == 11:
        number = "0" + number[2:]
    if not re.fullmatch(r"0[0-9]{9}", number):
        raise ValueError("invalid phone")
    return number


def resolve_identity(request: IdentityRequest, lookup: Lookup) -> IdentityResult:
    matches, unknown = [], []
    supplied = False
    for kind in ("phone", "zalo_id", "fb_id"):
        value = getattr(request, kind)
        if value is None:
            continue
        supplied = True
        if not value or value != value.strip() or len(value) > 200:
            return IdentityResult(status="invalid", reason="invalid_input")
        if kind == "phone":
            try:
                value = normalize_phone(value)
            except ValueError:
                return IdentityResult(status="invalid", reason="invalid_input")
        hits = lookup(request.namespace, kind, value)
        if hits:
            matches.append(hits)
        else:
            unknown.append(kind)
    if not supplied:
        return IdentityResult(status="invalid", reason="invalid_input")
    if not matches:
        return IdentityResult(status="not_found", reason="no_match", unlinked_kinds=unknown)
    candidates = sorted(set.union(*matches))
    if not set.intersection(*matches):
        return IdentityResult(
            status="conflict",
            candidate_ids=candidates,
            reason="identifiers_disagree",
            unlinked_kinds=unknown,
        )
    if len(candidates) > 1:
        return IdentityResult(
            status="ambiguous",
            candidate_ids=candidates,
            reason="multiple_matches",
            unlinked_kinds=unknown,
        )
    # A new identifier alongside a known one is not proof of account ownership.
    if unknown:
        return IdentityResult(
            status="not_found", reason="unlinked_identity", unlinked_kinds=unknown
        )
    return IdentityResult(status="resolved", customer_id=candidates[0], reason="unique_match")
