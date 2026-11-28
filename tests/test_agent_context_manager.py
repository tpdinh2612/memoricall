"""Keep current task state while limiting model context to relevant history."""

import json

from src.agent.context_manager import MAX_PROMPT_CHARS, build_turn_context
from src.agent.query_routing import fallback_route


def test_context_keeps_order_state_and_bounded_recent_history():
    history = [{"customer": f"c{i}", "agent": f"a{i}"} for i in range(12)]
    episodes = [{"date": f"2026-11-{i:02d}", "summary": "prior" * 200}
                for i in range(1, 6)]
    result = build_turn_context(
        safe_text="OK em", route=fallback_route("OK em"), input_mode="text",
        history=history, profile_facts={"room_area_m2": "25"}, episodes=episodes,
        confirm_order=True, delivery_address_supplied=True, now="2026-11-27T10:00:00+07:00",
    )
    assert result["customer_text"] == "OK em"
    assert result["order_confirmation_supplied"] is True
    assert result["delivery_address_supplied"] is True
    assert result["previous_turns"][0]["customer"] == "c8"
    assert len(result["memory_episodes"]) == 3
    assert len(json.dumps(result, ensure_ascii=False)) <= MAX_PROMPT_CHARS
