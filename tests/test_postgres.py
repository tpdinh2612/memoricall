from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.types.json import Jsonb

from src.memory.database import migrate
from src.memory.models import CustomerSource, Fact, IdentityRequest

pytestmark = pytest.mark.postgres


def make_fact(**updates):
    data = dict(
        fact_id="F1",
        customer_id="C001",
        scope_id="need:N1",
        key="budget_vnd",
        value=5000000,
        status="active",
        observed_at=datetime(2026, 10, 15, tzinfo=UTC),
        valid_from=datetime(2026, 10, 15, tzinfo=UTC),
        source=CustomerSource(session_id="S1", turn_id="T1"),
    )
    data.update(updates)
    return Fact(**data)


def test_postgres_and_pgvector_ready(dsn):
    migrate(dsn)
    with psycopg.connect(dsn) as conn:
        assert conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()
        assert conn.execute("SELECT '[1,0]'::vector <=> '[1,0]'::vector").fetchone()[0] == 0


def test_import_idempotence_and_actual_counts(store, namespace, bundle):
    assert store.import_seed(namespace, bundle)["status"] == "imported"
    assert store.import_seed(namespace, bundle)["status"] == "duplicate"
    assert store.counts(namespace) == {"customers": 50, "identities": 92, "sessions": 3, "facts": 0}


def test_concurrent_imports_are_serialized(store, namespace, bundle):
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(lambda _: store.import_seed(namespace, bundle)["status"], range(2))
        )
    assert sorted(statuses) == ["duplicate", "imported"]
    assert store.counts(namespace) == bundle.counts()


def test_changed_seed_not_overwritten(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    changed = bundle.model_copy(update={"sha256": "b" * 64})
    with pytest.raises(ValueError, match="seed changed"):
        store.import_seed(namespace, changed)
    assert store.counts(namespace) == bundle.counts()


def test_import_rolls_back_on_fk_failure(store, namespace, bundle):
    bad_identity = bundle.identities[-1].model_copy(update={"customer_id": "NONEXISTENT"})
    broken = bundle.model_copy(update={"identities": bundle.identities[:-1] + [bad_identity]})
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        store.import_seed(namespace, broken)
    assert store.counts(namespace) == {"customers": 0, "identities": 0, "sessions": 0, "facts": 0}


def test_identity_and_history_boundaries(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    ids = {(i.customer_id, i.kind): i.value for i in bundle.identities}
    shared = IdentityRequest(namespace=namespace, phone=ids["C034", "phone"])
    assert store.resolve(shared).candidate_ids == ["C034", "C035"]
    assert store.seed_history(shared) == []
    old = IdentityRequest(namespace=namespace, phone=ids["C031", "phone"])
    history = store.seed_history(old)
    assert len(history) == 1 and history[0].session_id == "S-OLD-1"
    assert history[0].started_at is None


def test_namespace_and_baseline_isolation(store, namespace, bundle, dsn):
    store.import_seed(namespace, bundle)
    phone = next(
        i.value for i in bundle.identities if i.customer_id == "C031" and i.kind == "phone"
    )
    baseline = namespace.model_copy(update={"config": "baseline_no_memory"})
    other = namespace.model_copy(update={"scenario_id": "other"})
    try:
        assert store.resolve(IdentityRequest(namespace=other, phone=phone)).status == "not_found"
        store.import_seed(baseline, bundle)
        request = IdentityRequest(namespace=baseline, phone=phone)
        assert store.resolve(request).customer_id == "C031"
        assert store.seed_history(request) == []
    finally:
        with psycopg.connect(dsn) as conn:
            for table in (
                "seed_imports",
                "sessions",
                "customer_identities",
                "customers",
                "namespaces",
            ):
                conn.execute(
                    f"DELETE FROM memory.{table} WHERE namespace_id=%s", (baseline.namespace_id,)
                )


def test_one_active_fact_per_scope_and_customer(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    store.insert_fact(namespace, make_fact())
    with pytest.raises(psycopg.errors.UniqueViolation):
        store.insert_fact(namespace, make_fact(fact_id="F2", value=6000000))
    # Same key may be active for a different need or customer.
    store.insert_fact(namespace, make_fact(fact_id="F3", scope_id="need:N2"))
    store.insert_fact(namespace, make_fact(fact_id="F4", customer_id="C002"))
    assert store.counts(namespace)["facts"] == 3


@pytest.mark.parametrize(
    "changes",
    [
        {"customer_id": "C002"},
        {"scope_id": "need:N2"},
        {"subject": "household"},
        {"key": "color", "value": "white"},
    ],
)
def test_supersedes_cannot_cross_binding(store, namespace, bundle, changes):
    store.import_seed(namespace, bundle)
    store.insert_fact(namespace, make_fact(status="superseded"))
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        store.insert_fact(namespace, make_fact(fact_id="F2", supersedes="F1", **changes))


def test_valid_fact_revision_links_and_survives_reimport(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    store.insert_fact(namespace, make_fact(status="superseded"))
    store.insert_fact(namespace, make_fact(fact_id="F2", supersedes="F1", value=6000000))
    store.import_seed(namespace, bundle)
    assert store.counts(namespace)["facts"] == 2


def test_fact_fk_does_not_cross_namespace(store, namespace, bundle):
    store.import_seed(namespace, bundle)
    other = namespace.model_copy(update={"scenario_id": "not-imported"})
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        store.insert_fact(other, make_fact())


@pytest.mark.parametrize("bad_value", [-1, True, "5tr", 2.5])
def test_sql_enforces_budget_type_without_pydantic(store, namespace, bundle, bad_value):
    store.import_seed(namespace, bundle)
    store.insert_fact(namespace, make_fact())
    with psycopg.connect(store.dsn) as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "UPDATE memory.facts SET value=%s WHERE namespace_id=%s",
                (Jsonb(bad_value), namespace.namespace_id),
            )


def test_db_resolution_matches_seed_resolution(store, namespace, bundle):
    from src.memory.identity import resolve_identity

    store.import_seed(namespace, bundle)
    for mapping in bundle.identities:
        request = IdentityRequest(namespace=namespace, **{mapping.kind: mapping.value})
        expected = resolve_identity(
            request,
            lambda ns, kind, value: {
                i.customer_id for i in bundle.identities if i.kind == kind and i.value == value
            },
        )
        assert store.resolve(request) == expected
