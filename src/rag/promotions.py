"""Reviewed promotion disclosure, not a pricing engine or eligibility decision.

Only policy parents reviewed in metadata are eligible. Program-bearing examples
need every referenced program active on the call date; future and expired
examples stay local. The auxiliary catalog is hashed, never ingested as evidence.
"""

import hashlib
import json
from datetime import date

from src.rag.models import CorpusError


class PromotionCalendar:
    def __init__(self, root, review, projections):
        self.root, self.review = root, review
        self.programs = {}
        self.records = {}
        self.source_hashes = {}
        if not review:
            return
        if review["source_path"] != "catalog/promotions.json":
            raise CorpusError("PROMOTION_SOURCE_INVALID")
        self.source_hashes = {review["source_path"]: review["source_hash"]}
        self.verify_sources()
        data_bytes = (root / review["source_path"]).read_bytes()
        if hashlib.sha256(data_bytes).hexdigest() != review["source_hash"]:
            raise CorpusError("PROMOTION_SOURCE_CHANGED")
        data = json.loads(data_bytes)
        for program in data["promotions"]:
            code = program["promo_code"]
            if code in self.programs:
                raise CorpusError("PROMOTION_SOURCE_INVALID")
            start, end = date.fromisoformat(program["start"]), date.fromisoformat(program["end"])
            if start > end:
                raise CorpusError("PROMOTION_SOURCE_INVALID")
            self.programs[code] = (start, end)
            self.records[code] = program
        for parent, refs in review["parents"].items():
            if parent not in projections or not set(refs) <= self.programs.keys():
                raise CorpusError("PROMOTION_REVIEW_INVALID")
            # All source program identifiers must be covered, not just a subset.
            body = projections[parent].body
            found = {code for code in self.programs if code in body}
            if found != set(refs):
                raise CorpusError("PROMOTION_REVIEW_INVALID")

    def verify_sources(self):
        for path, expected in self.source_hashes.items():
            source = self.root / path
            if source.is_symlink() or source.parent.is_symlink() or not source.is_file():
                raise CorpusError("PROMOTION_SOURCE_INVALID")
            if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
                raise CorpusError("PROMOTION_SOURCE_CHANGED")

    def permits_guidance(self, parent, call_date):
        if not self.review or parent not in self.review["parents"]:
            return False
        return all(
            self.programs[code][0] <= call_date <= self.programs[code][1]
            for code in self.review["parents"][parent]
        )

    def product_guidance(self, products, call_date):
        """Source joins identify possibly relevant rules, never eligibility.

        Joining applies_to does not prove ownership, quantity, gift availability,
        region or prior use. Every example in a parent must still be publishable.
        No raw promotion record, price or internal program is exported here.
        """
        for parent, codes in (self.review or {}).get("parents", {}).items():
            if not codes or not self.permits_guidance(parent, call_date):
                continue
            matched = []
            for product in products:
                category = product.get("category", "")
                for code in codes:
                    applies = self.records[code].get("applies_to", [])
                    if product["sku"] in applies or any(
                        a.startswith("category:")
                        and (category == a[9:] or category.startswith(a[9:] + "/"))
                        for a in applies
                    ):
                        matched.append({"sku": product["sku"], "program": code})
            if matched:
                yield parent, matched


def quote_programs(raw, call_date, root):
    """Closed projection of actually applied programs, with date/source checks.

    Expired/ineligible lists and internal price floors are never forwarded.
    A forged future/unknown program invalidates the quote instead of hiding it
    while still exporting a potentially tainted final price.
    """
    review = json.loads((root / "config/rag_metadata.json").read_text("utf-8"))[
        "promotion_guidance"
    ]
    calendar = PromotionCalendar(root, {**review, "parents": {}}, {})
    applied = raw.get("applied_promos", [])
    if not isinstance(applied, list):
        raise ValueError("TOOL_CONTENT_UNSAFE")
    result, seen = [], set()
    for item in applied:
        code = item["promo_code"]
        if code not in calendar.programs or code in seen:
            raise ValueError("TOOL_CONTENT_UNSAFE")
        seen.add(code)
        start, end = calendar.programs[code]
        known = calendar.records[code]
        if not start <= call_date <= end or item["type"] != known["type"]:
            raise ValueError("TOOL_CONTENT_UNSAFE")
        discount = item["discount_vnd"]
        if type(discount) is not int or not 0 <= discount <= raw["list_price_vnd"]:
            raise ValueError("TOOL_CONTENT_UNSAFE")
        safe = {"promo_code": code, "type": known["type"], "discount_vnd": discount}
        if "gift_sku" in item:
            if item["gift_sku"] != known.get("gift_sku"):
                raise ValueError("TOOL_CONTENT_UNSAFE")
            safe["gift_sku"] = item["gift_sku"]
        result.append(safe)
    calendar.verify_sources()
    return result
