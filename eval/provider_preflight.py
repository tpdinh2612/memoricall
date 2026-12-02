"""Run synthetic OpenAI checks before allocating evaluation databases.

Only sends fixed, synthetic probes. Output contains stage/status/model metadata,
never credentials, prompts, provider response bodies, or tool arguments.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

import httpx
from dotenv import dotenv_values

from src.agent.live_system import ModelConfig, NativeToolModel


ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
RESPONSES_URL = "https://api.openai.com/v1/responses"


def _post(client: httpx.Client, key: str, payload: dict[str, Any]) -> dict[str, Any]:
    response = client.post(RESPONSES_URL,
                           headers={"Authorization": f"Bearer {key}"}, json=payload)
    if response.is_error:
        # Preserve actionable status without logging provider body or request data.
        raise RuntimeError(f"HTTP_{response.status_code}")
    return response.json()


def _output_text(response: dict[str, Any]) -> str:
    return "".join(part.get("text", "") for item in response.get("output", [])
                   if item.get("type") == "message"
                   for part in item.get("content", [])
                   if part.get("type") == "output_text")


def _result(stage: str, ok: bool, model: str, detail: str) -> None:
    print(json.dumps({"stage": stage, "status": "PASS" if ok else "FAIL",
                      "provider": "openai", "model": model, "detail": detail}))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", choices=("completion", "function_call",
                                                   "query_processor"),
                        default="completion")
    parser.add_argument("--through-stage", choices=("completion", "function_call",
                                                     "query_processor"),
                        default="query_processor")
    args = parser.parse_args()

    values = dotenv_values(ROOT / ".env")
    key = values.get("OPENAI_API_KEY")
    if not key:
        _result("environment", False, "gpt-5-nano", "OPENAI_API_KEY missing in .env")
        return 2
    # Match serve_text_eval.py. Do not silently select another provider/model.
    os.environ["LLM_PROVIDER"] = "openai"
    os.environ["OPENAI_API_KEY"] = key
    os.environ["OPENAI_MODEL"] = "gpt-5-nano"
    config = ModelConfig.from_env(provider="openai", model_id="gpt-5-nano")
    stages = ["completion", "function_call", "query_processor"]
    start = stages.index(args.from_stage)
    end = stages.index(args.through_stage)
    if start > end:
        parser.error("--from-stage must not follow --through-stage")

    with httpx.Client(timeout=45) as client:
        if start <= 0 <= end:
            try:
                response = _post(client, config.api_key, {
                    "model": config.model, "store": False,
                    "input": [{"role": "user", "content": "Reply with exactly: OK"}],
                })
                if "OK" not in _output_text(response):
                    raise RuntimeError("UNEXPECTED_COMPLETION_SHAPE")
            except Exception as exc:
                _result("completion", False, config.model,
                        str(exc) if str(exc).startswith("HTTP_") else type(exc).__name__)
                return 1
            _result("completion", True, config.model, "synthetic text response received")

        if start <= 1 <= end:
            try:
                response = _post(client, config.api_key, {
                    "model": config.model, "store": False,
                    "input": [{"role": "user", "content": "Call echo_probe with value probe-1."}],
                    "tools": [{"type": "function", "name": "echo_probe",
                               "description": "Return the synthetic probe value.",
                               "parameters": {"type": "object", "properties": {
                                   "value": {"type": "string"}}, "required": ["value"],
                                   "additionalProperties": False}, "strict": True}],
                    "tool_choice": {"type": "function", "name": "echo_probe"},
                })
                calls = [x for x in response.get("output", [])
                         if x.get("type") == "function_call" and
                         x.get("name") == "echo_probe"]
                if not calls or json.loads(calls[0].get("arguments", "{}")) != {
                        "value": "probe-1"}:
                    raise RuntimeError("FUNCTION_CALL_SHAPE_MISMATCH")
            except Exception as exc:
                _result("function_call", False, config.model,
                        str(exc) if str(exc).startswith("HTTP_") else type(exc).__name__)
                return 1
            _result("function_call", True, config.model,
                    "synthetic strict function call received")

        if start <= 2 <= end:
            try:
                model = NativeToolModel(config)
                result = model.process_query({
                    "current_query": "Em tìm máy lọc không khí mẫu X.",
                    "recent_turns": [], "active_intent": None,
                    "channel": "chat", "call_date": "2026-12-02",
                })
                required = {"normalized_query", "rewritten_query", "intent", "path", "entities"}
                if not isinstance(result, dict) or not required.issubset(result):
                    raise RuntimeError("QUERY_PROCESSOR_SCHEMA_MISMATCH")
                for field in ("normalized_query", "rewritten_query", "intent", "path"):
                    if not isinstance(result[field], str) or not result[field].strip():
                        raise RuntimeError("QUERY_PROCESSOR_FIELD_INVALID")
                if not isinstance(result["entities"], dict):
                    raise RuntimeError("QUERY_PROCESSOR_ENTITIES_INVALID")
            except Exception as exc:
                message = str(exc)
                safe = message if message.startswith("LLM API HTTP ") else type(exc).__name__
                if message.startswith("LLM API HTTP "):
                    safe = message.split(":", 1)[0].replace(" ", "_")
                _result("query_processor", False, config.model, safe)
                return 1
            finally:
                if "model" in locals():
                    model.client.close()
            _result("query_processor", True, config.model,
                    "synthetic query produced required JSON fields")
    return 0


if __name__ == "__main__":
    sys.exit(main())
