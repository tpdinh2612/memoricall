"""Select bounded, already projected context for one response model call."""

from __future__ import annotations

import json
from typing import Any


MAX_PROMPT_CHARS = 16_000


def build_turn_context(*, safe_text: str, route: Any, input_mode: str,
                       history: list[dict[str, Any]], profile_facts: dict[str, str],
                       episodes: list[dict[str, Any]], confirm_order: bool,
                       delivery_address_supplied: bool, now: str) -> dict[str, Any]:
    """Keep current intent and order state while pruning old conversation context.

    The character limit is an operational guard, not a claim of exact provider tokens.
    """
    context: dict[str, Any] = {
        "time": now,
        "input_mode": input_mode,
        "customer_text": safe_text,
        "normalized_query": route.normalized_query,
        "rewritten_query": route.rewritten_query,
        "classified_intent": route.intent,
        "previous_turns": [
            {"customer": str(turn.get("customer", ""))[:500],
             "agent": str(turn.get("agent", ""))[:500]}
            for turn in history[-4:]
        ],
        "profile_facts": dict(list(profile_facts.items())[:12]),
        "memory_episodes": [
            {"date": str(episode.get("date", ""))[:20],
             "summary": str(episode.get("summary", ""))[:600]}
            for episode in episodes[:3]
        ],
        "is_returning": bool(history or episodes),
        "order_confirmation_supplied": confirm_order,
        "delivery_address_supplied": delivery_address_supplied,
    }
    while len(json.dumps(context, ensure_ascii=False)) > MAX_PROMPT_CHARS:
        if context["memory_episodes"]:
            context["memory_episodes"].pop()
        elif len(context["previous_turns"]) > 1:
            context["previous_turns"].pop(0)
        elif context["profile_facts"]:
            context["profile_facts"].pop(next(iter(context["profile_facts"])))
        else:
            raise ValueError("CONTEXT_TOO_LARGE")
    return context
