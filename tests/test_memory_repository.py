import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from jsonschema import Draft202012Validator, FormatChecker

from scripts.generate_schemas import contracts
from src.contracts.context import ContextRead
from src.contracts.events import FactCommand, MemoryEvent, ToolResult
from src.contracts.records import RepositoryRecord, ToolState
from src.memory.models import IdentityRequest, Namespace, ToolSource
from src.memory.repository import MemoryRepository, RepositoryError

ROOT = Path(__file__).resolve().parents[1]


def flow(namespace):
    data = json.loads((ROOT / "fixtures/contracts/v1/two_session.json").read_text("utf-8"))
    result = []
    for entry in data["flow"]:
        payload = entry["request"]
        payload["namespace"] = namespace.model_dump()
        cls = MemoryEvent if entry["kind"] == "event" else FactCommand
        result.append(cls.model_validate_json(json.dumps(payload)))
    return result


@pytest.fixture
def runtime(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    repo = MemoryRepository(store.dsn)
    identity = IdentityRequest(namespace=namespace, phone=bundle.identities[0].value)
    # Do not rely on input ordering for identity binding.
    identity = IdentityRequest(
        namespace=namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C001" and i.kind == "phone"
        ),
    )
    events = flow(namespace)
    repo.open_session(events[0], identity)
    request = ContextRead(
        identity=identity,
        session_id="S1",
        scope_ids=["customer", "need:N1"],
        as_of=events[-1].occurred_at + timedelta(days=1),
    )
    return repo, events, identity, request


def apply(repo, event, identity):
    return repo.write_events([event], identity=identity)[0]


def test_two_session_persistence_supersede_sources_and_retry(runtime):
    repo, events, identity, request = runtime
    for event in events[1:]:
        ack = apply(repo, event, identity)
        assert ack.revision == event.expected_revision + 1
    fresh = MemoryRepository(repo.dsn)
    request = request.model_copy(update={"session_id": "S2"})
    packet = fresh.read_context(request)
    for name, payload in [
        ("context_packet", packet.model_dump(mode="json")),
        ("context_read", request.model_dump(mode="json")),
    ]:
        Draft202012Validator(
            contracts()[name + ".schema.json"], format_checker=FormatChecker()
        ).validate(payload)
    for record in [packet.working, *packet.episodes]:
        wrapped = RepositoryRecord(namespace=identity.namespace, record=record)
        Draft202012Validator(
            contracts()["memory_record.schema.json"], format_checker=FormatChecker()
        ).validate(wrapped.model_dump(mode="json"))
    assert {f.key: f.value for f in packet.profile.facts} == {
        "budget_vnd": 6000000,
        "room_area_m2": 25,
    }
    assert [e.session_id for e in packet.episodes] == ["S1"]
    assert [(a.sku, a.price_quoted_vnd) for a in packet.episodes[0].advice] == [
        ("SKU-A", 4000000),
        ("SKU-B", 4500000),
    ]
    assert "selected_product" not in {f.key for f in packet.profile.facts}
    history = fresh.list_facts(request, include_history=True)
    assert len(history) == 3
    old = next(f for f in history if f.fact_id == "F-budget_vnd")
    assert old.status == "superseded" and old.valid_to == events[-1].fact.valid_from
    assert old.source.session_id == "S1"
    assert next(f for f in packet.profile.facts if f.key == "budget_vnd").source.session_id == "S2"
    ack = fresh.supersede_fact(events[-1])
    assert ack.status == "duplicate" and ack.revision == 2
    assert ack.writes[0].source == "call_2#turn1"
    assert fresh.get_working_state(identity.namespace, "S2").revision == 2
    assert fresh.get_episode(request, "S1").session_id == "S1"
    before = request.model_copy(update={"as_of": events[4].occurred_at})
    assert next(f.value for f in fresh.list_facts(before) if f.key == "budget_vnd") == 5000000


