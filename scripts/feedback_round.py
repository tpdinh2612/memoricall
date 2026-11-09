"""Propose, approve and compare feedback without automatic promotion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.evaluation.feedback import (
    apply_approved_regressions,
    compare_rounds,
    propose,
    record_approval,
)


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--scenarios", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("approve")
    p.add_argument("--candidates", type=Path, required=True)
    p.add_argument("--candidate-id", required=True)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--decision", choices=["approved", "rejected"], required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("apply")
    p.add_argument("--candidates", type=Path, required=True)
    p.add_argument("--approvals", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p = sub.add_parser("compare")
    p.add_argument("--round0", type=Path, required=True)
    p.add_argument("--round1", type=Path, required=True)
    p.add_argument("--approvals", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "propose":
        result = propose(load(args.report), args.scenarios)
        save(args.out, result)
    elif args.action == "approve":
        result = record_approval(
            load(args.candidates), args.candidate_id, args.reviewer,
            args.decision, args.reason,
        )
        save(args.out, result)
    elif args.action == "apply":
        approvals = load(args.approvals)
        result = apply_approved_regressions(
            load(args.candidates), approvals if isinstance(approvals, list) else [approvals],
            args.out_dir,
        )
    else:
        approvals = load(args.approvals)
        result = compare_rounds(
            load(args.round0), load(args.round1),
            approvals if isinstance(approvals, list) else [approvals],
        )
        save(args.out, result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
