#!/usr/bin/env python3
"""Merge repaired annotation fields onto frozen traces, then call reference_eval unchanged.

Scoring inputs are intentionally supplied by the later scoring phase. This
entry point does not locate or load scoring gold on its own.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def read(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenarios", required=True, help="Scenario directory supplied during the scoring phase")
    p.add_argument("--baseline-raw", required=True)
    p.add_argument("--full-raw", required=True)
    p.add_argument("--baseline-annotations", required=True)
    p.add_argument("--full-annotations", required=True)
    p.add_argument("--evaluator", default=str(Path(__file__).resolve().parents[1] / "eval/reference_eval.py"))
    p.add_argument("--out", required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="m1-annotation-score-") as td:
        td = Path(td)
        merged = {}
        for arm, raw_path, ann_path in (("baseline_no_memory", a.baseline_raw, a.baseline_annotations), ("full", a.full_raw, a.full_annotations)):
            raw, anns = read(raw_path), read(ann_path)
            by_key = {(x["scenario_id"], x["call"], x["turn"]): x for x in anns}
            keys = [(r["scenario_id"], r["call"], r["turn"]) for r in raw]
            if len(by_key) != len(anns) or set(keys) != set(by_key):
                raise SystemExit(f"turn-key mismatch for {arm}")
            output = []
            for r in raw:
                an = by_key[(r["scenario_id"], r["call"], r["turn"])]
                if an["run_id"] != r["run_id"] or an["config"] != r["config"]:
                    raise SystemExit(f"run/config mismatch for {arm} {r['scenario_id']} {r['call']} {r['turn']}")
                unresolved = [k for k in ("questions", "claims", "facts_used") if not isinstance(an.get(k), list)]
                if unresolved:
                    raise SystemExit(f"unresolved annotation field(s) for {arm} {r['scenario_id']} {r['call']} {r['turn']}: {', '.join(unresolved)}")
                if an.get("annotation_unresolved"):
                    raise SystemExit(f"explicit unresolved annotation case for {arm} {r['scenario_id']} {r['call']} {r['turn']}; resolve or exclude it before scoring")
                output.append({**r, **{k: an.get(k) for k in ("questions", "claims", "facts_used")}})
            dest = td / f"{arm}.jsonl"
            dest.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in output), encoding="utf-8")
            merged[arm] = dest
        cmd = [sys.executable, a.evaluator, "--scenarios", a.scenarios, "--trace", str(merged["full"]),
               "--baseline", str(merged["baseline_no_memory"]), "--out", a.out]
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