def test_pending_not_promoted_and_working_roundtrip(runtime):
    repo, events, identity, request = runtime
    repo.update_working_state(events[1])
    working = MemoryRepository(repo.dsn).get_working_state(identity.namespace, "S1")
    assert working.pending[0].value == 5000000
    assert working.revision == 2 and working.current_intent == "product_advice"
    RepositoryRecord(namespace=identity.namespace, record=working)
    assert repo.list_facts(request) == []
    assert repo.read_context(request).episodes == []


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("expected_revision", 7, "REVISION_CONFLICT"),
        ("turn_index", 0, "INVALID_CONTRACT"),
    ],
)
def test_invalid_revision_or_contract_is_safe(runtime, field, value, code):
    repo, events, _, _ = runtime
    command = events[2].model_copy(update={field: value})
    with pytest.raises(RepositoryError, match=code):
        repo.set_fact(command)


def test_event_collision_late_event_and_closed_session(runtime):
    repo, events, identity, _ = runtime
    repo.update_working_state(events[1])
    changed = events[1].model_copy(deep=True)
    changed.payload.observation.intent = "different"
    with pytest.raises(RepositoryError, match="EVENT_ID_CONFLICT"):
        apply(repo, changed, identity)
    late = events[2].model_copy(update={"occurred_at": events[0].occurred_at})
    # Revalidate catches future evidence even before the repository timestamp check.
    with pytest.raises(RepositoryError, match="INVALID_CONTRACT"):
        apply(repo, late, identity)
    for event in events[2:6]:
        apply(repo, event, identity)
    assert apply(repo, events[5], identity).status == "duplicate"
    request = ContextRead(
        identity=identity, session_id="S1", scope_ids=["need:N1"], as_of=events[5].occurred_at
    )
    assert repo.get_episode(request, "S1").outcome == "hen_goi_lai"
    late = events[1].model_copy(update={"event_id": "after-close", "expected_revision": 6})
    with pytest.raises(RepositoryError, match="SESSION_CLOSED"):
        apply(repo, late, identity)


def test_atomic_batch_rollback_including_receipts(runtime):
    repo, events, identity, request = runtime
    repo.update_working_state(events[1])
    bad = events[3].model_copy(update={"expected_revision": 99})
    with pytest.raises(RepositoryError, match="REVISION_CONFLICT"):
        repo.write_events([events[2], bad])
    assert repo.list_facts(request) == []
    assert repo.get_working_state(identity.namespace, "S1").revision == 2
    # The first event's receipt rolled back as well.
    assert repo.set_fact(events[2]).status == "applied"
    assert repo.write_events([events[2], events[3]])[0].status == "duplicate"


def test_supersede_insert_failure_rolls_back_old_fact(runtime):
    repo, events, identity, request = runtime
    for e in events[1:]:
        apply(repo, e, identity)
    request = request.model_copy(update={"session_id": "S2"})
    bad = events[-1].model_copy(deep=True)
    bad.event_id = "fail-after-old-update"
    bad.expected_revision = 2
    bad.target_fact_id = "F-budget-6"
    bad.fact.supersedes = "F-budget-6"
    # Existing different fact_id triggers INSERT failure after the UPDATE.
    bad.fact.fact_id = "F-room_area_m2"
    with pytest.raises(RepositoryError, match="CONSTRAINT_CONFLICT"):
        repo.supersede_fact(bad)
    assert repo.get_fact(request, "F-budget-6").status == "active"
    assert repo.get_working_state(identity.namespace, "S2").revision == 2


@pytest.mark.parametrize(
    "change,code",
    [
        ({"customer_id": "C002"}, "CUSTOMER_MISMATCH"),
        ({"scope_id": "need:N2"}, "SCOPE_MISMATCH"),
        ({"subject": "household"}, "SUPERSEDE_BINDING_MISMATCH"),
        ({"key": "room_area_m2"}, "SUPERSEDE_BINDING_MISMATCH"),
    ],
)
def test_cross_binding_supersede_rejected(runtime, change, code):
    repo, events, identity, _ = runtime
    for e in events[1:-1]:
        apply(repo, e, identity)
    bad = events[-1].model_copy(deep=True)
    bad.fact = bad.fact.model_copy(update=change)
    with pytest.raises(RepositoryError, match=code):
        repo.supersede_fact(bad)


def test_retract_preserves_history(runtime):
    repo, events, identity, request = runtime
    for e in events[1:4]:
        apply(repo, e, identity)
    command = FactCommand(
        namespace=identity.namespace,
        event_id="delete",
        session_id="S1",
        turn_id="T2",
        turn_index=2,
        occurred_at=events[4].occurred_at,
        expected_revision=4,
        op="delete",
        target_fact_id="F-budget_vnd",
    )
    assert repo.retract_fact(command).writes[0].op == "delete"
    assert [f.key for f in repo.list_facts(request)] == ["room_area_m2"]
    assert {f.status for f in repo.list_facts(request, include_history=True)} == {
        "active",
        "retracted",
    }


