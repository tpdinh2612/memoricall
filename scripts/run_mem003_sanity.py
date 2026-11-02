"""Replay explicitly hand-labelled NLP fixtures through real PostgreSQL Memory.

This is a fixture runner, not an extractor, agent or ASR benchmark.
"""

import argparse
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg

from scripts.import_crm_seed import DEFAULT_DSN
from src.contracts.context import ContextRead
from src.contracts.events import MemoryEvent
from src.memory.call_brief import CallBriefService
from src.memory.database import SeedStore, migrate
from src.memory.models import IdentityRequest, Namespace
from src.memory.policy import MemoryPolicy
from src.memory.repository import MemoryRepository
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures/mem003/sanity_cases.json"
DATASET_FIXTURE = ROOT / "fixtures/mem003/dialogue_cases.json"


def run(dsn: str, fixture_path: Path = FIXTURE) -> dict:
    data = json.loads(fixture_path.read_text("utf-8"))
    migrate(dsn)
    bundle = load_seed(ROOT / "catalog/crm_seed.json")
    run_id = "mem003-sanity-" + str(uuid4())
    results = []
    for case in data["cases"]:
        ns = Namespace(run_id=run_id, config="full", scenario_id=case["id"])
        SeedStore(dsn).import_seed(ns, bundle)
        repo = MemoryRepository(dsn)
        policy = MemoryPolicy(repo)
        checks = []
        decisions = []
        snapshots = []

        def check(name, actual, expected, checks=checks):
            checks.append(
                {
                    "check": name,
                    "actual": actual,
                    "expected": expected,
                    "passed": actual == expected,
                }
            )

        for index, session in enumerate(case["sessions"], 1):
            identity_kind = session.get("identity_kind", "phone")
            identity = IdentityRequest.model_validate_json(
                json.dumps(
                    {
                        "namespace": ns.model_dump(mode="json"),
                        identity_kind: next(
                            x.value
                            for x in bundle.identities
                            if x.kind == identity_kind
                            and x.customer_id == case.get("identity_customer", "C001")
                        ),
                    }
                )
            )
            sid = f"{case['id']}-S{index}"
            at = datetime.fromisoformat(session["started_at"])
            customer = None if case.get("ambiguous") else case.get("identity_customer", "C001")
            scopes = list(
                dict.fromkeys(
                    ["customer", *["need:" + s["need_id"] for s in case["sessions"][:index]]]
                )
            )

            def event(turn, payload, clock, repo=repo, ns=ns, sid=sid):
                revision = 0 if turn == 0 else repo.get_working_state(ns, sid).revision
                return MemoryEvent.model_validate_json(
                    json.dumps(
                        {
                            "namespace": ns.model_dump(mode="json"),
                            "event_id": f"{sid}-E{turn}",
                            "session_id": sid,
                            "turn_id": f"{sid}-T{turn}",
                            "turn_index": turn,
                            "occurred_at": clock.isoformat(),
                            "expected_revision": revision,
                            "payload": payload,
                        }
                    )
                )

            source = {"kind": "customer", "session_id": sid, "turn_id": f"{sid}-T0"}
            opening = event(
                0,
                {
                    "type": "session_open",
                    "call": f"call_{index}",
                    "session": {
                        "session_id": sid,
                        "customer_id": customer,
                        "need_id": session["need_id"],
                        "channel": session.get("channel", "hotline"),
                        "call_date": at.date().isoformat(),
                        "started_at": at.isoformat(),
                        "status": "open",
                        "source": source,
                    },
                },
                at,
            )
            repo.open_session(opening, identity)
            read = ContextRead(
                identity=identity, session_id=sid, scope_ids=scopes, as_of=at + timedelta(hours=1)
            )
            # A new repository/connection must see the previous session's committed data.
            before = MemoryRepository(dsn).read_context(read)
            if "previous_episodes" in session:
                check(
                    f"S{index}: previous episodes",
                    len(before.episodes),
                    session["previous_episodes"],
                )
            last_turn = 0
            ordered = [(o["turn_index"], "customer", o) for o in session["observations"]]
            ordered += [(a["turn_index"], "advice", a) for a in session.get("advice", [])]
            for turn, kind, observation in sorted(ordered):
                if kind == "advice":
                    last_turn = turn
                    payload = {
                        "type": "agent_advice",
                        "items": [
                            {
                                "sku": item["sku"],
                                "price_quoted_vnd": item.get("price_vnd"),
                                "quoted_on": at.date().isoformat(),
                                "session_id": sid,
                                "turn_id": f"{sid}-T{turn}",
                            }
                            for item in observation["items"]
                        ],
                    }
                    repo.update_working_state(
                        event(turn, payload, at + timedelta(seconds=turn * 10))
                    )
                    continue
                turn = observation["turn_index"]
                last_turn = turn
                candidates = []
                for raw in observation["candidate_facts"]:
                    candidate = dict(raw)
                    candidate.setdefault("scope_hint", "need:" + session["need_id"])
                    candidate["source"] = {
                        "kind": "customer",
                        "session_id": sid,
                        "turn_id": f"{sid}-T{turn}",
                    }
                    candidates.append(candidate)
                payload = {
                    "type": "observation",
                    "observation": {
                        "turn_id": f"{sid}-T{turn}",
                        "turn_index": turn,
                        "input_mode": "clean",
                        "normalized_text_redacted": observation["text"],
                        "intent": observation["intent"],
                        "candidate_facts": candidates,
                    },
                }
                ev = event(turn, payload, at + timedelta(seconds=turn * 10))
                output = policy.apply_observation(ev)
                reasons = [x.reason for x in output.decisions]
                check(f"S{index} T{turn}: policy reasons", reasons, observation["reasons"])
                decisions.append(output.model_dump(mode="json"))
                if observation.get("retry"):
                    revision = repo.get_working_state(ns, sid).revision
                    replay = policy.apply_observation(ev)
                    check("retry duplicate", replay.status, "duplicate")
                    check(
                        "retry unchanged revision",
                        repo.get_working_state(ns, sid).revision,
                        revision,
                    )
                    check(
                        "retry same receipt",
                        [w.model_dump(mode="json") for w in replay.writes],
                        [w.model_dump(mode="json") for w in output.writes],
                    )
                    # Writes in a duplicate receipt describe the original transaction.
                    # They are not new mutations and are not counted again.
            end = event(
                last_turn + 1,
                {
                    "type": "session_end",
                    "summary": session["summary"],
                    "outcome": "khac",
                    "open_items": session.get("open_items", []),
                },
                at + timedelta(minutes=session.get("duration_minutes", 30)),
            )
            repo.finalize_episode(end)
            packet = MemoryRepository(dsn).read_context(read)
            check(f"S{index}: closed working", packet.working.status, "closed")
            if session["observations"]:
                check(
                    f"S{index}: latest intent",
                    packet.working.current_intent,
                    session["observations"][-1]["intent"],
                )
            if "expected_advice" in session:
                current_read = read.model_copy(
                    update={"scope_ids": ["customer", "need:" + session["need_id"]]}
                )
                current = repo.read_context(current_read)
                check(
                    f"S{index}: retrieval restricted to current need",
                    sorted(
                        [[f.scope_id, f.key, f.value] for f in current.profile.facts]
                        if current.profile
                        else []
                    ),
                    sorted(
                        [r for r in session["expected_active"] if r[0] in current_read.scope_ids]
                    ),
                )
                if "current_scope_previous_episodes" in session:
                    check(
                        "current need episode filtering",
                        len(current.episodes),
                        session["current_scope_previous_episodes"],
                    )
                check(
                    f"S{index}: historical advice with turn sources",
                    [[a.sku, a.price_quoted_vnd, a.turn_id] for a in packet.working.advice],
                    [[a[0], a[1], f"{sid}-T{a[2]}"] for a in session["expected_advice"]],
                )
                check(f"S{index}: no inferred business success", packet.working.tools, [])
                with psycopg.connect(dsn) as conn:
                    channel_row = conn.execute(
                        "SELECT channel FROM memory.sessions WHERE namespace_id=%s "
                        "AND session_id=%s",
                        (ns.namespace_id, sid),
                    ).fetchone()
                if channel_row is None:
                    raise RuntimeError("SESSION_NOT_PERSISTED")
                channel = channel_row[0]
                check(
                    f"S{index}: persisted channel",
                    channel,
                    session.get("expected_channel", "hotline"),
                )
            if case.get("ambiguous"):
                check("ambiguous identity", packet.identity_status, "ambiguous")
                check("no candidate profile", packet.profile, None)
                check("no candidate history", packet.episodes, [])
            actual = sorted([[f.scope_id, f.key, f.value] for f in repo.list_facts(read)])
            check(f"S{index}: active scoped facts", actual, sorted(session["expected_active"]))
            history = repo.list_facts(read, include_history=True)
            check(f"S{index}: history count", len(history), session["expected_history_count"])
            check(
                f"S{index}: pending count",
                len(packet.working.pending),
                session.get("expected_pending_count", 0),
            )
            if "expected_history_statuses" in session:
                check(
                    "history statuses",
                    sorted(f.status for f in history),
                    sorted(session["expected_history_statuses"]),
                )
            if "brief_budget" in session:
                brief = CallBriefService(repo).build_call_brief(read)
                check(
                    "brief uses stored budget",
                    brief["profile_facts"]["budget_vnd"]["value"],
                    session["brief_budget"],
                )
            snapshots.append(
                {
                    "session_id": sid,
                    "working": packet.working.model_dump(mode="json"),
                    "facts": [f.model_dump(mode="json") for f in history],
                    "previous_episode_count": len(packet.episodes),
                }
            )
        results.append(
            {
                "case": case["id"],
                "origin": case["origin"],
                "namespace_id": ns.namespace_id,
                "passed": all(c["passed"] for c in checks),
                "scenario_feature_status": case.get("feature_status", "core_sanity_only"),
                "remaining_requirements": case.get("remaining_requirements", []),
                "dialogue_ids": [s["dialogue_id"] for s in case["sessions"] if "dialogue_id" in s],
                "checks": checks,
                "policy_results": decisions,
                "database_snapshots": snapshots,
            }
        )
    return {
        "status": "passed" if all(r["passed"] for r in results) else "failed",
        "mode": "mock_nlp_real_postgresql",
        "run_id": run_id,
        "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
        "case_count": len(results),
        "check_count": sum(len(r["checks"]) for r in results),
        "cases": results,
        "dialogue_count": sum(len(c["dialogue_ids"]) for c in results),
        "customer_observation_count": sum(
            len(s["observations"]) for c in data["cases"] for s in c["sessions"]
        ),
        "feature_acceptance": "not_full_scenario_acceptance",
        "not_tested": ["real_extractor", "ASR", "agent_harness", "proposed_extended_contract"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["core", "dataset"], default="core")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        report = run(
            os.environ.get("DATABASE_URL", DEFAULT_DSN),
            DATASET_FIXTURE if args.suite == "dataset" else FIXTURE,
        )
    except Exception as exc:
        # No DSN, SQL details or raw inputs in the public error output.
        report = {"status": "failed", "error_type": type(exc).__name__}
    output = args.out or ROOT / f"reports/mem003_{args.suite}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(
        json.dumps(
            {k: report[k] for k in ("status", "mode", "case_count", "check_count") if k in report}
        )
    )
    raise SystemExit(0 if report["status"] == "passed" else 1)


if __name__ == "__main__":
    main()
