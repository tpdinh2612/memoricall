import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter, sleep

import psycopg
import pytest
from jsonschema import Draft202012Validator, FormatChecker

from scripts.generate_schemas import contracts
from src.contracts.btc import validate_btc
from src.contracts.context import ContextRead
from src.contracts.events import FactCommand, MemoryEvent
from src.contracts.services import DeleteMemoryRequest
from src.memory.call_brief import CallBriefService
from src.memory.delete_memory import delete_memory
from src.memory.freshness import FreshnessConfig, fresh_facts
from src.memory.models import IdentityRequest
from src.memory.policy import MemoryPolicy, WritePolicyConfig
from src.memory.repository import MemoryRepository, RepositoryError

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def service_runtime(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    repo = MemoryRepository(store.dsn)
    phone = next(
        i.value for i in bundle.identities if i.customer_id == "C001" and i.kind == "phone"
    )
    identity = IdentityRequest(namespace=namespace, phone=phone)
    data = json.loads((ROOT / "fixtures/contracts/v1/two_session.json").read_text("utf-8"))
    events = []
    for entry in data["flow"]:
        payload = dict(entry["request"], namespace=namespace.model_dump())
        cls = MemoryEvent if entry["kind"] == "event" else FactCommand
        events.append(cls.model_validate_json(json.dumps(payload)))
    repo.open_session(events[0], identity)
    read = ContextRead(
        identity=identity,
        session_id="S1",
        scope_ids=["customer", "need:N1"],
        as_of=events[-1].occurred_at + timedelta(seconds=10),
    )
    return repo, identity, events, read


def observation(rt, changes=None, turn=1):
    repo, identity, events, _ = rt
    data = events[1].model_dump(mode="json")
    data.update(
        event_id=f"policy-turn-{turn}",
        turn_id=f"T{turn}",
        turn_index=turn,
        occurred_at=(events[0].occurred_at + timedelta(seconds=turn + 10)).isoformat(),
        expected_revision=repo.get_working_state(identity.namespace, "S1").revision,
    )
    obs = data["payload"]["observation"]
    obs.update(turn_id=f"T{turn}", turn_index=turn)
    for c in obs["candidate_facts"]:
        c["source"]["turn_id"] = f"T{turn}"
        c.update(changes or {})
    return MemoryEvent.model_validate_json(json.dumps(data))


def full_flow(rt):
    repo, identity, events, read = rt
    for event in events[1:]:
        event = event.model_copy(deep=True)
        if isinstance(event, MemoryEvent) and event.payload.type == "agent_advice":
            event.payload.items[0].sku = "SKU-AP-PRO"
            event.payload.items[1].sku = "SKU-XM-4P"
        repo.write_events([event], identity=identity)
    read.session_id = "S2"
    return repo, identity, events, read


def test_policy_automatically_supersedes_and_reaffirms(service_runtime):
    rt = service_runtime
    repo, identity, _, read = rt
    policy = MemoryPolicy(repo)
    one = policy.apply_observation(observation(rt))
    two = policy.apply_observation(observation(rt, {"value": 6000000}, turn=2))
    three = policy.apply_observation(observation(rt, {"value": 6000000}, turn=3))
    assert one.decisions[0].reason == "SET"
    assert two.decisions[0].reason == "SUPERSEDED"
    assert three.decisions[0].reason == "REAFFIRMED"
    assert len(repo.list_facts(read)) == 1 and repo.list_facts(read)[0].value == 6000000
    assert len(repo.list_facts(read, include_history=True)) == 3
    assert repo.get_working_state(identity.namespace, "S1").pending == []
    Draft202012Validator(
        contracts()["memory_policy_result.schema.json"], format_checker=FormatChecker()
    ).validate(three.model_dump(mode="json"))


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"confidence": 0.6}, "CONFIRM_LOW_CONFIDENCE"),
        ({"polarity": "negative"}, "CONFIRM_UNCERTAIN_OR_NEGATED"),
        ({"certainty": "hypothetical"}, "CONFIRM_UNCERTAIN_OR_NEGATED"),
        ({"scope_hint": "need:OTHER"}, "CONFIRM_SCOPE"),
        ({"subject": "third_party"}, "CONFIRM_THIRD_PARTY"),
        ({"scope_hint": None}, "CONFIRM_SCOPE"),
        (
            {"key": "order_id", "value": "OD1", "unit": None, "scope_hint": "order:OD1"},
            "BUSINESS_TOOL_REQUIRED",
        ),
    ],
)
def test_policy_holds_unsafe_evidence(service_runtime, changes, reason):
    repo, identity, _, read = service_runtime
    result = MemoryPolicy(repo).apply_observation(observation(service_runtime, changes))
    assert result.decisions[0].reason == reason and result.writes == []
    assert repo.list_facts(read) == []
    assert len(repo.get_working_state(identity.namespace, "S1").pending) == 1