def test_concurrent_retry_and_first_fact_writer(runtime):
    repo, events, identity, request = runtime
    with ThreadPoolExecutor(2) as pool:
        acks = list(pool.map(lambda _: repo.update_working_state(events[1]), range(2)))
    assert sorted(a.status for a in acks) == ["applied", "duplicate"]
    second = events[2].model_copy(update={"event_id": "competing-first"}, deep=True)
    second.fact.fact_id = "F-competing"

    def write(e):
        try:
            return repo.set_fact(e).status
        except RepositoryError as exc:
            return str(exc)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(write, [events[2], second]))
    assert sorted(results) == ["REVISION_CONFLICT", "applied"]
    assert len(repo.list_facts(request)) == 1


def test_concurrent_supersede_one_active(runtime):
    repo, events, identity, request = runtime
    for e in events[1:-1]:
        apply(repo, e, identity)
    other = events[-1].model_copy(update={"event_id": "competing-super"}, deep=True)
    other.fact.fact_id = "F-other"

    def write(e):
        try:
            return repo.supersede_fact(e).status
        except RepositoryError as exc:
            return str(exc)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(write, [events[-1], other]))
    assert sorted(results) == ["REVISION_CONFLICT", "applied"]
    request = request.model_copy(update={"session_id": "S2"})
    assert len([f for f in repo.list_facts(request) if f.key == "budget_vnd"]) == 1


def test_unresolved_shared_phone_cannot_read_or_write(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    repo = MemoryRepository(store.dsn)
    identity = IdentityRequest(
        namespace=namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C034" and i.kind == "phone"
        ),
    )
    e = flow(namespace)[0].model_copy(deep=True)
    with pytest.raises(RepositoryError, match="IDENTITY_BINDING_MISMATCH"):
        repo.open_session(e, identity)
    e.payload.session.customer_id = None
    assert repo.open_session(e, identity).warnings == ["IDENTITY_UNRESOLVED"]
    events = flow(namespace)
    repo.update_working_state(events[1])
    req = ContextRead(
        identity=identity,
        session_id="S1",
        scope_ids=["customer", "need:N1"],
        as_of=events[-1].occurred_at,
    )
    packet = repo.read_context(req)
    assert packet.profile is None and packet.episodes == []
    assert packet.identity_status == "ambiguous" and packet.working.customer_id is None
    assert (
        "C034" not in packet.model_dump_json() and "candidate_ids" not in packet.model_dump_json()
    )
    with pytest.raises(RepositoryError, match="IDENTITY_UNRESOLVED"):
        repo.set_fact(events[2])


def test_baseline_current_working_and_namespace_isolation(store, namespace, bundle):
    baseline = Namespace(run_id=namespace.run_id, config="baseline_no_memory", scenario_id="mem001")
    try:
        store.import_seed(baseline, bundle)
        repo = MemoryRepository(store.dsn)
        events = flow(baseline)
        identity = IdentityRequest(
            namespace=baseline,
            phone=next(
                i.value for i in bundle.identities if i.customer_id == "C001" and i.kind == "phone"
            ),
        )
        for e in events:
            apply(repo, e, identity)
        request = ContextRead(
            identity=identity,
            session_id="S2",
            scope_ids=["customer", "need:N1"],
            as_of=events[-1].occurred_at,
        )
        packet = repo.read_context(request)
        assert packet.profile is None and packet.episodes == [] and packet.working.revision == 2
        assert {f.fact_id for f in repo.list_facts(request)} == {"F-budget-6"}
        with pytest.raises(RepositoryError, match="SESSION_NOT_FOUND"):
            repo.get_working_state(namespace, "S2")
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


def test_tool_errors_not_business_success(runtime):
    repo, events, identity, _ = runtime
    error = events[1].model_copy(deep=True)
    error.payload = ToolResult(
        result=ToolState(
            tool_call_id="TC1", name="order.create", status="error", error_code="OUT_OF_STOCK"
        )
    )
    repo.update_working_state(error)
    command = events[2].model_copy(deep=True)
    command.fact.key = "order_id"
    command.fact.value = "OD1"
    command.fact.scope_id = "order:OD1"
    command.fact.source = ToolSource(session_id="S1", tool_call_id="TC1", result_ref="TC1")
    with pytest.raises(RepositoryError, match="TOOL_EVIDENCE_REQUIRED"):
        repo.set_fact(command)
    assert repo.get_working_state(identity.namespace, "S1").tools[0].status == "error"


