"""Validate the locked Dev/Test split and write evidence without changing it."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPLITS = ROOT / "data/splits"
REPORTS = ROOT / "reports/dataset"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _scenario(row: dict) -> str:
    return str(row.get("scenario_ref", "")).split(" ", 1)[0]


def _distribution(rows: list[dict]) -> dict:
    people = defaultdict(list)
    trajectories = defaultdict(list)
    for row in rows:
        people[row["customer_id"]].append(row)
        trajectories[(row["customer_id"], _scenario(row))].append(row)
    eligible = [group for group in trajectories.values()
                if len(group) >= 2 and group[0].get("session_num") is not None]
    return {
        "dialogues": len(rows), "customers": len(people),
        "multi_session_customers": sum(len({r["session_num"] for r in group}) >= 2
                                       for group in people.values()),
        "cross_channel_customers": sum(len({r["modality"] for r in group}) >= 2
                                       for group in people.values()),
        "multi_session_trajectories": len(eligible),
        "cross_channel_trajectories": sum(len({r["modality"] for r in group}) >= 2
                                          for group in trajectories.values()),
        "modality": dict(Counter(r.get("modality", "unlabeled") for r in rows)),
        "region": dict(Counter(r.get("customer_region", "unlabeled") for r in rows)),
        "persona": dict(Counter(r.get("persona") or "unlabeled" for r in rows)),
        "hard_case": dict(Counter(r.get("hard_case") or "unlabeled" for r in rows)),
    }


def validate() -> dict:
    manifest = _load(SPLITS / "split_manifest.json")
    dev = _load(SPLITS / "dev.json")["dialogues"]
    test = _load(SPLITS / "test.json")["dialogues"]
    clean = _load(ROOT / "data/processed/conversations_clean.json")["dialogues"]
    checks = {
        "dev_hash": _sha(SPLITS / "dev.json") == manifest["dev_sha256"],
        "test_hash": _sha(SPLITS / "test.json") == manifest["test_sha256"],
        "clean_hash": _sha(ROOT / "data/processed/conversations_clean.json")
        == manifest["clean_sha256"],
        "source_hash": _sha(ROOT / "data/telesale_cases_full.json")
        == manifest["source_sha256"],
        "customer_disjoint": not ({r["customer_id"] for r in dev}
                                  & {r["customer_id"] for r in test}),
        "phone_disjoint": not ({r["customer_phone"] for r in dev}
                               & {r["customer_phone"] for r in test}),
        "dialogue_disjoint": not ({r["id"] for r in dev} & {r["id"] for r in test}),
        "unique_dialogue_ids": len({r["id"] for r in dev + test}) == len(dev + test),
        "complete_partition": sorted(r["id"] for r in dev + test)
        == sorted(r["id"] for r in clean),
        "manifest_ids": ({r["id"] for r in dev}
                         == set(manifest["dev_conversation_ids"]) and
                         {r["id"] for r in test}
                         == set(manifest["test_conversation_ids"])),
        "manifest_customers": ({r["customer_id"] for r in dev}
                               == set(manifest["dev_customer_ids"]) and
                               {r["customer_id"] for r in test}
                               == set(manifest["test_customer_ids"])),
    }
    trajectories = defaultdict(list)
    for row in dev + test:
        trajectories[(row["customer_id"], _scenario(row))].append(row)
    chronology_errors = []
    for (customer_id, scenario_id), group in trajectories.items():
        ordered = sorted(group, key=lambda r: (r["session_num"], r["id"]))
        numbers = [r["session_num"] for r in ordered]
        dates = [date.fromisoformat(r["call_date"]) for r in ordered]
        for row in ordered:
            suffix = row.get("scenario_ref", "").rsplit("_", 1)[-1]
            if not suffix.isdigit() or int(suffix) != row["session_num"]:
                chronology_errors.append({"id": row["id"], "reason": "session_ref_mismatch"})
        if len(numbers) != len(set(numbers)) or dates != sorted(dates):
            chronology_errors.append({"customer_id": customer_id,
                                      "scenario_id": scenario_id,
                                      "ids": [r["id"] for r in ordered],
                                      "reason": "duplicate_or_reverse_date"})
    checks["chronological_trajectories"] = not chronology_errors

    audio = []
    audio_errors = []
    try:
        import soundfile as sf
    except ImportError:
        sf = None
        audio_errors.append("soundfile unavailable; duration not measured")
    by_id = {r["id"]: r for r in dev + test}
    for path in sorted((ROOT / "results").glob("D*/D*_total.mp3")):
        dialogue_id = path.stem.removesuffix("_total")
        if dialogue_id not in by_id:
            audio_errors.append(f"{dialogue_id}: no clean dialogue")
            continue
        metadata_path = path.parent / "metadata.json"
        metadata = _load(metadata_path) if metadata_path.exists() else {}
        row = by_id[dialogue_id]
        transcript_match = (
            metadata.get("dialogue_id") == dialogue_id and
            [(t.get("idx"), t.get("speaker"), t.get("text")) for t in metadata.get("turns", [])]
            == [(t.get("idx"), t.get("speaker"), t.get("text")) for t in row["turns"]]
        )
        if not transcript_match:
            audio_errors.append(f"{dialogue_id}: metadata/transcript mismatch")
        try:
            duration = round(sf.info(path).duration, 3) if sf else None
        except RuntimeError:
            duration = None
            audio_errors.append(f"{dialogue_id}: audio unreadable")
        audio.append({"id": dialogue_id,
                      "arm": "dev" if dialogue_id in manifest["dev_conversation_ids"] else "test",
                      "path": path.relative_to(ROOT).as_posix(),
                      "duration_seconds": duration,
                      "metadata_transcript_exact_match": transcript_match})
    gold = _load(ROOT / "asr/ground_truth.json")
    gold_ids = ({item["id"] for item in gold.get("dialogues", [])}
                if isinstance(gold, dict) else set())
    btc_audio_pairs = sum(any((ROOT / "asr/audio" / f"{item}.{ext}").exists()
                              for ext in ("wav", "flac", "mp3")) for item in gold_ids)
    test_trajectories = [g for (cid, sid), g in trajectories.items()
                         if cid in set(manifest["test_customer_ids"])
                         and len(g) >= 2 and sorted(r["session_num"] for r in g)
                         [:2] == [1, 2]]
    eligible_customers = {g[0]["customer_id"] for g in test_trajectories}
    report = {
        "split_sha256": _sha(SPLITS / "split_manifest.json"),
        "checks": checks, "chronology_errors": chronology_errors,
        "dev": _distribution(dev), "test": _distribution(test),
        "scenario_coverage": {
            "test_customer_disjoint_max": len({r["customer_id"] for r in test}),
            "test_eligible_multi_session_trajectories": len(test_trajectories),
            "test_eligible_multi_session_customers": len(eligible_customers),
            "m1_quantity_possible": len(eligible_customers) >= 25,
            "m1_frozen": (ROOT / "test_set/m1_frozen/_manifest.json").exists(),
            "m2_40_customer_disjoint_possible": len({r["customer_id"] for r in test}) >= 40,
        },
        "audio": {
            "conversation_files": len(audio),
            "dev_files": sum(a["arm"] == "dev" for a in audio),
            "test_files": sum(a["arm"] == "test" for a in audio),
            "total_seconds": round(sum(a["duration_seconds"] or 0 for a in audio), 3),
            "metadata_exact_matches": sum(a["metadata_transcript_exact_match"] for a in audio),
            "btc_asr_gold_ids": len(gold_ids), "btc_asr_gold_audio_pairs": btc_audio_pairs,
            "files": audio, "errors": audio_errors,
            "note": "Filename and metadata matching do not prove spoken audio equals transcript; human listening is required.",
        },
    }
    return report


def main() -> None:
    report = validate()
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "post_split_validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    lines = ["# Post-split validation", "",
             f"Split manifest SHA256: `{report['split_sha256']}`.", "",
             "## Integrity", ""]
    lines.extend(f"- {name}: {'PASS' if passed else 'FAIL'}"
                 for name, passed in report["checks"].items())
    lines += ["", "## Distribution", "",
              "| Measure | Dev | Test |", "| --- | ---: | ---: |"]
    for field in ("dialogues", "customers", "multi_session_customers",
                  "cross_channel_customers", "multi_session_trajectories",
                  "cross_channel_trajectories"):
        lines.append(f"| {field} | {report['dev'][field]} | {report['test'][field]} |")
    for field in ("persona", "modality", "region"):
        lines += ["", f"### {field}", "",
                  f"Dev: `{json.dumps(report['dev'][field], ensure_ascii=False, sort_keys=True)}`.",
                  f"Test: `{json.dumps(report['test'][field], ensure_ascii=False, sort_keys=True)}`."]
    dev_hard = Counter(report["dev"]["hard_case"])
    test_hard = Counter(report["test"]["hard_case"])
    top_hard = (dev_hard + test_hard).most_common(10)
    lines += ["", "### hard_case", "",
              f"Distinct tags: Dev {len(dev_hard)}, Test {len(test_hard)}. "
              "Full distribution is in `post_split_validation.json`.", "",
              "| Tag | Dev | Test |", "| --- | ---: | ---: |"]
    lines.extend(f"| {tag} | {dev_hard[tag]} | {test_hard[tag]} |"
                 for tag, _ in top_hard)
    s, a = report["scenario_coverage"], report["audio"]
    lines += ["", "## Scenario and audio gates", "",
              f"Test has {s['test_eligible_multi_session_customers']} eligible customers "
              f"across {s['test_eligible_multi_session_trajectories']} trajectories. "
              f"M1 quantity possible: {s['m1_quantity_possible']}; frozen: {s['m1_frozen']}. "
              f"M2 40 customer-disjoint scenarios possible: {s['m2_40_customer_disjoint_possible']}.", "",
              f"Readable conversation audio: {a['conversation_files']} files "
              f"({a['dev_files']} Dev, {a['test_files']} Test), "
              f"{a['total_seconds']/60:.2f} minutes. Exact metadata/transcript matches: "
              f"{a['metadata_exact_matches']}/{a['conversation_files']}. "
              f"BTC ASR gold/audio pairs: {a['btc_asr_gold_audio_pairs']}/{a['btc_asr_gold_ids']}.",
              "", a["note"], ""]
    if report["chronology_errors"] or a["errors"]:
        lines += ["## Review findings", "",
                  *[f"- {item}" for item in report["chronology_errors"] + a["errors"]], ""]
    (REPORTS / "post_split_validation.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"checks_passed": all(report["checks"].values()),
                      "dev": report["dev"]["dialogues"], "test": report["test"]["dialogues"],
                      "audio": a["conversation_files"], "audio_errors": len(a["errors"])},
                     ensure_ascii=False))
    if not all(report["checks"].values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
