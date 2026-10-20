"""Deterministic NLP fixtures -> policy -> two-session CallBrief and local benchmark."""

import argparse
import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from scripts.import_crm_seed import DEFAULT_DSN
from src.contracts.btc import validate_btc
from src.contracts.context import ContextRead
from src.contracts.events import FactCommand, MemoryEvent, TurnObservation
from src.memory.call_brief import CallBriefService
from src.memory.database import SeedStore, migrate
from src.memory.models import IdentityRequest, Namespace
from src.memory.policy import MemoryPolicy
from src.memory.repository import MemoryRepository
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]


def run_demo(dsn: str, *, write_example: bool = False, iterations: int = 10) -> dict:
    ns = Namespace(
        run_id="services-" + str(uuid4()), config="full", scenario_id="two-session-budget"
    )
    migrate(dsn)
    seed = load_seed(ROOT / "catalog/crm_seed.json")
    SeedStore(dsn).import_seed(ns, seed)
    repo = MemoryRepository(dsn)
    identity = IdentityRequest(
        namespace=ns,
        phone=next(
            i.value for i in seed.identities if i.customer_id == "C001" and i.kind == "phone"
        ),
    )
    data = json.loads((ROOT / "fixtures/contracts/v1/two_session.json").read_text("utf-8"))
    events = []
    for entry in data["flow"]:
        model = MemoryEvent if entry["kind"] == "event" else FactCommand
        events.append(
            model.model_validate_json(json.dumps(dict(entry["request"], namespace=ns.model_dump())))
        )
    repo.open_session(events[0], identity)
    policy = MemoryPolicy(repo)
    first = policy.apply_observation(events[1])
    repo.set_fact(events[3])
    advice = events[4].model_copy(deep=True)
    advice.payload.items[0].sku = "SKU-AP-PRO"
    advice.payload.items[1].sku = "SKU-XM-4P"
    repo.update_working_state(advice)
    repo.finalize_episode(events[5])
    repo.open_session(events[6], identity)
    obs = events[1].payload.observation.model_copy(deep=True)
    obs.normalized_text_redacted = "Mình tăng ngân sách lên 6 triệu cho nhu cầu phòng 25 m2."
    obs.candidate_facts[0].value = 6000000
    obs.candidate_facts[0].source.session_id = "S2"
    second_event = MemoryEvent(
        namespace=ns,
        event_id="change-budget",
        session_id="S2",
        turn_id="T1",
        turn_index=1,
        occurred_at=events[-1].occurred_at,
        expected_revision=1,
        payload=TurnObservation(observation=obs),
    )
    second = policy.apply_observation(second_event)
    request = ContextRead(
        identity=identity,
        session_id="S2",
        scope_ids=["customer", "need:N1"],
        as_of=events[-1].occurred_at,
    )
    service = CallBriefService(repo)
    timings = []
    brief = {}
    for _ in range(iterations):
        start = perf_counter()
        brief = service.build_call_brief(request, request_started_at=start)
        timings.append((perf_counter() - start) * 1000)
        validate_btc("call_brief", brief)
        if brief["profile_facts"].get("budget_vnd", {}).get("value") != 6000000:
            raise RuntimeError("BRIEF_DEMO_FAILED")
    if write_example:
        target = ROOT / "artifacts/call_brief.json"
        target.parent.mkdir(exist_ok=True)
        target.write_text(
            json.dumps(service.model_view(brief), ensure_ascii=False, indent=2) + "\n", "utf-8"
        )
    return {
        "schema_valid": True,
        "same_customer_returns": brief["is_returning"],
        "previous_sessions": brief["n_previous_sessions"],
        "fact_change": [first.writes[0].value, second.writes[0].value],
        "retry": policy.apply_observation(second_event).status,
        "must_not_ask": brief["must_not_ask"],
        "products_refreshed": len(brief["products_advised"]),
        "latency": {
            "scope": "local service: identity recheck + SQL + BTC mock tools + schema validation",
            "samples": len(timings),
            "median_ms": round(median(timings), 2),
            "max_ms": round(max(timings), 2),
            "all_within_5s": max(timings) <= 5000,
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-example", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            run_demo(os.environ.get("DATABASE_URL", DEFAULT_DSN), write_example=args.write_example),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