@pytest.mark.parametrize("key,value", [("color", "đen"), ("size", "42"), ("budget_vnd", 6000000)])
def test_policy_conflict_keys(service_runtime, key, value):
    policy = MemoryPolicy(service_runtime[0])
    unit = "VND" if key == "budget_vnd" else None
    old = 5000000 if key == "budget_vnd" else "cũ"
    policy.apply_observation(observation(service_runtime, {"key": key, "value": old, "unit": unit}))
    ack = policy.apply_observation(
        observation(service_runtime, {"key": key, "value": value, "unit": unit}, 2)
    )
    assert ack.writes[0].op == "supersede" and ack.writes[0].value == value


def test_confirmation_queue_survives_next_turn_and_clears(service_runtime):
    repo, identity, _, _ = service_runtime
    policy = MemoryPolicy(repo)
    policy.apply_observation(observation(service_runtime, {"confidence": 0.5}))
    policy.apply_observation(
        observation(service_runtime, {"key": "color", "value": "đen", "unit": None}, 2)
    )
    assert [c.key for c in repo.get_working_state(identity.namespace, "S1").pending] == [
        "budget_vnd"
    ]
    policy.apply_observation(observation(service_runtime, {"confidence": 0.95}, 3))
    assert not repo.get_working_state(identity.namespace, "S1").pending


def test_policy_retry_concurrency_and_conflicting_candidates(service_runtime):
    policy = MemoryPolicy(service_runtime[0])
    event = observation(service_runtime)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(policy.apply_observation, [event, event]))
    assert sorted(r.status for r in results) == ["applied", "duplicate"]
    bad = event.model_copy(deep=True)
    bad.payload.observation.candidate_facts[0].value = 9000000
    with pytest.raises(RepositoryError, match="EVENT_ID_CONFLICT"):
        policy.apply_observation(bad)
    next_event = observation(service_runtime, turn=2)
    second = next_event.payload.observation.candidate_facts[0].model_copy(update={"value": 7000000})
    next_event.payload.observation.candidate_facts.append(second)
    held = policy.apply_observation(next_event)
    assert {d.reason for d in held.decisions} == {"CONFIRM_CONFLICTING_CANDIDATES"}


def test_policy_failure_rolls_back_observation_and_receipt(service_runtime, monkeypatch):
    repo, identity, _, _ = service_runtime
    original = repo._fact

    def broken(*args):
        original(*args)
        raise RuntimeError("injected failure")

    monkeypatch.setattr(repo, "_fact", broken)
    with pytest.raises(RuntimeError, match="injected"):
        MemoryPolicy(repo).apply_observation(observation(service_runtime))
    assert repo.get_working_state(identity.namespace, "S1").revision == 1
    with psycopg.connect(repo.dsn) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM memory.facts WHERE namespace_id=%s",
                (identity.namespace.namespace_id,),
            ).fetchone()[0]
            == 0
        )


def test_call_brief_schema_freshness_prices_and_redacted_model(service_runtime):
    repo, identity, _, read = full_flow(service_runtime)
    brief = CallBriefService(repo).build_call_brief(read)
    validate_btc("call_brief", brief)
    assert brief["is_returning"] and brief["n_previous_sessions"] == 1
    assert brief["last_session"]["channel"] == "hotline"
    assert {"budget_vnd", "room_area_m2"} <= set(brief["must_not_ask"])
    assert brief["profile_facts"]["budget_vnd"]["value"] == 6000000
    assert "25" in brief["suggested_opening"] and "6,000,000" in brief["suggested_opening"]
    assert len(brief["products_advised"]) == 2
    for p in brief["products_advised"]:
        assert p["current_quote"]["on"] == read.as_of.date().isoformat()
        assert "_internal" not in json.dumps(p)
    assert brief["latency_ms"] < 5000
    assert identity.phone not in json.dumps(CallBriefService.model_view(brief))


