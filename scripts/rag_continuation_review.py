"""Reuse source/model-view checks with continuation-specific Codex review notes."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import rag_stage_b_review as review  # noqa: E402

review.NOTES.update(
    {
        "past_forecast": (
            "Stock intent now routes to inventory. Actual observation is from the reference tool, "
            "not historical forecast. Host demo supplies SKU; friendly-name linkage is not proven "
            "by an explicit query SKU, so post-tool claim remains incomplete."
        ),
        "quote_inventory": (
            "Both price and inventory tools required by service. Facts bind exact SKU/date and "
            "response hash; decision remains clarification, all_query_claims_proven=false. "
            "This is structured tool evidence, not a generated answer or automatic planner."
        ),
        "catalog_explicit_sku": (
            "Exact SKU verified by catalog; source table row/header/value bound to child_lock. "
            "Knowledge decision can be answerable for general guidance; no LLM answer generated."
        ),
        "wrong_catalog_sku": (
            "No attested SKU from nonexistent catalog hint; table decision stays clarification."
        ),
    }
)

if __name__ == "__main__":
    raise SystemExit(review.main())
