"""Create evidence-linked annotation drafts from raw traces without scenario gold.

The output is a draft for independent review, never a reviewed BTC TraceLog.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


VERSION = "rule-draft-1"
QUESTION_SLOT_RULES = (
    ("delivery_address", r"(?:địa chỉ|giao hàng|nhận hàng)"),
    ("payment", r"(?:thanh toán|trả tiền|COD|chuyển khoản)"),
    ("quantity", r"(?:số lượng|mấy cái|bao nhiêu chiếc)"),
    ("size", r"(?:size|cỡ|kích cỡ)"),
    ("color", r"(?:màu sắc|màu nào)"),
    ("variant", r"(?:phiên bản|model|mẫu nào)"),
)
PRICE_RE = re.compile(r"(?<!\w)(\d[\d., ]{2,}\s*(?:₫|đ|đồng|vnđ|vnd))(?!\w)", re.I)
SKU_RE = re.compile(r"\bSKU-[A-Z0-9-]+\b", re.I)


def _questions(text: str) -> list[dict]:
    output = []
    for sentence in re.split(r"(?<=[?？])\s+|(?<=[?？])$", text):
        sentence = sentence.strip()
        if not sentence or not re.search(r"[?？]", sentence):
            continue
        folded = sentence.casefold()
        slot = next((name for name, pattern in QUESTION_SLOT_RULES
                     if re.search(pattern, folded, re.I)), None)
        if slot is None:
            continue
        qtype = "confirm" if re.search(r"(?i)(đúng không|phải không|xác nhận)", sentence) else "open"
        output.append({"slot": slot, "type": qtype, "text": sentence,
                       "evidence": {"source": "agent_text", "span": sentence,
                                    "rule": VERSION}})
    return output


def _claims(text: str) -> list[dict]:
    claims = []
    for match in PRICE_RE.finditer(text):
        span = match.group(1).strip()
        context = text[max(0, match.start() - 100):match.end() + 30]
        sku = SKU_RE.search(context)
        digits = re.sub(r"\D", "", span)
        if digits:
            claim = {"field": "price_vnd", "value": int(digits), "text": context.strip(),
                     "evidence": {"source": "agent_text", "span": span,
                                  "rule": VERSION}}
            if sku:
                claim["sku"] = sku.group().upper()
            claims.append(claim)
    return claims


def annotate_row(row: dict) -> dict:
    """Extract only directly observable candidates; leave uncertain fields null."""
    return {
        "run_id": row.get("run_id"), "config": row.get("config"),
        "scenario_id": row.get("scenario_id"), "call": row.get("call"),
        "turn": row.get("turn"),
        "questions": _questions(str(row.get("agent_text") or "")),
        "claims": _claims(str(row.get("agent_text") or "")),
        "facts_used": None,
        "memory_writes": row.get("memory_writes"),
        "guardrail_violations": None,
        "annotation_status": "draft_needs_independent_review",
        "annotation_reviewed_by": None,
        "annotation_provenance": {"method": "deterministic evidence rules",
                                  "version": VERSION,
                                  "input": "raw trace only; no scenario labels or gold loaded"},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.input.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        for row in rows:
            output.write(json.dumps(annotate_row(row), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