def test_old_facts_require_confirmation_without_db_mutation(service_runtime):
    repo, _, _, read = full_flow(service_runtime)
    read.as_of += timedelta(days=241)
    brief = CallBriefService(repo).build_call_brief(read)
    assert brief["must_not_ask"] == [] and brief["profile_facts"] == {}
    assert any(w.startswith("stale_fact:budget_vnd") for w in brief["stale_warnings"])
    assert any(w.startswith("old_history:") for w in brief["stale_warnings"])
    assert len(repo.list_facts(read)) == 2


def test_seed_eight_month_history_never_invents_facts_or_exposes_address(service_runtime, bundle):
    repo, identity, events, read = service_runtime
    identity = IdentityRequest(
        namespace=identity.namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C031" and i.kind == "phone"
        ),
    )
    opening = events[0].model_copy(deep=True)
    opening.event_id = "old-customer-open"
    opening.session_id = opening.payload.session.session_id = "C031-current"
    opening.payload.session.customer_id = "C031"
    opening.payload.session.source.session_id = "C031-current"
    repo.open_session(opening, identity)
    read.identity = identity
    read.session_id = "C031-current"
    brief = CallBriefService(repo).build_call_brief(read)
    assert brief["is_returning"] and brief["n_previous_sessions"] == 1
    assert brief["must_not_ask"] == [] and brief["profile_facts"] == {}
    assert "Hoàng Cầu" not in json.dumps(brief, ensure_ascii=False)
    assert any(w.startswith("old_history:") for w in brief["stale_warnings"])


def test_call_brief_timeout_and_tool_error_are_safe(service_runtime):
    repo, _, _, read = full_flow(service_runtime)

    class Slow:
        def execute(self, *args, **kwargs):
            sleep(0.4)
            return {"error": "unavailable"}

    start = perf_counter()
    brief = CallBriefService(repo, Slow(), timeout_s=0.05).build_call_brief(read)
    assert perf_counter() - start < 0.3
    assert not brief["profile_facts"] and brief["stale_warnings"]

    class Failed:
        def execute(self, *args, **kwargs):
            raise RuntimeError("SECRET-DSN")

    brief = CallBriefService(repo, Failed()).build_call_brief(read)
    assert brief["is_returning"] and any("unverified" in w for w in brief["stale_warnings"])
    assert "SECRET-DSN" not in json.dumps(brief)


def test_stale_promo_and_stock_are_checked_on_business_date(service_runtime):
    service_runtime[2][4].payload.items[0].promo_code = "OLD"
    repo, _, _, read = full_flow(service_runtime)

    class Reader:
        def __init__(self):
            self.calls = []

        def execute(self, name, args, *, call_date):
            self.calls.append((name, call_date))
            if name == "pricing.get_quote":
                return {"final_price_vnd": 123, "expired_promos": ["OLD"], "applied_promos": []}
            if name == "inventory.check":
                return {"in_stock": False}
            return {"orders": []}

    reader = Reader()
    brief = CallBriefService(repo, reader).build_call_brief(read)
    assert all(day == read.as_of.date() for _, day in reader.calls)
    assert all(not p["in_stock"] for p in brief["products_advised"])
    assert any("price_changed" in w for w in brief["stale_warnings"])
    product = next(p for p in brief["products_advised"] if p["sku"] == "SKU-AP-PRO")
    assert product["promo_still_active"] is False
    assert any("historical_promo_not_confirmed" in w for w in brief["stale_warnings"])


