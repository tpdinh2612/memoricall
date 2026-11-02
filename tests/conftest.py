import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from src.memory.database import SeedStore, migrate
from src.memory.models import Namespace
from src.memory.seed_adapter import load_seed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def raw_seed():
    return json.loads((ROOT / "data/btc/catalog/crm_seed.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def bundle():
    return load_seed(ROOT / "data/btc/catalog/crm_seed.json")


@pytest.fixture
def namespace():
    return Namespace(run_id=f"test-{uuid4()}", config="full", scenario_id="mem001")


@pytest.fixture(scope="session")
def dsn():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to run real PostgreSQL integration tests")
    migrate(value)
    return value


@pytest.fixture
def store(dsn, namespace):
    yield SeedStore(dsn)
    # Delete only this fixture's UUID namespace, never a global reset/TRUNCATE.
    with psycopg.connect(dsn) as conn:
        for table in (
            "facts",
            "seed_imports",
            "sessions",
            "customer_identities",
            "customers",
            "namespaces",
        ):
            conn.execute(
                f"DELETE FROM memory.{table} WHERE namespace_id=%s", (namespace.namespace_id,)
            )
