"""Reproducible DB demo using actual BTC seed, without printing PII."""

import json
import os

from scripts.import_crm_seed import DEFAULT_DSN, ROOT
from src.memory.database import SeedStore, migrate
from src.memory.models import IdentityRequest, Namespace
from src.memory.seed_adapter import load_seed


def run_demo(dsn: str) -> dict:
    bundle = load_seed(ROOT / "data/btc/catalog/crm_seed.json")
    ns = Namespace(run_id="mem001-demo", config="full", scenario_id="crm-seed")
    migrate(dsn)
    store = SeedStore(dsn)
    imported = store.import_seed(ns, bundle)
    repeated = store.import_seed(ns, bundle)
    identity = {(i.customer_id, i.kind): i.value for i in bundle.identities}
    cases = {
        "unique_phone": {"phone": identity["C001", "phone"]},
        "known_zalo": {"zalo_id": identity["C001", "zalo_id"]},
        "shared_phone": {"phone": identity["C034", "phone"]},
        "unknown": {"fb_id": "synthetic.unlinked.mem001"},
        "conflict": {"phone": identity["C002", "phone"], "fb_id": identity["C001", "fb_id"]},
    }
    results = {
        name: store.resolve(IdentityRequest(namespace=ns, **values)).model_view()
        for name, values in cases.items()
    }
    return {
        "import": imported,
        "reimport": repeated,
        "counts": store.counts(ns),
        "identity_results_redacted": results,
        "shared_phone_history_count": len(
            store.seed_history(IdentityRequest(namespace=ns, **cases["shared_phone"]))
        ),
    }


if __name__ == "__main__":
    print(json.dumps(run_demo(os.environ.get("DATABASE_URL", DEFAULT_DSN)), indent=2))