def test_delete_memory_is_atomic_idempotent_and_blocks_old_replay(service_runtime, store, bundle):
    repo, identity, events, read = full_flow(service_runtime)
    request = DeleteMemoryRequest(identity=identity, request_id="forget-1", effective_at=read.as_of)
    ack = delete_memory(repo, request)
    assert ack.counts["facts"] == 3 and ack.counts["sessions"] == 2
    assert delete_memory(repo, request).status == "duplicate"
    with pytest.raises(RepositoryError, match="DELETED_HISTORY"):
        repo.open_session(events[0], identity)
    with pytest.raises(RepositoryError, match="SESSION_NOT_FOUND"):
        repo.read_context(read)
    assert store.resolve(identity).status == "resolved"
    assert store.counts(identity.namespace)["customers"] == 50
    later = events[0].model_copy(deep=True)
    later.event_id = "after-deletion"
    later.session_id = later.payload.session.session_id = "S3"
    later.payload.session.source.session_id = "S3"
    later.occurred_at = later.payload.session.started_at = read.as_of + timedelta(seconds=1)
    later.payload.session.call_date = later.occurred_at.date()
    assert repo.open_session(later, identity).status == "applied"
    store.import_seed(identity.namespace, bundle)
    with psycopg.connect(repo.dsn) as conn:
        nid = identity.namespace.namespace_id
        assert (
            conn.execute(
                "SELECT count(*) FROM memory.policy_receipts WHERE namespace_id=%s", (nid,)
            ).fetchone()[0]
            == 0
        )
        assert [
            r[0]
            for r in conn.execute(
                "SELECT session_id FROM memory.working_states WHERE namespace_id=%s", (nid,)
            ).fetchall()
        ] == ["S3"]
        assert (
            conn.execute(
                "SELECT count(*) FROM memory.episodes WHERE namespace_id=%s", (nid,)
            ).fetchone()[0]
            == 3
        )


def test_delete_seed_history_does_not_resurrect_after_import(service_runtime, store, bundle):
    repo, identity, _, read = service_runtime
    other = IdentityRequest(
        namespace=identity.namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C031" and i.kind == "phone"
        ),
    )
    request = DeleteMemoryRequest(identity=other, request_id="forget-seed", effective_at=read.as_of)
    delete_memory(repo, request)
    assert store.seed_history(other) == []
    store.import_seed(other.namespace, bundle)
    assert store.seed_history(other) == []
    assert repo.get_working_state(identity.namespace, "S1").customer_id == "C001"


def test_delete_rejects_ambiguous_identity_or_older_clock(service_runtime, bundle):
    repo, identity, _, read = full_flow(service_runtime)
    shared = IdentityRequest(
        namespace=identity.namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C034" and i.kind == "phone"
        ),
    )
    with pytest.raises(RepositoryError, match="IDENTITY_UNRESOLVED"):
        delete_memory(
            repo, DeleteMemoryRequest(identity=shared, request_id="bad", effective_at=read.as_of)
        )
    with pytest.raises(RepositoryError, match="DELETE_TIME_BEFORE_MEMORY"):
        delete_memory(
            repo,
            DeleteMemoryRequest(
                identity=identity, request_id="bad", effective_at=read.as_of - timedelta(days=1)
            ),
        )
    assert repo.get_profile(read).facts


def test_configurable_ttl_and_confidence(service_runtime):
    repo, _, _, read = service_runtime
    MemoryPolicy(repo, WritePolicyConfig(min_confidence=0.9)).apply_observation(
        observation(service_runtime, {"confidence": 0.88})
    )
    assert not repo.list_facts(read)
    fact = service_runtime[2][2].fact
    at = fact.observed_at + timedelta(days=31)
    assert not fresh_facts([fact], at, FreshnessConfig())[0]
    assert fresh_facts([fact], at, FreshnessConfig(fact_ttl_days={"budget_vnd": 60}))[0]


def test_original_main_btc_data_matches_protected_snapshot():
    manifest = json.loads((ROOT / "data/btc/SOURCE_MANIFEST.json").read_text("utf-8"))
    for name in manifest["sha256"]:
        if name != "README.md":
            assert (ROOT / name).read_bytes() == (ROOT / "data/btc" / name).read_bytes()


