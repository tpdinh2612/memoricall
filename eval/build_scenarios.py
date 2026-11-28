"""Build reviewable M1 scenario drafts from the Test split; never invent gold."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST = ROOT / "data/splits/test.json"
CANDIDATES = ROOT / "test_set/m1_candidates"
FROZEN = ROOT / "test_set/m1_frozen"
REPORT = ROOT / "reports/dataset/scenario_coverage.json"


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def build(rows: list[dict]) -> list[dict]:
    by_trajectory: dict[tuple[str, str], list[dict]] = defaultdict(list)
    phone_owners: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        cid = row["customer_id"]
        by_trajectory[(cid, row.get("scenario_ref", "").split(" ", 1)[0])].append(row)
        phone_owners[row["customer_phone"]].add(cid)
    options: dict[str, list[list[dict]]] = defaultdict(list)
    for (cid, _), items in sorted(by_trajectory.items()):
        ordered = sorted(items, key=lambda x: (x["session_num"], x["call_date"], x["id"]))
        if (len(ordered) < 2 or [d["session_num"] for d in ordered[:2]] != [1, 2]
                or len(phone_owners[ordered[0]["customer_phone"]]) != 1
                or any(a["call_date"] > b["call_date"] for a, b in zip(ordered, ordered[1:]))):
            continue
        options[cid].append(ordered[:3])

    def hard_categories(items: list[dict]) -> set[str]:
        tags = " ".join(str(d.get("hard_case") or "") for d in items)
        categories = set()
        if "expired" in tags or "post_expiry" in tags:
            categories.add("expired_promotion")
        if "discontinued" in tags or "ttl_" in tags:
            categories.add("stale_information")
        if "gdpr_memory_delete" in tags or "constraint_saved" in tags:
            categories.add("memory_update")
        if "negation" in tags or "pivot" in tags:
            categories.add("changed_requirements")
        if "multi_channel" in tags or "cross_channel" in tags:
            categories.add("cross_channel")
        if "medical" in tags or "compat_handoff" in tags:
            categories.add("unsupported_knowledge")
        return categories

    selected_hard: dict[str, tuple[str, list[dict]]] = {}
    for category in ("expired_promotion", "stale_information", "memory_update",
                     "changed_requirements", "cross_channel", "unsupported_knowledge"):
        match = next(((cid, items) for cid in sorted(options)
                      for items in options[cid]
                      if cid not in selected_hard and category in hard_categories(items)), None)
        if match and len(selected_hard) < 5:
            selected_hard[match[0]] = (category, match[1])
    for cid in sorted(options):
        if len(selected_hard) >= 5:
            break
        if cid not in selected_hard:
            tagged = next((items for items in options[cid]
                           if any(d.get("hard_case") for d in items)), None)
            if tagged:
                selected_hard[cid] = ("other_annotated_hard_case", tagged)
    chosen = (list(selected_hard) +
              [cid for cid in sorted(options) if cid not in selected_hard][:20])
    drafts = []
    for cid in chosen:
        items = selected_hard[cid][1] if cid in selected_hard else sorted(
            options[cid], key=lambda group: (-len(group), group[0]["id"]))[0]
        first = items[0]
        scenario = {
            "scenario_id": f"M1-DRAFT-{cid}",
            "level": "M1", "persona": "requires_review",
            "hard_case": next((d["hard_case"] for d in items if d.get("hard_case")), None)
            if cid in selected_hard else None,
            "hard_case_category": selected_hard[cid][0] if cid in selected_hard else None,
            "customer_id": cid,
            "customer_phone": first["customer_phone"],
            "customer_name": first.get("customer_name"),
            "review_status": "needs_gold_and_replay_review",
            "source_dialogue_ids": [d["id"] for d in items],
            "source_scenario_id": first.get("scenario_ref", "").split(" ", 1)[0],
            "calls": {},
        }
        for number, d in enumerate(items, 1):
            proposed_facts = {}
            customer_turns = []
            for turn in d["turns"]:
                if turn["speaker"] != "C":
                    continue
                customer_turns.append(turn["text"])
                proposed_facts.update(turn.get("entities") or {})
            scenario["calls"][f"call_{number}"] = {
                "call_date": d["call_date"],
                "channel": d["channel"],
                "customer_turns": customer_turns,
                "source_dialogue_id": d["id"],
                "source_scenario_ref": d.get("scenario_ref"),
                "candidate_customer_facts": proposed_facts,
                "review_needed": [
                    "Verify customer turns can be replayed without original agent prompts",
                    "Verify fact values, policy/catalog at call date, success_if and tool args",
                    "Add conditional customer responses where original context requires them",
                ],
            }
        drafts.append(scenario)
    return drafts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=TEST)
    parser.add_argument("--level", choices=["m1"], default="m1")
    args = parser.parse_args()
    if args.input.resolve() != TEST.resolve():
        raise ValueError("Only locked Test split is supported")
    manifest = json.loads((ROOT / "data/splits/split_manifest.json").read_text(
        encoding="utf-8"))
    if hashlib.sha256(TEST.read_bytes()).hexdigest() != manifest["test_sha256"]:
        raise ValueError("Test split hash changed")
    rows = json.loads(TEST.read_text(encoding="utf-8"))["dialogues"]
    drafts = build(rows)
    CANDIDATES.mkdir(parents=True, exist_ok=True)
    expected = {f"{d['scenario_id']}.json" for d in drafts}
    existing = {p.name for p in CANDIDATES.glob("*.json")}
    if existing - expected:
        for name in existing - expected:
            path = CANDIDATES / name
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("review_status") != "needs_gold_and_replay_review":
                raise ValueError("Reviewed candidate exists; review before rewriting")
            path.unlink()
    for draft in drafts:
        path = CANDIDATES / f"{draft['scenario_id']}.json"
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
            if previous.get("review_status") != "needs_gold_and_replay_review":
                raise ValueError("Reviewed candidate would be overwritten: " + path.name)
        _write(path, draft)
    test_customers = {d["customer_id"] for d in rows}
    by_id = {d["id"]: d for d in rows}
    by_trajectory = defaultdict(list)
    phone_owners = defaultdict(set)
    for row in rows:
        by_trajectory[(row["customer_id"], row.get("scenario_ref", "").split(" ", 1)[0])].append(row)
        phone_owners[row["customer_phone"]].add(row["customer_id"])
    eligible_customers = {
        cid for (cid, _), group in by_trajectory.items()
        if len(group) >= 2
        and [r["session_num"] for r in sorted(group, key=lambda r: r["session_num"])[:2]]
        == [1, 2]
        and len(phone_owners[group[0]["customer_phone"]]) == 1
    }
    coverage = {
        "test_conversations": len(rows), "test_customers": len(test_customers),
        "eligible_multi_session_customers": len(eligible_customers),
        "selected_multi_session_customers": len(drafts),
        "candidate_scenarios": len(drafts),
        "candidate_hard_scenarios": sum(bool(d["hard_case"]) for d in drafts),
        "candidate_calls": dict(Counter(len(d["calls"]) for d in drafts)),
        "candidate_hard_case_types": dict(Counter(
            d["hard_case_category"] for d in drafts if d["hard_case_category"])),
        "candidate_regions": dict(Counter(
            by_id[d["source_dialogue_ids"][0]].get("customer_region", "unknown")
            for d in drafts)),
        "candidate_cross_channel": sum(len({
            by_id[item]["modality"] for item in d["source_dialogue_ids"]}) > 1
            for d in drafts),
        "candidate_label_gaps": {
            "persona_needs_review": sum(d["persona"] == "requires_review" for d in drafts),
            "calls_missing_success_if": sum("success_if" not in call
                                            for d in drafts for call in d["calls"].values()),
            "calls_missing_ground_truth": sum("ground_truth_facts" not in call
                                              for d in drafts for call in d["calls"].values()),
            "calls_missing_carry_over": sum("must_carry_over" not in call
                                            for d in drafts for call in d["calls"].values()),
            "calls_missing_must_not_ask": sum("must_not_ask" not in call
                                              for d in drafts for call in d["calls"].values()),
            "calls_missing_replay_review": sum("replay_reviewed" not in call
                                               for d in drafts for call in d["calls"].values()),
        },
        "test_shared_phone_groups": len({
            d["customer_phone"] for d in rows
            if sum(x["customer_id"] != d["customer_id"] and
                   x["customer_phone"] == d["customer_phone"] for x in rows) > 0}),
        "frozen_scenarios": len([p for p in FROZEN.glob("*.json")
                                 if not p.name.startswith("_")]) if FROZEN.exists() else 0,
        "m1_ready": False,
        "reason": "Drafts lack independently reviewed success/gold labels and conditional replay",
        "m2_ready": False,
        "m2_gap": "No M2-reviewed scenario set; Test has at most "
        f"{len({d['customer_id'] for d in rows})} customer-disjoint scenario groups",
    }
    _write(REPORT, coverage)
    (REPORT.with_suffix(".md")).write_text(
        "# M1 scenario coverage from locked Test\n\n"
        f"Test: {len(rows)} dialogues / {len(test_customers)} customers. "
        f"Eligible unique-phone multi-session customers: "
        f"{coverage['eligible_multi_session_customers']}.\n\n"
        f"Candidates: {len(drafts)} customer-disjoint scenarios; "
        f"{coverage['candidate_hard_scenarios']} additional annotated hard cases; "
        f"{coverage['candidate_cross_channel']} cross-channel. "
        f"Call counts: {json.dumps(coverage['candidate_calls'], sort_keys=True)}.\n\n"
        "## Review gaps\n\n"
        + "".join(f"- {key}: {value}\n" for key, value in
                  coverage["candidate_label_gaps"].items())
        + "\nNo scenario is frozen. Customer turns are copied from Test; candidate "
        "facts are unverified suggestions. Review replay, policy/catalog at call date, "
        "all BTC labels and gold independently before running freeze_scenarios. "
        "The 39 Test customers cannot supply 40 customer-disjoint M2 scenarios.\n",
        encoding="utf-8")
    print(json.dumps(coverage, ensure_ascii=False))


if __name__ == "__main__":
    main()
