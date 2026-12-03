"""Verify and restore the separated MemoriCall Kaggle runtime data asset."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

import psycopg
from psycopg import sql


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def find_eval_root(path: Path) -> Path:
    """Accept either the mounted directory or the extracted ZIP top-level directory."""
    for candidate in (path, path / "memoricall-eval-data"):
        if (candidate / "seed_manifest.json").is_file():
            return candidate
    raise FileNotFoundError("memoricall-eval-data/seed_manifest.json was not found")


def verify_eval_root(path: Path) -> tuple[Path, dict]:
    root = find_eval_root(path)
    manifest = json.loads((root / "seed_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("format") != "memoricall-eval-data-v1":
        raise ValueError("Unsupported eval-data manifest format")
    db_meta = manifest.get("database", {})
    dump = root / db_meta.get("path", "database/business_rag_seed.dump")
    if not dump.is_file() or _sha(dump) != db_meta.get("sha256"):
        raise ValueError("Business/RAG dump missing or checksum mismatch")
    payload = json.loads(dump.read_text(encoding="utf-8"))
    if payload.get("format") != "memoricall-postgres-data-v1" or payload.get("read_only") is not True:
        raise ValueError("Unsupported or unverified database dump format")
    forbidden = payload.get("forbidden_data_excluded", [])
    required = {"customer identities", "calls", "turns", "orders", "customer facts",
                "memory sessions", "evaluation labels"}
    if not required.issubset(set(forbidden)):
        raise ValueError("Database dump is missing its clean-data exclusion proof")
    for spec in manifest.get("runtime_datasets", []):
        runtime_dir = root / "runtime_inputs" / spec["kind"]
        for entry in spec.get("runtime_files", []):
            file_path = runtime_dir / entry["path"]
            if not file_path.is_file() or _sha(file_path) != entry["sha256"]:
                raise ValueError(f"Runtime input checksum mismatch: {entry['path']}")
            item = json.loads(file_path.read_text(encoding="utf-8"))
            forbidden_keys = {"ground_truth_facts", "success_if", "expected_outcome",
                              "facts_established", "must_carry_over", "must_not_ask",
                              "memory_expectation", "gold_sources", "label_confidence"}
            if forbidden_keys.intersection(item):
                raise ValueError(f"Gold labels leaked into runtime input: {entry['path']}")
    return root, payload


def load_runtime_scenarios(path: Path) -> tuple[list[dict], dict]:
    """Load label-free scenario inputs for replay without mounting scoring gold."""
    files = sorted(p for p in path.glob("*.json") if not p.name.startswith("_"))
    if not files:
        raise ValueError("Runtime scenario directory is empty")
    scenarios, hashes = [], {}
    forbidden = {"ground_truth_facts", "success_if", "expected_outcome",
                 "facts_established", "must_carry_over", "must_not_ask",
                 "memory_expectation", "gold_sources", "label_confidence",
                 "policy_refs", "review_status", "reviewed_by"}
    for file_path in files:
        raw = file_path.read_bytes()
        item = json.loads(raw)
        if forbidden.intersection(item):
            raise ValueError(f"Gold fields are forbidden in runtime input: {file_path.name}")
        if not isinstance(item.get("customer_phone"), str) or not item.get("calls"):
            raise ValueError(f"Runtime scenario lacks identity or calls: {file_path.name}")
        if any(not (call.get("customer_turns") or call.get("customer_turns_asr"))
               for call in item["calls"].values()):
            raise ValueError(f"Runtime call lacks customer turns: {file_path.name}")
        scenarios.append(item)
        hashes[file_path.name] = _sha(file_path)
    if len({item["scenario_id"] for item in scenarios}) != len(scenarios):
        raise ValueError("Duplicate runtime scenario IDs")
    if len({item["customer_phone"] for item in scenarios}) != len(scenarios):
        raise ValueError("Runtime scenarios must have customer-disjoint identities")
    return scenarios, hashes


def _copy_scalar(value):
    if value is None:
        return None
    if isinstance(value, dict) and set(value) == {"__pg_bytea_hex__"}:
        return "\\x" + value["__pg_bytea_hex__"]
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _csv_row(values) -> str:
    """Encode PostgreSQL COPY CSV with an unquoted NULL marker."""
    cells = []
    for value in values:
        if value is None:
            cells.append(r"\N")
        else:
            buffer = io.StringIO(newline="")
            csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="").writerow([value])
            cells.append(buffer.getvalue())
    return ",".join(cells) + "\n"


def restore_business_rag(conn: psycopg.Connection, path: Path) -> dict:
    """Restore only the allowlisted data tables into an empty, migration-ready DB."""
    dump = json.loads(path.read_text(encoding="utf-8"))
    if dump.get("format") != "memoricall-postgres-data-v1":
        raise ValueError("Unsupported database dump")
    counts = {}
    with conn.transaction():
        for table in dump["tables"]:
            schema, name = table["schema"], table["table"]
            qualified = sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(name))
            row = conn.execute(sql.SQL("SELECT count(*) FROM {}").format(qualified)).fetchone()
            if row[0] != 0:
                raise ValueError(f"Restore target is not empty: {schema}.{name}")
        for table in dump["tables"]:
            schema, name, columns = table["schema"], table["table"], table["columns"]
            copy_stmt = sql.SQL("COPY {}.{} ({}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')").format(
                sql.Identifier(schema), sql.Identifier(name),
                sql.SQL(", ").join(map(sql.Identifier, columns)))
            with conn.cursor().copy(copy_stmt) as copy:
                for row in table["rows"]:
                    copy.write(_csv_row([_copy_scalar(value) for value in row]))
            counts[f"{schema}.{name}"] = len(table["rows"])
    return counts


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_root", type=Path)
    args = parser.parse_args()
    root, payload = verify_eval_root(args.dataset_root)
    print(json.dumps({"status": "verified", "root": str(root),
                      "runtime_datasets": [item["kind"] for item in
                                           json.loads((root / "seed_manifest.json").read_text())["runtime_datasets"]],
                      "dump_tables": len(payload["tables"]),
                      "dump_sha256": _sha(root / "database/business_rag_seed.dump")}, indent=2))


if __name__ == "__main__":
    main()
