"""Freeze independently reviewed M1 candidates without rewriting their gold."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "test_set/m1_candidates"
FROZEN = ROOT / "test_set/m1_frozen"


def validate(items: list[dict], test_ids: set[str]) -> None:
    hard = sum(bool(s.get("hard_case")) for s in items)
    if len(items) < 25 or hard < 5 or len(items) - hard < 20:
        raise ValueError("Need at least 20 reviewed multi-session and 5 hard scenarios")
    phones, customers, sources = set(), set(), set()
    for scenario in items:
        if scenario.get("review_status") != "approved" or not scenario.get("reviewed_by"):
            raise ValueError(f"Unreviewed scenario: {scenario.get('scenario_id')}")
        if scenario.get("persona") in (None, "requires_review"):
            raise ValueError("Scenario persona needs independent review")
        cid, phone = scenario["customer_id"], scenario["customer_phone"]
        if cid in customers or phone in phones:
            raise ValueError("Repeated customer or shared phone in frozen set")
        customers.add(cid)
        phones.add(phone)
        if not 2 <= len(scenario["calls"]) <= 3:
            raise ValueError("M1 scenario needs 2-3 calls")
        if not set(scenario["source_dialogue_ids"]) <= test_ids:
            raise ValueError("Scenario cites dialogue outside locked Test split")
        if sources & set(scenario["source_dialogue_ids"]):
            raise ValueError("One Test dialogue used by multiple scenarios")
        sources.update(scenario["source_dialogue_ids"])
        if set(scenario["source_dialogue_ids"]) != {
                call.get("source_dialogue_id") for call in scenario["calls"].values()}:
            raise ValueError("Scenario source list and calls disagree")
        dates = [call.get("call_date") for call in scenario["calls"].values()]
        if dates != sorted(dates):
            raise ValueError("Scenario calls are not chronological")
        for call in scenario["calls"].values():
            if not call.get("customer_turns") or not call.get("success_if"):
                raise ValueError("Reviewed call needs customer_turns and success_if")
            if any(field not in call for field in (
                    "facts_established", "must_carry_over", "must_not_ask",
                    "ground_truth_facts", "replay_reviewed")):
                raise ValueError("Reviewed call needs all BTC truth/replay fields")
            if call["replay_reviewed"] is not True:
                raise ValueError("Conditional replay still needs review")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    test_path = ROOT / "data/splits/test.json"
    split_manifest = json.loads((ROOT / "data/splits/split_manifest.json").read_text(
        encoding="utf-8"))
    if hashlib.sha256(test_path.read_bytes()).hexdigest() != split_manifest["test_sha256"]:
        raise ValueError("Test split hash changed since split manifest")
    source = json.loads(test_path.read_text(encoding="utf-8"))
    files = sorted(CANDIDATES.glob("*.json"))
    items = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    source_by_id = {d["id"]: d for d in source["dialogues"]}
    validate(items, set(source_by_id))
    for scenario in items:
        scenario_refs = set()
        for call_name, call in scenario["calls"].items():
            source_id = call.get("source_dialogue_id")
            if source_id not in source_by_id:
                raise ValueError("Reviewed call source missing from Test")
            source_row = source_by_id[source_id]
            if (call.get("call_date") != source_row["call_date"]
                    or call_name != f"call_{source_row['session_num']}"
                    or scenario["customer_id"] != source_row["customer_id"]
                    or scenario["customer_phone"] != source_row["customer_phone"]):
                raise ValueError("Reviewed call date/order/identity differs from Test")
            scenario_refs.add(source_row.get("scenario_ref", "").split(" ", 1)[0])
        if len(scenario_refs) != 1:
            raise ValueError("Calls from separate source trajectories cannot be frozen together")
    if FROZEN.exists() and list(FROZEN.iterdir()):
        raise ValueError("Frozen directory already exists; never overwrite gold")
    manifest = {
        "source_test_sha256": split_manifest["test_sha256"],
        "scenarios": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
    }
    if args.apply:
        FROZEN.mkdir(parents=True, exist_ok=True)
        for path in files:
            (FROZEN / path.name).write_bytes(path.read_bytes())
        (FROZEN / "_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "frozen" if args.apply else "ready_to_freeze",
                      "scenario_count": len(items)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