def test_successful_tool_evidence_and_business_date(runtime):
    repo, events, identity, request = runtime
    result = events[1].model_copy(deep=True)
    result.payload = ToolResult(
        result=ToolState(tool_call_id="TC1", name="order.create", status="success", order_id="OD1")
    )
    repo.update_working_state(result)
    command = events[2].model_copy(deep=True)
    command.fact.key = "order_id"
    command.fact.value = "OD1"
    command.fact.scope_id = "order:OD1"
    command.fact.source = ToolSource(session_id="S1", tool_call_id="TC1", result_ref="TC1")
    repo.set_fact(command)
    request.scope_ids = ["order:OD1"]
    assert repo.list_facts(request)[0].value == "OD1"
    assert repo.get_working_state(identity.namespace, "S1").revision == 3


def test_unmasked_pii_rejected_before_persistence(runtime):
    repo, events, identity, _ = runtime
    bad = events[1].model_copy(deep=True)
    bad.payload.observation.normalized_text_redacted = "CCCD 123456789012"
    with pytest.raises(RepositoryError, match="^INVALID_CONTRACT$") as err:
        repo.update_working_state(bad)
    assert "123456789012" not in str(err.value)
    assert repo.get_working_state(identity.namespace, "S1").revision == 1
    with psycopg.connect(repo.dsn) as conn:
        rows = conn.execute(
            "SELECT payload FROM memory.write_audit WHERE namespace_id=%s",
            (identity.namespace.namespace_id,),
        ).fetchall()
    assert "123456789012" not in json.dumps(rows)


@pytest.mark.parametrize("field", ["run_id", "scenario_id"])
def test_run_and_scenario_read_isolation(runtime, field):
    repo, _, identity, request = runtime
    other = identity.namespace.model_copy(update={field: "another"})
    request.identity = identity.model_copy(update={"namespace": other})
    with pytest.raises(RepositoryError, match="SESSION_NOT_FOUND"):
        repo.read_context(request)


def test_need_scope_read_filter(runtime):
    repo, events, identity, request = runtime
    for e in events[1:]:
        apply(repo, e, identity)
    request.session_id = "S2"
    request.scope_ids = ["need:OTHER"]
    packet = repo.read_context(request)
    assert packet.profile.facts == [] and packet.episodes == []


def test_seed_episodes_idempotent_no_double_count(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    store.import_seed(namespace, bundle)
    with psycopg.connect(store.dsn) as conn:
        rows = conn.execute(
            "SELECT payload FROM memory.episodes WHERE namespace_id=%s", (namespace.namespace_id,)
        ).fetchall()
    assert len(rows) == 3
    assert {r[0]["session_id"] for r in rows} == {s.session_id for s in bundle.sessions}
    assert all(r[0]["source"]["kind"] == "seed" and not r[0]["fact_ids"] for r in rows)


def test_numeric_turn_order_and_late_observation(runtime):
    repo, events, identity, _ = runtime
    obs = events[1].model_copy(deep=True)
    obs.turn_id = obs.payload.observation.turn_id = "T10"
    obs.turn_index = obs.payload.observation.turn_index = 10
    obs.payload.observation.candidate_facts = []
    repo.update_working_state(obs)
    old = events[1].model_copy(update={"event_id": "late", "expected_revision": 2})
    with pytest.raises(RepositoryError, match="LATE_EVENT"):
        repo.update_working_state(old)
    assert repo.get_working_state(identity.namespace, "S1").last_turn_index == 10


def test_unknown_customer_identity_cannot_read_existing_session(runtime, bundle):
    repo, _, identity, request = runtime
    request.identity = IdentityRequest(
        namespace=identity.namespace,
        phone=next(
            i.value for i in bundle.identities if i.customer_id == "C002" and i.kind == "phone"
        ),
    )
    with pytest.raises(RepositoryError, match="IDENTITY_BINDING_MISMATCH"):
        repo.read_context(request)
