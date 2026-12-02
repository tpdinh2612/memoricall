"""Exercise the actual streaming runtime model and tool schema with synthetic input."""

from __future__ import annotations

import json
import os
import re
import sys
import argparse

from dotenv import dotenv_values

from src.agent.live_system import ModelConfig, NativeToolModel
from src.rag.config import ROOT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1)
    args = parser.parse_args()
    if not 1 <= args.count <= 10:
        parser.error("--count must be between 1 and 10")
    values = dotenv_values(ROOT / ".env")
    key = values.get("OPENAI_API_KEY")
    if not key:
        print(json.dumps({"stage": "runtime_agent_provider", "status": "FAIL",
                          "detail": "OPENAI_API_KEY missing"}))
        return 2
    os.environ["LLM_PROVIDER"] = "openai"
    os.environ["OPENAI_API_KEY"] = key
    os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    os.environ["M1_EVAL_MODE"] = "1"
    os.environ["LLM_STREAM_METRICS"] = "true"
    completed = 0
    called: list[str] = []
    status, detail = "PASS", "streaming runtime response completed"
    for _ in range(args.count):
        model = NativeToolModel(ModelConfig.from_env("openai", "gpt-5-nano"))
        try:
            context = {"query": "Chào bạn, hãy trả lời một câu ngắn để kiểm tra.",
                       "recent_turns": [], "active_intent": None, "entities": {}}
            route = model.process_query(context)
            if not isinstance(route, dict) or not {
                    "normalized_query", "rewritten_query", "intent", "path", "entities"
            }.issubset(route):
                raise RuntimeError("QUERY_PROCESSOR_SCHEMA_MISMATCH")
            answer, _trace = model.run(
                json.dumps({"time": "2026-12-02", "input_mode": "text",
                            "customer_text": "Chào bạn, hãy trả lời một câu ngắn để kiểm tra.",
                            "normalized_query": "Chào bạn", "rewritten_query": "Chào bạn",
                            "classified_intent": "greeting", "previous_turns": [],
                            "profile_facts": {}, "memory_episodes": [],
                            "is_returning": False, "order_confirmation_supplied": False,
                            "delivery_address_supplied": False,
                            "business_tool_instructions": "Use tools only when needed."},
                           ensure_ascii=False),
                lambda name, _args: (called.append(name) or {"status": "synthetic_ok",
                                                            "items": []}),
            )
            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError("EMPTY_RUNTIME_ANSWER")
            completed += 1
        except Exception as exc:
            message = str(exc)
            safe = re.search(r"LLM API HTTP \d{3} [A-Za-z0-9_=.:\[\]-]+(?: [A-Za-z0-9_=.:\[\]-]+)*",
                             message)
            status, detail = "FAIL", safe.group(0) if safe else type(exc).__name__
            break
        finally:
            model.client.close()
    print(json.dumps({"stage": "runtime_agent_provider", "status": status,
                      "provider": "openai", "model": "gpt-5-nano",
                      "requested_calls": args.count, "completed_calls": completed,
                      "stream_metrics": True, "tool_names": called,
                      "response_nonempty": bool(status == "PASS"), "detail": detail}))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
