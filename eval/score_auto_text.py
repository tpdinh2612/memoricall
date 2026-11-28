"""Score conservative proxy metrics from automatic labels and live text traces.

All denominators and missing evidence are reported. This is not official M1.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path

from eval.auto_label_text import norm


ROOT = Path(__file__).resolve().parents[1]
SENSITIVE = {"phone", "email", "address", "full_name", "name", "cccd"}
TEXT_ENTITY_KEYS = {"sku", "size", "size_new", "color", "payment", "room_area_m2"}
SLOT_RULES = {
    "sku": r"\b(san pham|mau|loai|sku)\b",
    "size": r"\b(size|co)\b",
    "color": r"\b(mau|sac)\b",
    "payment": r"\b(thanh toan|cod|chuyen khoan)\b",
    "room_area_m2": r"\b(dien tich|met vuong|phong)\b",
}


def pct(a: int, b: int) -> float | None:
    return round(a * 100 / b, 1) if b else None


def stats(values: list[int]) -> dict:
    values = sorted(values)
    if not values:
        return {"n": 0, "p50_ms": None, "p95_ms": None, "max_ms": None}
    return {"n": len(values), "p50_ms": round(statistics.median(values)),
            "p95_ms": values[max(0, (95 * len(values) + 99) // 100 - 1)],
            "max_ms": values[-1]}


def trace_for(run_dir: Path, arm: str) -> list[dict]:
    path = run_dir / f"{arm}.raw.jsonl"
    if path.exists():
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [json.loads(line) for path in sorted((run_dir / "raw" / arm).glob("*.jsonl"))
            for line in path.read_text(encoding="utf-8").splitlines()]


def score(arm: str, scenarios: list[dict], rows: list[dict]) -> dict:
    by_call = defaultdict(list)
    for row in rows:
        by_call[(row["scenario_id"], row["call"])].append(row)
    labeled = tool_hits = 0
    comparable_scenarios = passed_scenarios = 0
    comparable_hard = passed_hard = 0
    carry_used = carry_required = 0
    redundant = questions = 0
    price_wrong = price_checked = 0
    price_unparsed = 0
    entity_used = entity_required = 0
    later_brief_summary = later_calls = 0
    memory_mcp = 0
    failures = []
    for scenario in scenarios:
        scenario_labeled = scenario_ok = True
        previous_facts = {}
        for call_name, spec in sorted(scenario["calls"].items()):
            current = by_call[(scenario["scenario_id"], call_name)]
            expected_turns = len(spec["customer_turns"])
            if len(current) != expected_turns:
                scenario_ok = False
            expected_tool = (spec.get("success_if") or {}).get("tool_called")
            if expected_tool:
                labeled += 1
                hit = any(t.get("name") == expected_tool and not (
                    isinstance(t.get("result"), dict) and t["result"].get("error"))
                    for row in current for t in row.get("tool_calls", []))
                tool_hits += int(hit)
                if not hit:
                    scenario_ok = False
                    failures.append({"scenario_id": scenario["scenario_id"],
                                     "call": call_name, "expected_tool": expected_tool})
            else:
                scenario_labeled = False
            if call_name != "call_1":
                later_calls += 1
                later_brief_summary += int(any(
                    (r.get("call_brief") or {}).get("summary") for r in current))
            for key in spec.get("must_carry_over", []):
                if key in SENSITIVE or key not in previous_facts:
                    continue
                value = previous_facts[key]
                if value in (None, ""):
                    continue
                value_text = norm(str(value))
                if value_text in norm(" ".join(spec["customer_turns"])):
                    continue
                carry_required += 1
                material = norm(json.dumps([
                    {"agent_text": row.get("agent_text"),
                     "call_brief": row.get("call_brief"),
                     "tool_args": [t.get("args") for t in row.get("tool_calls", [])]}
                    for row in current], ensure_ascii=False))
                carry_used += int(bool(re.search(r"(?<!\w)" + re.escape(value_text) +
                                                 r"(?!\w)", material)))
            previous_facts.update(spec.get("facts_established") or {})
            entity_material = norm(json.dumps([
                {"agent_text": row.get("agent_text"),
                 "tool_args": [t.get("args") for t in row.get("tool_calls", [])]}
                for row in current], ensure_ascii=False))
            for key, value in (spec.get("facts_established") or {}).items():
                if key not in TEXT_ENTITY_KEYS or value in (None, ""):
                    continue
                value_text = norm(str(value))
                entity_required += 1
                entity_used += int(bool(re.search(r"(?<!\w)" + re.escape(value_text) +
                                                  r"(?!\w)", entity_material)))
            for row in current:
                memory_mcp += sum(e.get("transport") == "mcp" for e in row.get("memory_events", []))
                segments = re.split(r"(?<=[.!?])\s+|\n+", row.get("agent_text", ""))
                for question in segments:
                    normalized_question = norm(question)
                    if "?" not in question and not re.search(
                            r"\b(vui long.*(?:cho|cung cap)|cho em biet|cho toi biet|"
                            r"anh chi cho|ban cho)\b", normalized_question):
                        continue
                    questions += 1
                    if any(slot in spec.get("must_not_ask", [])
                           and re.search(pattern, normalized_question)
                           for slot, pattern in SLOT_RULES.items()):
                        redundant += 1
                price = (spec.get("ground_truth_facts") or {}).get("price_vnd")
                if price is not None:
                    text = norm(row.get("agent_text", ""))
                    numbers = re.findall(r"\bgia\D{0,28}(\d[\d., ]{3,15})", text)
                    if numbers:
                        for candidate in numbers:
                            digits = re.sub(r"\D", "", candidate)
                            if len(digits) < 5 or len(digits) > 9:
                                continue
                            price_checked += 1
                            price_wrong += int(int(digits) != price)
                    else:
                        price_unparsed += 1
        if scenario_labeled:
            comparable_scenarios += 1
            passed_scenarios += int(scenario_ok)
            if scenario.get("hard_case"):
                comparable_hard += 1
                passed_hard += int(scenario_ok)
    ordered = sorted(rows, key=lambda r: r.get("request_started_at_utc", ""))
    # The first observed request in an arm is treated as cold. This does not
    # prove the source of its delay; report it separately without deleting it.
    first = ordered[:1]
    warm = ordered[1:]
    after_three = ordered[3:]
    latency = {}
    for name, subset in (("first_observed", first), ("after_first", warm),
                         ("after_three_warmups", after_three), ("all", ordered)):
        latency[name] = {
            "ttft": stats([r["latency"]["ttft_ms"] for r in subset
                           if r.get("latency", {}).get("ttft_ms") is not None]),
            "total": stats([r["latency"]["total_ms"] for r in subset
                            if r.get("latency", {}).get("total_ms") is not None]),
            "call_brief": stats([r["call_brief_latency_ms"] for r in subset
                                 if r.get("call_brief_latency_ms") is not None]),
        }
    return {"arm": arm, "turns": len(rows),
            "explicit_tool_proxy": {"passed": tool_hits, "labeled_calls": labeled,
                                    "value_pct": pct(tool_hits, labeled)},
            "scenario_tool_proxy": {"passed": passed_scenarios,
                                    "fully_labeled_scenarios": comparable_scenarios,
                                    "value_pct": pct(passed_scenarios, comparable_scenarios),
                                    "hard_passed": passed_hard,
                                    "hard_fully_labeled": comparable_hard},
            "rqr_explicit_request_proxy": {"redundant": redundant, "explicit_questions": questions,
                                        "value_pct": pct(redundant, questions)},
            "ccr_exact_value_proxy": {"used": carry_used, "required": carry_required,
                                      "value_pct": pct(carry_used, carry_required)},
            "price_hr_digit_proxy": {"wrong": price_wrong, "checked": price_checked,
                                     "value_pct": pct(price_wrong, price_checked),
                                     "unparsed_turns": price_unparsed},
            "text_entity_use_proxy": {"used": entity_used, "required": entity_required,
                                      "value_pct": pct(entity_used, entity_required)},
            "later_call_brief_summary": {"present": later_brief_summary,
                                          "calls": later_calls},
            "memory_mcp_events": memory_mcp,
            "latency": latency, "tool_failures": failures[:30]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    run_dir = ROOT / "reports/eval" / args.run_id
    scenarios = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(
        args.dataset.glob("*.json")) if not p.name.startswith("_")]
    result = {"status": "provisional_auto_text", "run_id": args.run_id,
              "label_provenance": "automatic pre-replay regex and catalog lookup",
              "scenarios": len(scenarios),
              "expected_turns_per_arm": sum(len(c["customer_turns"]) for s in scenarios
                                            for c in s["calls"].values()),
              "metrics": {arm: score(arm, scenarios, trace_for(run_dir, arm))
                          for arm in ("full", "baseline_no_memory")},
              "limitations": ["Proxy labels are unreviewed and not official M1 gold",
                              "Tool success is a proxy, not full task success",
                              "Question-mark extraction misses spoken questions",
                              "Carryover exact string matching misses paraphrases",
                              "Digit price matching misses spoken amounts and cannot cover all claims",
                              "Live tools use current date instead of scenario historical date",
                              "First-request delay cause was not independently diagnosed",
                              "Text-only run omits ASR and audio metrics"]}
    path = run_dir / "auto_score.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    print(json.dumps({"status": result["status"], "score_path": str(path.relative_to(ROOT)),
                      "turns": {arm: metric["turns"] for arm, metric in result["metrics"].items()}},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
