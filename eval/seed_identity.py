"""Seed only reviewed scenario identities into one isolated evaluation database."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import psycopg

from src.agent.live_memory import LIVE_NAMESPACE
from src.memory.database import SeedStore, migrate
from src.memory.models import Customer, IdentityMapping, SeedSource
from src.memory.seed_adapter import SeedBundle
from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[1]


def load(dataset: Path) -> SeedBundle:
    customers, identities = [], []
    phones: dict[str, str] = {}
    customer_ids: set[str] = set()
    digests = []
    for path in sorted(p for p in dataset.glob("*.json")
                       if not p.name.startswith("_")):
        raw = path.read_bytes()
        item = json.loads(raw)
        phone = item.get("customer_phone")
        if not isinstance(phone, str) or not phone:
            raise ValueError(f"Missing phone in {path.name}")
        cid = item.get("customer_id") or "EVAL-" + uuid5(
            NAMESPACE_URL, "btc-eval-phone:" + phone).hex[:16]
        if phone in phones and phones[phone] != cid:
            raise ValueError("Shared phone requires verified identity; cannot seed automatically")
        if cid in customer_ids or phone in phones:
            raise ValueError("Repeated customer/phone across scenarios; use one trajectory per identity")
        phones[phone] = cid
        customer_ids.add(cid)
        digest = hashlib.sha256(raw).hexdigest()
        digests.append(digest)
        source = SeedSource(file=path.name, record_ref=item["scenario_id"],
                            sha256=digest)
        customers.append(Customer(customer_id=cid, name=item.get("customer_name"),
                                  honorific=item.get("honorific"), source=source))
        identities.append(IdentityMapping(
            identity_id=str(uuid5(NAMESPACE_URL, f"eval:{cid}:{phone}")),
            customer_id=cid, kind="phone", value=phone, source=source))
    if not customers:
        raise ValueError("No scenarios")
    return SeedBundle(customers=customers, identities=identities, sessions=[],
                      sha256=hashlib.sha256("".join(digests).encode()).hexdigest())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--smoke", action="store_true",
                        help="Allow an unreviewed sample in a fresh isolated DB; never score it")
    args = parser.parse_args()
    bundle = load(args.dataset)
    manifest_path = args.dataset / "_manifest.json"
    if not args.smoke and not manifest_path.exists():
        raise ValueError("Frozen scenario manifest missing")
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in args.dataset.glob("*.json") if not p.name.startswith("_")}
        if actual != manifest.get("scenarios"):
            raise ValueError("Frozen scenario hash changed")
        if manifest.get("source_test_sha256") and hashlib.sha256(
                (ROOT / "data/splits/test.json").read_bytes()).hexdigest() != manifest[
                    "source_test_sha256"]:
            raise ValueError("Test split changed since scenario freeze")
    if not args.smoke:
        for path in args.dataset.glob("*.json"):
            if path.name.startswith("_"):
                continue
            item = json.loads(path.read_text(encoding="utf-8"))
            if item.get("review_status") != "approved" or not item.get("reviewed_by"):
                raise ValueError("Official seeding requires reviewed scenarios")
    if not args.apply:
        print(json.dumps({"status": "dry_run", **bundle.counts()}))
        return
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL missing")
    migrate(dsn)
    init_live_db(dsn)
    with psycopg.connect(dsn) as conn:
        if conn.execute(
                "SELECT 1 FROM live_turns WHERE model_provider='btc_fixture' LIMIT 1"
        ).fetchone():
            raise ValueError("Database already contains fixture transcripts; use a fresh DB")
        for customer, identity in zip(bundle.customers, bundle.identities):
            imported = conn.execute(
                "SELECT 1 FROM live_import_customers WHERE customer_id=%s",
                (customer.customer_id,)).fetchone()
            if imported:
                raise ValueError("Evaluation customer has imported history; use a fresh DB")
            historical = conn.execute(
                "SELECT 1 FROM live_calls WHERE import_customer_id=%s LIMIT 1",
                (customer.customer_id,)).fetchone()
            if historical:
                raise ValueError("Evaluation customer has fixture calls; use a fresh DB")
            old = conn.execute(
                "SELECT customer_id FROM live_customers WHERE phone=%s",
                (identity.value,)).fetchone()
            if old and old[0] != customer.customer_id:
                raise ValueError("Evaluation phone belongs to another customer")
            conn.execute(
                "INSERT INTO live_customers(customer_id,phone,name,source) "
                "VALUES(%s,%s,%s,%s) ON CONFLICT(customer_id) DO NOTHING",
                (customer.customer_id, identity.value, customer.name,
                 "eval_identity:" + bundle.sha256))
    result = SeedStore(dsn).import_seed(LIVE_NAMESPACE, bundle)
    print(json.dumps({"status": "applied", **bundle.counts(),
                      "seed_status": result["status"]}))


if __name__ == "__main__":
    main()
