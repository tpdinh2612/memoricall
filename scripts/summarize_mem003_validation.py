"""Export selected, provenance-checked local results for repository review."""

import hashlib
import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    suites = {}
    reports = {}
    for suite, fixture in (("core", "sanity_cases.json"), ("dataset", "dialogue_cases.json")):
        report = json.loads((ROOT / f"reports/mem003_{suite}.json").read_text("utf-8"))
        digest = hashlib.sha256((ROOT / "fixtures/mem003" / fixture).read_bytes()).hexdigest()
        if (
            report["status"] != "passed"
            or report["fixture_sha256"] != digest
            or not all(c["passed"] for c in report["cases"])
        ):
            raise SystemExit("Failed or stale replay report; rerun both suites")
        suites[suite] = {
            k: report[k]
            for k in (
                "status",
                "mode",
                "run_id",
                "case_count",
                "check_count",
                "fixture_sha256",
                "dialogue_count",
                "customer_observation_count",
                "feature_acceptance",
            )
        }
        reports[suite] = report
    tree = ET.parse(ROOT / "reports/mem003_regression.xml").getroot()
    totals = {
        key: sum(int(s.get(key, 0)) for s in tree.iter("testsuite"))
        for key in ("tests", "failures", "errors", "skipped")
    }
    if totals["tests"] == 0 or any(totals[k] for k in ("failures", "errors", "skipped")):
        raise SystemExit("Regression must have no failures/errors/skips")
    catalog = json.loads((ROOT / "fixtures/mem003/scenario_catalog.json").read_text("utf-8"))
    evidence = {
        "scope": "hand-authored mock NLP; real PostgreSQL policy/store/context",
        "source_commit": catalog["source_commit"],
        "source_turn_count": catalog["source_turn_count"],
        "suites": suites,
        "regression": totals,
        "remaining_feature_groups": dict(
            Counter(c["feature_status"] for c in catalog["scenarios"])
        ),
        "scenarios": [
            {
                "scenario_id": c["case"],
                "dialogue_ids": c["dialogue_ids"],
                "v1_replay_status": "passed" if c["passed"] else "failed",
                "check_count": len(c["checks"]),
                "feature_status": c["scenario_feature_status"],
                "remaining_requirements": c["remaining_requirements"],
            }
            for c in reports["dataset"]["cases"]
        ],
        "artifact_hashes": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted((ROOT / "fixtures/mem003").glob("*.json"))
        },
        "code_hashes": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "scripts/run_mem003_sanity.py",
                "scripts/summarize_mem003_validation.py",
                "tests/test_mem003_sanity.py",
                "src/memory/policy.py",
                "src/memory/repository.py",
                "src/contracts/conversation.py",
            )
        },
        "not_established": [
            "live_extractor_accuracy",
            "ASR_final_audio_quality",
            "agent_end_to_end_success",
            "new_typed_extensions",
            "team_sign_off",
            "full_scenario_acceptance",
        ],
    }
    output = ROOT / "artifacts/mem003_verification.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print("Exported artifacts/mem003_verification.json")


if __name__ == "__main__":
    main()
