"""Human approval boundary for knowledge-gap or exemplar regression rounds."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any


def propose(report: dict[str, Any], scenario_dir: Path) -> dict[str, Any]:
    failures = report["system"]["task_success_rate"].get("failures", [])
    violations = report["system"]["guardrail_violations"].get("examples", [])
    candidates = []
    for index, failure in enumerate(failures + violations, start=1):
        scenario_id = failure.get("scenario")
        source = scenario_dir / f"{scenario_id}.json"
        if not scenario_id or not source.is_file():
            continue
        candidates.append({
            "id": f"FB-{index:03d}", "scenario_id": scenario_id,
            "kind": "knowledge_gap" if failure.get("reasons") else "exemplar",
            "reason": failure.get("reasons", ["guardrail violation"]),
            "source_scenario": str(source), "status": "needs_human_approval",
        })
    return {
        "round": 0, "run_id": report["run_id"],
        "scenario_ids": sorted(p.stem for p in scenario_dir.glob("*.json")),
        "candidates": candidates,
    }


def record_approval(
    candidates: dict[str, Any], candidate_id: str, reviewer: str,
    decision: str, reason: str,
) -> dict[str, Any]:
    if candidate_id not in {c["id"] for c in candidates["candidates"]}:
        raise ValueError("Unknown feedback candidate")
    if decision not in {"approved", "rejected"} or not reviewer.strip() or not reason.strip():
        raise ValueError("Reviewer, decision and reason required")
    return {
        "candidate_id": candidate_id, "reviewer": reviewer.strip(),
        "decision": decision, "reason": reason.strip(),
        "source_run_id": candidates["run_id"],
    }


def apply_approved_regressions(
    candidates: dict[str, Any], approvals: list[dict[str, Any]], target: Path,
) -> list[str]:
    approved = {
        item["candidate_id"] for item in approvals if item.get("decision") == "approved"
        and item.get("reviewer") and item.get("source_run_id") == candidates["run_id"]
    }
    chosen = [item for item in candidates["candidates"] if item["id"] in approved]
    target.mkdir(parents=True, exist_ok=True)
    copied = []
    for item in chosen:
        source = Path(item["source_scenario"])
        payload = json.loads(source.read_text(encoding="utf-8"))
        if payload["scenario_id"] != item["scenario_id"]:
            raise ValueError("Scenario identity changed after approval")
        destination = target / source.name
        shutil.copyfile(source, destination)
        copied.append(str(destination))
    return copied


def compare_rounds(
    round0: dict[str, Any],
    round1: dict[str, Any],
    approvals: list[dict[str, Any]],
) -> dict[str, Any]:
    if not any(
        item.get("decision") == "approved"
        and item.get("reviewer")
        and item.get("source_run_id") == round0["run_id"]
        for item in approvals
    ):
        raise ValueError("Round 1 requires a human approval tied to round 0")
    if (
        round0["n_scenarios"] != round1["n_scenarios"]
        or round0.get("scenario_ids") != round1.get("scenario_ids")
        or round0.get("input_sha256") != round1.get("input_sha256")
    ):
        raise ValueError("Feedback rounds must use identical scenario inputs")
    before = round0["system"]
    after = round1["system"]
    keys = (
        ("task_success_rate", "value", True),
        ("repeat_question_rate", "value", False),
        ("context_carryover_rate", "value", True),
    )
    changes = {}
    rollback = False
    for metric, field, higher_better in keys:
        prior = before[metric][field]
        current = after[metric][field]
        changes[metric] = {"round0": prior, "round1": current}
        if prior is not None and current is not None:
            rollback |= current < prior if higher_better else current > prior
    for metric, path in (
        ("price_hr", ("hallucination_rate", "price_promo_only", "value")),
        ("guardrail_violations", ("guardrail_violations", "total")),
    ):
        prior, current = before, after
        for key in path:
            prior, current = prior[key], current[key]
        changes[metric] = {"round0": prior, "round1": current}
        if prior is not None and current is not None:
            rollback |= current > prior
    return {
        "round0_run_id": round0["run_id"], "round1_run_id": round1["run_id"],
        "changes": changes,
        "decision": "rollback" if rollback else "eligible_for_review",
    }
