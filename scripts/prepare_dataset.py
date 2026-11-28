"""Audit, clean and customer-split BTC transcripts without changing the source."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/telesale_cases_full.json"
PROCESSED = ROOT / "data/processed"
SPLITS = ROOT / "data/splits"
REPORTS = ROOT / "reports/dataset"
REQUIRED = ("id", "customer_id", "customer_phone", "session_num", "call_date",
            "modality", "channel", "turns")
SPEAKERS = {"A", "C"}


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _text(dialogue: dict) -> str:
    return " ".join(str(t.get("text", "")).strip().lower()
                    for t in dialogue.get("turns", []) if isinstance(t, dict))


def _scenario_id(dialogue: dict) -> str:
    """Return the trajectory ID; session numbers restart for each scenario."""
    ref = dialogue.get("scenario_ref")
    if not isinstance(ref, str) or not ref.strip():
        return "__unscoped__"
    return re.sub(r"\s+(?:call|chat)_\d+$", "", ref.strip())


def _shingles(value: str) -> set[str]:
    tokens = re.findall(r"\w+", value, flags=re.UNICODE)
    return {" ".join(tokens[i:i + 5]) for i in range(max(0, len(tokens) - 4))}


def near_pairs(dialogues: list[dict], threshold: float = 0.92) -> list[dict]:
    """High-overlap candidates for review; do not delete on similarity alone."""
    shingles = [_shingles(_text(d)) for d in dialogues]
    index: dict[str, set[int]] = defaultdict(set)
    for i, group in enumerate(shingles):
        for item in group:
            index[item].add(i)
    candidates: set[tuple[int, int]] = set()
    for matches in index.values():
        if len(matches) > 30:  # Common boilerplate is not a useful candidate key.
            continue
        candidates.update((a, b) for a in matches for b in matches if a < b)
    output = []
    for i, j in sorted(candidates):
        a, b = shingles[i], shingles[j]
        if not a or not b or min(len(a), len(b)) / max(len(a), len(b)) < threshold:
            continue
        score = len(a & b) / len(a | b)
        if score >= threshold and _text(dialogues[i]) != _text(dialogues[j]):
            output.append({"ids": [dialogues[i].get("id"), dialogues[j].get("id")],
                           "customers": [dialogues[i].get("customer_id"),
                                         dialogues[j].get("customer_id")],
                           "jaccard_5gram": round(score, 4)})
    return output


def _invalid(dialogue: dict) -> list[str]:
    reasons = [f"missing:{key}" for key in REQUIRED if dialogue.get(key) in (None, "", [])]
    if not isinstance(dialogue.get("turns"), list) or not dialogue.get("turns"):
        return reasons + ["empty_or_invalid_turns"]
    if not isinstance(dialogue.get("session_num"), int) or dialogue["session_num"] < 1:
        reasons.append("invalid_session_num")
    try:
        date.fromisoformat(dialogue["call_date"])
    except (ValueError, TypeError, KeyError):
        reasons.append("invalid_call_date")
    if dialogue.get("modality") not in {"voice", "chat"}:
        reasons.append("invalid_modality")
    for i, turn in enumerate(dialogue["turns"]):
        if not isinstance(turn, dict) or turn.get("speaker") not in SPEAKERS or not isinstance(
                turn.get("text"), str) or not turn["text"].strip():
            reasons.append(f"invalid_turn:{i + 1}")
    return reasons


def audit(dialogues: list[dict], *, source_hash: str) -> dict:
    crm = json.loads((ROOT / "catalog/crm_seed.json").read_text(encoding="utf-8"))
    crm_by_id = {c["customer_id"]: c for c in crm["customers"]}
    catalog = json.loads((ROOT / "catalog/products.json").read_text(encoding="utf-8"))
    sku_category = {p["sku"]: p["category"] for p in catalog["products"]}
    sku_category.update((v["variant_sku"], p["category"])
                        for p in catalog["products"] for v in p["variants"])
    by_customer: dict[str, list[dict]] = defaultdict(list)
    by_key: dict[tuple[str, str, int], list[str]] = defaultdict(list)
    by_id: dict[str, list[int]] = defaultdict(list)
    by_text: dict[str, list[str]] = defaultdict(list)
    missing: Counter[str] = Counter()
    invalid = []
    unknown_skus = []
    category_counts: Counter[str] = Counter()
    for position, d in enumerate(dialogues):
        cid = d.get("customer_id")
        if cid:
            by_customer[cid].append(d)
        # Session numbering restarts within each scenario trajectory.
        by_key[(cid, _scenario_id(d), d.get("session_num"))].append(d.get("id"))
        by_id[d.get("id")].append(position)
        by_text[_text(d)].append(d.get("id"))
        missing.update(key for key in REQUIRED if d.get(key) in (None, "", []))
        if reasons := _invalid(d):
            invalid.append({"id": d.get("id"), "reasons": reasons})
        skus = {v for k, v in (d.get("entities") or {}).items()
                if k in {"sku", "variant_sku"} and isinstance(v, str)}
        unknown_skus.extend({"id": d.get("id"), "sku": sku} for sku in skus
                            if sku not in sku_category)
        classes = {sku_category[sku] for sku in skus if sku in sku_category}
        category_counts.update(classes or {"unlabeled"})
    sessions = Counter(len({x.get("session_num") for x in rows}) for rows in by_customer.values())
    phone_conflicts = [
        {"customer_id": cid, "ids": [d.get("id") for d in rows]}
        for cid, rows in by_customer.items()
        if len({d.get("customer_phone") for d in rows}) > 1
    ]
    crm_conflicts = [
        {"customer_id": cid, "ids": [d.get("id") for d in rows]}
        for cid, rows in by_customer.items()
        if cid in crm_by_id and any(d.get("customer_phone") != crm_by_id[cid]["phone"]
                                    for d in rows)
    ]
    phone_owners: dict[str, set[str]] = defaultdict(set)
    for d in dialogues:
        phone_owners[d.get("customer_phone")].add(d.get("customer_id"))
    audio_candidates = {}
    for directory in (ROOT / "results", ROOT / "asr/audio", ROOT / "data/btc"):
        if directory.exists():
            for path in directory.rglob("D*_total.mp3"):
                audio_candidates[path.stem.removesuffix("_total")] = str(
                    path.relative_to(ROOT).as_posix())
    date_conflicts = []
    for cid, rows in by_customer.items():
        ordered = sorted(rows, key=lambda d: (d.get("session_num") or 0, d.get("id") or ""))
        pairs = [(d.get("session_num"), d.get("call_date")) for d in ordered]
        try:
            if any(date.fromisoformat(a[1]) > date.fromisoformat(b[1])
                   for a, b in zip(pairs, pairs[1:]) if a[0] < b[0]):
                date_conflicts.append({"customer_id": cid, "ids": [d.get("id") for d in rows]})
        except (ValueError, TypeError):
            pass
    return {
        "source_sha256": source_hash, "conversation_count": len(dialogues),
        "unique_customers": len(by_customer),
        "customers_by_session_count": {str(k): sessions[k] for k in sorted(sessions)},
        "multi_session_customers": sum(n >= 2 for n in
                                       (len({x.get("session_num") for x in rows})
                                        for rows in by_customer.values())),
        "multi_channel_customers": sum(len({d.get("modality") for d in rows}) > 1
                                       for rows in by_customer.values()),
        "modality": dict(Counter(d.get("modality") for d in dialogues)),
        "persona": dict(Counter(d.get("persona") or "unlabeled" for d in dialogues)),
        "scenario_markers": dict(Counter(d.get("hard_case") or "unlabeled"
                                         for d in dialogues)),
        "region": dict(Counter(d.get("customer_region") or "unknown" for d in dialogues)),
        "category_from_annotated_sku": dict(category_counts),
        "mean_turns": round(sum(len(d.get("turns", [])) for d in dialogues) /
                            max(1, len(dialogues)), 3),
        "missing_fields": dict(missing), "invalid_records": invalid,
        "duplicate_ids": {k: v for k, v in by_id.items() if len(v) > 1},
        "duplicate_customer_session": [
            {"customer_id": cid, "scenario_id": scenario, "session_num": session,
             "ids": ids}
            for (cid, scenario, session), ids in sorted(by_key.items()) if len(ids) > 1],
        "exact_duplicate_transcripts": [ids for ids in by_text.values()
                                        if len(ids) > 1 and ids[0] is not None],
        "near_duplicate_method": "token 5-gram Jaccard >= 0.92; review candidates only",
        "near_duplicate_transcripts": near_pairs(dialogues),
        "identity_conflicts": phone_conflicts + crm_conflicts,
        "shared_phone_customers": [sorted(owners) for owners in phone_owners.values()
                                   if len(owners) > 1],
        "unknown_catalog_skus": unknown_skus,
        "session_date_conflicts": date_conflicts,
        "audio_mapping": {
            "candidate_matches": {d.get("id"): audio_candidates[d["id"]]
                                  for d in dialogues if d.get("id") in audio_candidates},
            "verified_matches": 0,
            "reason": "Filename matches are not a verified audio/transcript manifest"},
    }


def clean(dialogues: list[dict], raw_audit: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """Quarantine ambiguous keys/identity/order; remove only proven exact copies."""
    by_id = {d.get("id"): d for d in dialogues}
    conflict_ids = set()
    for group in raw_audit["duplicate_customer_session"]:
        signatures = {
            json.dumps({k: v for k, v in by_id[item].items() if k != "id"},
                       sort_keys=True, ensure_ascii=False)
            for item in group["ids"] if item in by_id
        }
        if len(signatures) > 1:
            conflict_ids.update(group["ids"])
    conflict_ids.update(item for group in raw_audit["identity_conflicts"]
                        for item in group["ids"])
    conflict_ids.update(item for group in raw_audit["session_date_conflicts"]
                        for item in group["ids"])
    seen: dict[str, str] = {}
    clean_rows, duplicates, quarantine = [], [], []
    for d in dialogues:
        fingerprint = hashlib.sha256(json.dumps(
            {k: v for k, v in d.items() if k != "id"}, sort_keys=True,
            ensure_ascii=False).encode()).hexdigest()
        if fingerprint in seen:
            duplicates.append({"id": d.get("id"), "kept_id": seen[fingerprint],
                               "reason": "exact_record_duplicate"})
            continue
        seen[fingerprint] = d.get("id")
        reasons = _invalid(d)
        if d.get("id") in conflict_ids:
            reasons.append("ambiguous_session_or_identity")
        if d.get("id") in raw_audit["duplicate_ids"]:
            reasons.append("duplicate_conversation_id")
        if reasons:
            quarantine.append({"id": d.get("id"), "customer_id": d.get("customer_id"),
                               "reasons": sorted(set(reasons)), "record": d})
        else:
            clean_rows.append(d)
    return clean_rows, duplicates, quarantine


def split(dialogues: list[dict], *, seed: int, dev_ratio: float,
          near: list[dict]) -> tuple[list[dict], list[dict], dict]:
    if not 0 < dev_ratio < 1:
        raise ValueError("dev ratio must be between 0 and 1")
    customers = sorted({d["customer_id"] for d in dialogues})
    parent = {cid: cid for cid in customers}

    def find(cid: str) -> str:
        while parent[cid] != cid:
            cid = parent[cid]
        return cid

    for pair in near:
        a, b = pair["customers"]
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    phone_owners: dict[str, set[str]] = defaultdict(set)
    for dialogue in dialogues:
        phone_owners[dialogue["customer_phone"]].add(dialogue["customer_id"])
    for owners in phone_owners.values():
        if len(owners) > 1:
            anchor = min(owners)
            for cid in owners - {anchor}:
                parent[find(cid)] = find(anchor)
    components: dict[str, set[str]] = defaultdict(set)
    for cid in customers:
        components[find(cid)].add(cid)
    by_customer = Counter(d["customer_id"] for d in dialogues)
    rng = random.Random(seed)
    groups = list(components.values())
    rng.shuffle(groups)
    groups.sort(key=lambda g: -sum(by_customer[c] for c in g))
    dev_ids: set[str] = set()
    target = len(dialogues) * dev_ratio
    for group in groups:
        size = sum(by_customer[c] for c in group)
        current = sum(by_customer[c] for c in dev_ids)
        if abs(current + size - target) < abs(current - target):
            dev_ids.update(group)
    # Improve distribution without breaking near-duplicate customer components.
    by_group = [set(group) for group in groups]
    customer_rows = {cid: [d for d in dialogues if d["customer_id"] == cid]
                     for cid in customers}
    product_data = json.loads((ROOT / "catalog/products.json").read_text(
        encoding="utf-8"))
    categories_by_sku = {p["sku"]: p["category"] for p in product_data["products"]}
    categories_by_sku.update((v["variant_sku"], p["category"])
                             for p in product_data["products"] for v in p["variants"])

    def industry(dialogue: dict) -> str:
        for key in ("sku", "variant_sku"):
            sku = (dialogue.get("entities") or {}).get(key)
            if sku in categories_by_sku:
                return categories_by_sku[sku]
        return "unlabeled"

    categories = {
        "modality": lambda d: d.get("modality"),
        "region": lambda d: d.get("customer_region"),
        "hard_case": lambda d: d.get("hard_case"),
        "industry": industry,
    }
    totals = {field: Counter(fn(d) for d in dialogues) for field, fn in categories.items()}
    multi = {cid for cid, rows in customer_rows.items()
             if len({d["session_num"] for d in rows}) >= 2}
    mixed = {cid for cid, rows in customer_rows.items()
             if len({d["modality"] for d in rows}) >= 2}
    session_bins = Counter(len({d["session_num"] for d in rows})
                           for rows in customer_rows.values())

    def cost(ids: set[str]) -> float:
        rows = [d for cid in ids for d in customer_rows[cid]]
        score = 4 * abs(len(rows) - target) / max(1, len(dialogues))
        score += abs(len(ids & multi) - len(multi) * dev_ratio) / max(1, len(multi))
        score += abs(len(ids & mixed) - len(mixed) * dev_ratio) / max(1, len(mixed))
        selected_bins = Counter(len({d["session_num"] for d in customer_rows[cid]})
                                for cid in ids)
        score += sum(abs(selected_bins[n] - total * dev_ratio) / max(1, total)
                     for n, total in session_bins.items())
        for field, fn in categories.items():
            current = Counter(fn(d) for d in rows)
            for value, total in totals[field].items():
                if total >= 4:
                    score += abs(current[value] - total * dev_ratio) / max(1, total)
        if len(multi - ids) < 20:
            score += 100
        return score

    best = cost(dev_ids)
    for _ in range(300):
        changed = False
        for group in rng.sample(by_group, len(by_group)):
            proposal = (dev_ids - group) if group <= dev_ids else (dev_ids | group)
            trial = cost(proposal)
            if trial + 1e-9 < best:
                dev_ids, best, changed = proposal, trial, True
        if not changed:
            break
    dev = [d for d in dialogues if d["customer_id"] in dev_ids]
    test = [d for d in dialogues if d["customer_id"] not in dev_ids]
    manifest = {
        "seed": seed, "target_dev_ratio": dev_ratio, "actual_dev_ratio":
        round(len(dev) / max(1, len(dialogues)), 4),
        "dev_customer_ids": sorted(dev_ids),
        "test_customer_ids": sorted(set(customers) - dev_ids),
        "dev_conversation_ids": sorted(d["id"] for d in dev),
        "test_conversation_ids": sorted(d["id"] for d in test),
        "dev_count": len(dev), "test_count": len(test),
        "near_duplicate_components": [sorted(g) for g in groups if len(g) > 1],
        "coverage": {"dev": audit(dev, source_hash="split") ,
                     "test": audit(test, source_hash="split")},
    }
    return dev, test, manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", action="store_true", help="Write raw audit only")
    parser.add_argument("--dev-ratio", type=float, default=0.6)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = data["dialogues"]
    before = audit(rows, source_hash=_hash(SOURCE))
    _write(REPORTS / "audit_before_cleaning.json", before)
    if args.audit:
        print(json.dumps({"audit": str(REPORTS / "audit_before_cleaning.json"),
                          "conversations": len(rows)}, ensure_ascii=False))
        return
    cleaned, duplicates, quarantined = clean(rows, before)
    after = audit(cleaned, source_hash=_hash(SOURCE))
    _write(PROCESSED / "conversations_clean.json", {"dialogues": cleaned})
    _write(PROCESSED / "duplicate_records.json", duplicates)
    _write(PROCESSED / "quarantined_records.json", quarantined)
    _write(REPORTS / "audit_after_cleaning.json", after)
    clean_hash = _hash(PROCESSED / "conversations_clean.json")
    _write(PROCESSED / "cleaning_manifest.json", {
        "source_sha256": _hash(SOURCE), "clean_sha256": clean_hash,
        "kept_ids": [d["id"] for d in cleaned],
        "removed_exact": [d["id"] for d in duplicates],
        "quarantined_ids": [d["id"] for d in quarantined],
        "rule": "Session uniqueness scoped to customer + scenario_ref trajectory; no transcript rewriting"})
    dev, test, manifest = split(cleaned, seed=args.seed, dev_ratio=args.dev_ratio,
                                near=after["near_duplicate_transcripts"])
    _write(SPLITS / "dev.json", {"dialogues": dev})
    _write(SPLITS / "test.json", {"dialogues": test})
    manifest.update({"source_sha256": before["source_sha256"],
                     "clean_sha256": clean_hash,
                     "dev_sha256": _hash(SPLITS / "dev.json"),
                     "test_sha256": _hash(SPLITS / "test.json")})
    _write(SPLITS / "split_manifest.json", manifest)
    (REPORTS / "cleaning_report.md").write_text(
        "# Dataset cleaning\n\n"
        f"Source: `{len(rows)}` dialogues. Kept: `{len(cleaned)}`; "
        f"exact copies removed: `{len(duplicates)}`; "
        f"quarantined: `{len(quarantined)}`.\n\n"
        "Quarantine contains unresolved duplicate scenario-session keys, identity or date "
        "conflicts, and invalid records. Inspect `data/processed/quarantined_records.json` "
        "before any manual resolution. Raw utterances were not edited.\n\n"
        "## Decisions by record\n\n"
        + "".join(f"- `{item['id']}`: removed exact copy of `{item['kept_id']}`.\n"
                  for item in duplicates)
        + "".join(f"- `{item['id']}`: quarantined ({', '.join(item['reasons'])}).\n"
                  for item in quarantined)
        + f"\nThe remaining {len(cleaned)} records were kept without text edits. "
        "Session numbers are scoped to `scenario_ref`; repeated numbers across separate "
        "scenario trajectories are retained. No transcript text was edited.\n",
        encoding="utf-8")
    (REPORTS / "split_report.md").write_text(
        "# Customer-level split\n\n"
        f"Seed: `{args.seed}`; clean hash: `{clean_hash}`. "
        f"Dev: `{len(dev)}` dialogues / `{len(manifest['dev_customer_ids'])}` customers. "
        f"Test: `{len(test)}` dialogues / `{len(manifest['test_customer_ids'])}` "
        "customers. Near-duplicate and shared-phone customer groups stay in one arm. "
        "See split_manifest.json for coverage and IDs.\n\n"
        f"Multi-session customers: Dev {manifest['coverage']['dev']['multi_session_customers']}, "
        f"Test {manifest['coverage']['test']['multi_session_customers']}. "
        f"Voice + chat: Dev {manifest['coverage']['dev']['multi_channel_customers']}, "
        f"Test {manifest['coverage']['test']['multi_channel_customers']}. "
        "The Test split has fewer than 40 customer-disjoint groups for M2.\n",
        encoding="utf-8")
    print(json.dumps({"kept": len(cleaned), "quarantined": len(quarantined),
                      "exact_removed": len(duplicates), "dev": len(dev),
                      "test": len(test)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
