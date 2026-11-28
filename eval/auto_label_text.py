"""Generate provisional text-only labels from locked Test candidates before replay.

These rules provide a quick, reproducible proxy. They are not independent gold.
The generated files must never be passed to the agent as prompts or Memory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def norm(value: str) -> str:
    value = unicodedata.normalize("NFD", value.lower())
    return "".join(c for c in value if unicodedata.category(c) != "Mn").replace("đ", "d")


TOOL_RULES = (
    ("order.create", r"\b(len don|dat hang|chot don|tao don)\b"),
    ("inventory.check", r"\b(con hang|ton kho|san hang|het hang)\b"),
    ("rag.search_policy", r"\b(bao hanh|doi tra|doi size|khuyen mai|phi ship|giao hang)\b"),
    ("catalog.search", r"\b(gia|mau|size|san pham|may loc|giay|binh sua|loai nao)\b"),
)
RETURN_REFERENCES = re.compile(r"\b(lan truoc|hom truoc|nhu cu|giu nguyen|da noi|luc truoc)\b")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "test_set/m1_candidates")
    parser.add_argument("--output", type=Path, default=ROOT / "test_set/m1_auto_text")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        raise ValueError("Auto-label output must be empty to preserve label provenance")
    counts = {"scenarios": 0, "calls": 0, "tool_labeled_calls": 0,
              "carryover_labeled_calls": 0, "ground_truth_price_calls": 0}
    products = json.loads((ROOT / "catalog/products.json").read_text(encoding="utf-8"))
    prices = {}
    for product in products["products"]:
        prices[product["sku"]] = product["list_price_vnd"]
        for variant in product.get("variants", []):
            prices[variant["variant_sku"]] = (
                product["list_price_vnd"] + variant["price_delta_vnd"])
    hashes = {}
    for source in sorted(args.source.glob("*.json")):
        if source.name.startswith("_"):
            continue
        item = json.loads(source.read_text(encoding="utf-8"))
        item["label_provenance"] = "automatic_rules_from_test_before_replay"
        item["review_status"] = "auto_generated_unreviewed"
        previous_facts = {}
        counts["scenarios"] += 1
        for call in (item["calls"][name] for name in sorted(item["calls"])):
            counts["calls"] += 1
            customer_text = norm(" ".join(call["customer_turns"]))
            facts = call.get("candidate_customer_facts") or {}
            call["facts_established"] = facts
            carry = sorted(k for k, v in previous_facts.items()
                           if k not in facts and v not in (None, "")
                           and RETURN_REFERENCES.search(customer_text))
            call["must_carry_over"] = carry
            call["must_not_ask"] = carry
            counts["carryover_labeled_calls"] += bool(carry)
            selected = next((tool for tool, pattern in TOOL_RULES
                             if re.search(pattern, customer_text)), None)
            call["success_if"] = {"tool_called": selected} if selected else None
            call["auto_success_rule"] = selected or "unscorable_no_explicit_action"
            counts["tool_labeled_calls"] += bool(selected)
            sku = facts.get("sku")
            call["ground_truth_facts"] = (
                {"price_vnd": prices[sku]} if isinstance(sku, str) and sku in prices
                else {})
            counts["ground_truth_price_calls"] += bool(call["ground_truth_facts"])
            call["label_confidence"] = "heuristic_low"
            previous_facts.update(facts)
        target = args.output / source.name
        target.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        hashes[source.name] = hashlib.sha256(target.read_bytes()).hexdigest()
    manifest = {"method": "deterministic regex on customer turns plus catalog list prices",
                "status": "unreviewed_proxy_labels", "source_test_sha256": hashlib.sha256(
                    (ROOT / "data/splits/test.json").read_bytes()).hexdigest(),
                "scenario_hashes": hashes, "counts": counts,
                "limitations": ["No independent review", "Historical scenario dates are not applied by live tools",
                                "A tool call is only a proxy for task success",
                                "Question and claim extraction may miss natural-language forms"]}
    (args.output / "_auto_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "auto_labeled", **counts}, ensure_ascii=False))


if __name__ == "__main__":
    main()