def test_shared_phone_brief_never_calls_business_or_loads_history(service_runtime, bundle):
    repo, identity, events, read = service_runtime
    shared = IdentityRequest(
        namespace=identity.namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C034" and i.kind == "phone"
        ),
    )
    event = events[0].model_copy(deep=True)
    event.event_id = "shared-open"
    event.session_id = event.payload.session.session_id = "shared"
    event.payload.session.source.session_id = "shared"
    event.payload.session.customer_id = None
    repo.open_session(event, shared)
    read.identity = shared
    read.session_id = "shared"

    class Unused:
        def execute(self, *args, **kwargs):
            raise AssertionError("business must not be called")

    brief = CallBriefService(repo, Unused()).build_call_brief(read)
    assert (
        brief["profile_facts"] == {} and brief["products_advised"] == [] and brief["orders"] == []
    )
    assert brief["n_previous_sessions"] == 0 and not brief["must_not_ask"]
    assert "identity_unresolved:no_customer_history" in brief["stale_warnings"]


def test_delete_failure_restores_all_memory(service_runtime, monkeypatch):
    import importlib
    from contextlib import contextmanager

    module = importlib.import_module("src.memory.delete_memory")
    repo, identity, _, read = full_flow(service_runtime)
    original = psycopg.connect

    @contextmanager
    def interrupted(*args, **kwargs):
        with original(*args, **kwargs) as conn:

            class Proxy:
                def execute(self, query, *params):
                    if isinstance(query, str) and "INSERT INTO memory.memory_deletions" in query:
                        raise RuntimeError("injected deletion failure")
                    return conn.execute(query, *params)

            yield Proxy()

    with monkeypatch.context() as scoped:
        scoped.setattr(module.psycopg, "connect", interrupted)
        with pytest.raises(RuntimeError, match="injected deletion failure"):
            delete_memory(
                repo,
                DeleteMemoryRequest(
                    identity=identity, request_id="rollback", effective_at=read.as_of
                ),
            )
    assert len(repo.list_facts(read, include_history=True)) == 3
    assert repo.read_context(read).episodes


def test_resolved_alias_with_shared_phone_does_not_read_other_customers_orders(
    service_runtime, bundle
):
    repo, identity, events, read = service_runtime
    alias = next(i for i in bundle.identities if i.customer_id == "C034" and i.kind == "fb_id")
    verified = IdentityRequest(namespace=identity.namespace, fb_id=alias.value)
    opening = events[0].model_copy(deep=True)
    opening.event_id = "alias-open"
    opening.session_id = opening.payload.session.session_id = "alias-session"
    opening.payload.session.source.session_id = "alias-session"
    opening.payload.session.customer_id = "C034"
    repo.open_session(opening, verified)
    read.identity = verified
    read.session_id = "alias-session"

    class NoCustomerTools:
        def execute(self, name, *args, **kwargs):
            assert name not in ("order.status", "pricing.get_quote")
            return {"in_stock": True}

    brief = CallBriefService(repo, NoCustomerTools()).build_call_brief(read)
    assert brief["orders"] == []
    assert "shared_phone:customer_pricing_and_orders_unverified" in brief["stale_warnings"]


def test_baseline_brief_has_no_cross_session_context(store, namespace, bundle):
    baseline = namespace.model_copy(update={"config": "baseline_no_memory"})
    store.import_seed(baseline, bundle)
    try:
        repo = MemoryRepository(store.dsn)
        identity = IdentityRequest(
            namespace=baseline,
            phone=next(
                i.value for i in bundle.identities if i.customer_id == "C001" and i.kind == "phone"
            ),
        )
        raw = json.loads((ROOT / "fixtures/contracts/v1/two_session.json").read_text("utf-8"))[
            "flow"
        ][0]["request"]
        raw["namespace"] = baseline.model_dump()
        repo.open_session(MemoryEvent.model_validate_json(json.dumps(raw)), identity)
        request = ContextRead(
            identity=identity,
            session_id="S1",
            scope_ids=["customer", "need:N1"],
            as_of=datetime(2026, 10, 16, tzinfo=UTC),
        )
        brief = CallBriefService(repo).build_call_brief(request)
        assert (
            brief["profile_facts"] == {}
            and brief["orders"] == []
            and brief["products_advised"] == []
        )
        assert "baseline:cross_session_memory_disabled" in brief["stale_warnings"]
    finally:
        with psycopg.connect(store.dsn) as conn:
            for table in (
                "facts",
                "seed_imports",
                "sessions",
                "customer_identities",
                "customers",
                "namespaces",
            ):
                conn.execute(
                    f"DELETE FROM memory.{table} WHERE namespace_id=%s", (baseline.namespace_id,)
                )
