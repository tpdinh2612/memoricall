"""Export separated, private Kaggle runtime and scoring datasets from a clean eval seed.

The PostgreSQL payload is a MemoriCall data-only snapshot (not pg_dump custom format).
It intentionally contains only the allowlisted catalog and RAG tables. Schema creation
is owned by the source package migrations; identity, calls, orders, memory, and gold are
never exported into this payload.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import zipfile
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
SEED_DB = "btc_m1_seed_m1v2smoke_1202b"
EVAL_TABLES = (
    ("public", "live_catalog_sources"),
    ("public", "live_products"),
    ("public", "live_policy_chunks"),
    ("rag", "corpora"),
    ("rag", "documents"),
    ("rag", "chunks"),
    ("rag", "embedding_spaces"),
    ("rag", "embeddings"),
    ("rag", "active_corpus"),
    ("rag", "dense_corpora"),
)
FORBIDDEN_RUNTIME_KEYS = {
    "ground_truth_facts", "success_if", "expected_outcome", "facts_established",
    "must_carry_over", "must_not_ask", "memory_expectation", "gold_sources",
    "label_confidence", "policy_refs", "ai_review", "review_status", "reviewed_by",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_env_file() -> None:
    env_path = ROOT / ".env"
    if not env_path.is_file():
        raise FileNotFoundError(".env is required to connect to the already verified seed")
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if not line or line.lstrip().startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == "DATABASE_URL":
            os.environ["DATABASE_URL"] = value.strip().strip("\"'")


def seed_dsn() -> str:
    base = os.environ.get("DATABASE_URL")
    if not base:
        raise RuntimeError("DATABASE_URL is not configured")
    parts = urlsplit(base)
    return urlunsplit((parts.scheme, parts.netloc, "/" + SEED_DB, parts.query, parts.fragment))


def read_scenarios(directory: Path, frozen: bool) -> list[tuple[Path, dict]]:
    files = sorted(p for p in directory.glob("*.json") if not p.name.startswith("_"))
    expected = 27 if frozen else 7
    if len(files) != expected:
        raise ValueError(f"Expected {expected} scenario JSON files in {directory}, got {len(files)}")
    if frozen:
        manifest = json.loads((directory / "_manifest.json").read_text(encoding="utf-8"))
        actual = {p.name: sha(p.read_bytes()) for p in files}
        if actual != manifest.get("scenarios"):
            raise ValueError("Frozen scenario hashes do not match _manifest.json")
    result = []
    for path in files:
        item = json.loads(path.read_text(encoding="utf-8"))
        if not item.get("customer_phone"):
            raise ValueError(f"Missing required identity fields: {path.name}")
        if not item.get("customer_id"):
            item["customer_id"] = "EVAL-" + hashlib.sha256(
                ("memoricall-eval-phone:" + item["customer_phone"]).encode("utf-8")
            ).hexdigest()[:16]
        result.append((path, item))
    return result


def runtime_projection(source: dict) -> dict:
    calls = {}
    for name, call in source["calls"].items():
        keep = {key: call[key] for key in (
            "call_date", "channel", "source_channel", "modality", "days_later",
            "customer_turns", "customer_turns_asr",
        ) if key in call}
        if "customer_turns" not in keep and "customer_turns_asr" not in keep:
            raise ValueError(f"Runtime call {name} has no customer turns")
        calls[name] = keep
    result = {key: source[key] for key in (
        "scenario_id", "customer_id", "customer_phone", "customer_name", "honorific",
    ) if key in source}
    result["calls"] = calls
    leftovers = FORBIDDEN_RUNTIME_KEYS.intersection(result)
    if leftovers:
        raise AssertionError(f"Gold fields leaked into runtime projection: {sorted(leftovers)}")
    return result


def json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__pg_bytea_hex__": bytes(value).hex()}
    return str(value)


def export_database_dump(path: Path) -> dict:
    dsn = seed_dsn()
    with psycopg.connect(dsn, options="-c default_transaction_read_only=on") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_setting('transaction_read_only')")
            db_name, read_only = cur.fetchone()
            if db_name != SEED_DB or read_only != "on":
                raise RuntimeError("Refusing to export: connection is not the read-only verified seed")
            required_empty = {
                "public.live_calls": "SELECT count(*) FROM live_calls",
                "public.live_turns": "SELECT count(*) FROM live_turns",
                "public.live_orders": "SELECT count(*) FROM live_orders",
                "public.live_customer_facts": "SELECT count(*) FROM live_customer_facts",
                "public.live_import_customers": "SELECT count(*) FROM live_import_customers",
                "memory.episodes": "SELECT count(*) FROM memory.episodes",
                "memory.facts": "SELECT count(*) FROM memory.facts",
                "memory.sessions": "SELECT count(*) FROM memory.sessions",
                "memory.working_states": "SELECT count(*) FROM memory.working_states",
            }
            clean_counts = {}
            for label, query in required_empty.items():
                cur.execute(query)
                count = cur.fetchone()[0]
                clean_counts[label] = count
                if count != 0:
                    raise RuntimeError(f"Seed is not clean ({label}); export stopped")

            tables = []
            total_rows = 0
            for schema, table in EVAL_TABLES:
                cur.execute("""SELECT column_name FROM information_schema.columns
                               WHERE table_schema=%s AND table_name=%s
                               ORDER BY ordinal_position""", (schema, table))
                columns = [row[0] for row in cur.fetchall()]
                if not columns:
                    raise RuntimeError(f"Required allowlisted table missing: {schema}.{table}")
                cur.execute(sql.SQL("SELECT * FROM {}.{} ORDER BY 1").format(
                    sql.Identifier(schema), sql.Identifier(table)))
                rows = cur.fetchall()
                total_rows += len(rows)
                tables.append({"schema": schema, "table": table, "columns": columns,
                               "rows": [[json.loads(json.dumps(v, default=json_default))
                                         for v in row] for row in rows]})
    payload = {
        "format": "memoricall-postgres-data-v1",
        "source_database": SEED_DB,
        "exported_at": datetime.now().astimezone().isoformat(),
        "read_only": True,
        "schema_setup": "Apply packaged repository migrations before restore.",
        "allowlisted_tables": [f"{s}.{t}" for s, t in EVAL_TABLES],
        "forbidden_data_excluded": ["customer identities", "calls", "turns", "orders",
                                    "customer facts", "memory sessions", "evaluation labels"],
        "clean_counts": clean_counts,
        "tables": tables,
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(encoded)
    return {"sha256": sha(encoded), "size_bytes": len(encoded), "rows": total_rows,
            "table_row_counts": {f"{t['schema']}.{t['table']}": len(t["rows"]) for t in tables},
            "clean_counts": clean_counts}


def write_dataset(root: Path, dataset_name: str, kind: str) -> tuple[Path, list[dict]]:
    source_dir = ROOT / "test_set" / ("public_sample" if kind == "public_sample" else "m1_frozen")
    scenarios = read_scenarios(source_dir, frozen=kind == "m1_frozen")
    runtime_dir = root / "runtime_inputs" / kind
    runtime_dir.mkdir(parents=True, exist_ok=True)
    identity_rows = []
    files = []
    for path, source in scenarios:
        identity_rows.append({"scenario_id": source["scenario_id"],
                              "customer_id": source["customer_id"],
                              "phone": source["customer_phone"],
                              "name": source.get("customer_name"),
                              "honorific": source.get("honorific")})
        if kind == "public_sample":
            item = runtime_projection(source)
            raw = (json.dumps(item, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            dest = runtime_dir / path.name
            dest.write_bytes(raw)
            files.append({"path": path.name, "sha256": sha(raw), "bytes": len(raw),
                          "source_scenario_id": source["scenario_id"]})
    if kind == "m1_frozen":
        # Frozen runtime inputs use the exact same label-free projection as the smoke set.
        for path, source in scenarios:
            item = runtime_projection(source)
            raw = (json.dumps(item, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            dest = runtime_dir / path.name
            dest.write_bytes(raw)
            files.append({"path": path.name, "sha256": sha(raw), "bytes": len(raw),
                          "source_scenario_id": source["scenario_id"]})
    identity_dir = root / "identity_seeds"
    identity_dir.mkdir(parents=True, exist_ok=True)
    identity_path = identity_dir / f"{kind}.json"
    identity_raw = (json.dumps({"format": "memoricall-identity-seed-v1", "identities": identity_rows},
                               ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    identity_path.write_bytes(identity_raw)
    meta = {"dataset": dataset_name, "kind": kind, "scenario_count": len(scenarios),
            "call_count": sum(len(item["calls"]) for _, item in scenarios),
            "turn_count": sum(len(call.get("customer_turns_asr") or call.get("customer_turns", []))
                              for _, item in scenarios for call in item["calls"].values()),
            "runtime_files": files,
            "identity_seed": {"path": f"identity_seeds/{kind}.json", "sha256": sha(identity_raw)},
            "source_files": [{"path": p.name, "sha256": sha(p.read_bytes())} for p, _ in scenarios]}
    return identity_path, [meta]


def build(output: Path) -> dict:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    output.mkdir(parents=True)
    eval_root = output / "memoricall-eval-data"
    gold_root = output / "memoricall-scoring-gold"
    eval_root.mkdir()
    gold_root.mkdir()

    db_dir = eval_root / "database"
    db_dir.mkdir()
    db_meta = export_database_dump(db_dir / "business_rag_seed.dump")
    all_meta = []
    for kind in ("public_sample", "m1_frozen"):
        _, meta = write_dataset(eval_root, "memoricall-eval-data", kind)
        all_meta.extend(meta)
    eval_manifest = {
        "format": "memoricall-eval-data-v1",
        "created_date": date.today().isoformat(),
        "database": {"path": "database/business_rag_seed.dump", **db_meta},
        "runtime_datasets": all_meta,
        "privacy_boundary": "Runtime inputs contain dialogue and identity seeds only; no scenario gold/labels. Database snapshot allowlists catalog and RAG tables and excludes identity and runtime state.",
        "scoring_gold_included": False,
    }
    (db_dir / "seed_manifest.json").write_text(json.dumps(eval_manifest["database"],
                 ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (eval_root / "seed_manifest.json").write_text(json.dumps(eval_manifest, ensure_ascii=False,
                 indent=2) + "\n", encoding="utf-8")

    gold_dir = gold_root / "m1_frozen_gold"
    gold_dir.mkdir()
    frozen_dir = ROOT / "test_set" / "m1_frozen"
    files = sorted(p for p in frozen_dir.glob("*.json") if not p.name.startswith("_"))
    frozen_manifest = json.loads((frozen_dir / "_manifest.json").read_text(encoding="utf-8"))
    if {p.name: sha(p.read_bytes()) for p in files} != frozen_manifest.get("scenarios"):
        raise ValueError("Frozen source hashes do not match; scoring archive not created")
    gold_entries = []
    for source in files:
        raw = source.read_bytes()
        target = gold_dir / source.name
        target.write_bytes(raw)
        item = json.loads(raw)
        gold_entries.append({"path": source.name, "sha256": sha(raw),
                             "scenario_id": item["scenario_id"],
                             "review_status": item.get("review_status"),
                             "reviewed_by": item.get("reviewed_by")})
    (gold_dir / "_source_manifest.json").write_text(json.dumps(frozen_manifest, ensure_ascii=False,
                 indent=2) + "\n", encoding="utf-8")
    approved_dir = gold_root / "approved_reviews"
    approved_dir.mkdir()
    for name in ("review_report_final_validation.md", "review_report_v2.md"):
        source = ROOT / "test_set" / "m1_curated" / name
        if source.is_file():
            shutil.copy2(source, approved_dir / name)
    scoring_manifest = {
        "format": "memoricall-scoring-gold-v1",
        "created_date": date.today().isoformat(),
        "usage": "Scoring stage only. Never mount in runtime replay or annotation prompts.",
        "source_test_sha256": frozen_manifest["source_test_sha256"],
        "scenario_count": len(gold_entries),
        "scenarios": gold_entries,
        "approval_note": "Approval metadata is copied from the frozen scenario JSON. This exporter does not create human approvals.",
        "requires_private_dataset": True,
    }
    (gold_root / "scoring_manifest.json").write_text(json.dumps(scoring_manifest, ensure_ascii=False,
                 indent=2) + "\n", encoding="utf-8")

    archives = []
    for folder, name in ((eval_root, "memoricall-eval-data.zip"),
                         (gold_root, "memoricall-scoring-gold.zip")):
        archive = output / name
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                zf.write(path, path.relative_to(output).as_posix())
        archives.append({"path": name, "sha256": sha(archive.read_bytes()),
                         "size_bytes": archive.stat().st_size})
    return {"eval": eval_manifest, "scoring_scenarios": len(gold_entries),
            "archives": archives}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "kaggle_m1_eval" / "datasets")
    args = parser.parse_args()
    load_env_file()
    result = build(args.output.resolve())
    print(json.dumps({"status": "built", "output": str(args.output.resolve()),
                      "database_sha256": result["eval"]["database"]["sha256"],
                      "database_rows": result["eval"]["database"]["rows"],
                      "runtime_datasets": [{"kind": x["kind"], "scenarios": x["scenario_count"],
                                            "calls": x["call_count"], "turns": x["turn_count"]}
                                           for x in result["eval"]["runtime_datasets"]],
                      "scoring_scenarios": result["scoring_scenarios"],
                      "archives": result["archives"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
