"""Two-session local store demo, verified through a separate Python process."""

import argparse
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

from scripts.import_crm_seed import DEFAULT_DSN
from src.contracts.context import ContextRead
from src.contracts.events import FactCommand, MemoryEvent
from src.memory.database import SeedStore, migrate
from src.memory.models import IdentityRequest, Namespace
from src.memory.repository import MemoryRepository
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]


def namespace(run_id: str) -> Namespace:
    return Namespace(run_id=run_id, config="full", scenario_id="two-session-budget")


def identity(ns: Namespace) -> IdentityRequest:
    seed = load_seed(ROOT / "data/btc/catalog/crm_seed.json")
    phone = next(i.value for i in seed.identities if i.customer_id == "C001" and i.kind == "phone")
    return IdentityRequest(namespace=ns, phone=phone)


def snapshot(dsn: str, run_id: str) -> dict:
    ns = namespace(run_id)
    repo = MemoryRepository(dsn)
    working = repo.get_working_state(ns, "S2")
    request = ContextRead(
        identity=identity(ns),
        session_id="S2",
        scope_ids=["customer", "need:N1"],
        as_of=working.last_event_at + timedelta(seconds=1),
    )
    packet = repo.read_context(request)
    if packet.profile is None:
        raise RuntimeError("DEMO_PROFILE_MISSING")
    values = {f.key: f.value for f in packet.profile.facts}
    if values != {"budget_vnd": 6000000, "room_area_m2": 25} or len(packet.episodes) != 1:
        raise RuntimeError("DEMO_ASSERTION_FAILED")
    return {
        "profile": values,
        "previous_sessions": len(packet.episodes),
        "advice_quotes": len(packet.episodes[0].advice),
        "working_revision": working.revision,
        "history_records": len(repo.list_facts(request, include_history=True)),
    }


def run_demo(dsn: str, run_id: str = "mem002-local") -> dict:
    ns = namespace(run_id)
    migrate(dsn)
    seed = load_seed(ROOT / "data/btc/catalog/crm_seed.json")
    SeedStore(dsn).import_seed(ns, seed)
    repo = MemoryRepository(dsn)
    data = json.loads((ROOT / "fixtures/contracts/v1/two_session.json").read_text("utf-8"))
    acks = []
    for entry in data["flow"]:
        payload = dict(entry["request"], namespace=ns.model_dump())
        model = MemoryEvent if entry["kind"] == "event" else FactCommand
        event = model.model_validate_json(json.dumps(payload))
        ack = repo.write_events([event], identity=identity(ns))[0]
        if ack.revision != entry["expected"]["revision"] or ack.status not in {
            "applied",
            "duplicate",
        }:
            raise RuntimeError("DEMO_ACK_MISMATCH")
        acks.append(ack.status)
    env = dict(os.environ, DATABASE_URL=dsn, PGCONNECT_TIMEOUT="5")
    child = subprocess.run(
        [sys.executable, "-m", "scripts.demo_mem002", "--read-run-id", run_id],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    if child.returncode:
        raise RuntimeError("DEMO_FRESH_PROCESS_FAILED")
    return {
        "fresh_process": True,
        **json.loads(child.stdout),
        "event_statuses": acks,
        "retry": repo.write_events([event])[0].status,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", default="mem002-local")
    parser.add_argument("--read-run-id")
    args = parser.parse_args()
    dsn = os.environ.get("DATABASE_URL", DEFAULT_DSN)
    print(
        json.dumps(
            snapshot(dsn, args.read_run_id) if args.read_run_id else run_demo(dsn, args.run_id),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
