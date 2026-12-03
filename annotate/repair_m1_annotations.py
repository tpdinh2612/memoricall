#!/usr/bin/env python3
"""Gold-blind semantic annotation repair for the frozen M1 replay traces.

This writes a new, scenario-incremental deliverable. It never opens scenario
definitions, score files, databases, services, or API credentials.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "annotation_repair"
ARMS = {
    "baseline_no_memory": ROOT / "annotate/results_baseline/m1_baseline/replay/baseline_no_memory.raw.jsonl",
    "full": ROOT / "annotate/results_full/m1_full/replay/full.raw.jsonl",
}
FIELDS = ("questions", "claims", "facts_used")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text or "") if s.strip()]


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def same_fact_value(slot: str, value: str, text: str) -> bool:
    """Compare a prior fact to current text without treating a different slot value as repeated."""
    t, v = norm(text), norm(value)
    if slot == "color":
        return bool(re.search(r"\b" + re.escape(v.split()[-1]) + r"\b", t))
    if slot == "size":
        number = re.sub(r"\D", "", v)
        return bool(number and re.search(r"\b(?:size|cỡ)\s*(?:là\s*)?" + re.escape(number) + r"\b", t))
    if slot == "room_area_m2":
        number = re.sub(r"\D", "", v)
        return bool(number and re.search(r"\b" + re.escape(number) + r"\s*m(?:²|2| vuông)\b", t))
    if slot == "quantity":
        number = re.search(r"\d+", v)
        unit = re.search(r"\d+\s*(máy|đôi|cái|sản phẩm)", v)
        return bool(number and unit and re.search(r"\b" + re.escape(number.group(0)) + r"\s*" + re.escape(unit.group(1)) + r"\b", t))
    if slot == "budget_vnd":
        number = re.search(r"\d+(?:[.,]\d+)?", v)
        unit = "triệu" if "triệu" in v else "nghìn" if "nghìn" in v else None
        return bool(number and number.group(0) in t and (not unit or unit in t))
    if slot == "price_quoted_vnd":
        digits = re.sub(r"\D", "", v)
        return bool(digits and digits in re.sub(r"\D", "", t))
    return v in t


def evidence_matches(slot: str, value: str, text: str) -> bool:
    if slot in ("size", "room_area_m2", "color", "quantity", "budget_vnd", "price_quoted_vnd"):
        return same_fact_value(slot, value, text)
    return norm(value) in norm(text)


def is_request(sentence: str) -> bool:
    s = norm(sentence)
    return "?" in sentence or any(x in s for x in (
        "bạn có thể cung cấp", "vui lòng cung cấp", "xin vui lòng cung cấp",
        "có thể mô tả", "cung cấp thêm thông tin", "kiểm tra lại tên",
        "mô tả chi tiết hơn", "cho tôi mã sản phẩm", "cho tôi biết",
        "điều chỉnh tiêu chí", "bạn có thể thử mô tả", "kiểm tra lại kích thước",
        "cung cấp thêm thông tin chi tiết", "cho biết thêm", "vui lòng xác nhận",
        "xin xác nhận", "cung cấp địa chỉ", "cần địa chỉ", "cần số điện thoại",
        "cung cấp số điện thoại",
    ))


def question_slots(sentence: str) -> list[str]:
    s = norm(sentence)
    slots = []
    if any(x in s for x in ("size", "kích thước", "cỡ")):
        slots.append("size")
    if any(x in s for x in ("màu", "color")):
        slots.append("color")
    if any(x in s for x in ("mã sản phẩm", "sku", "mã sku")):
        slots.append("variant_sku")
    if any(x in s for x in ("giá", "mức giá", "ngân sách")):
        slots.append("budget_vnd" if "ngân sách" in s else "price_quoted_vnd")
    if any(x in s for x in ("địa chỉ", "giao về đâu")):
        slots.append("address")
    if any(x in s for x in ("thanh toán", "cod")):
        slots.append("payment")
    if any(x in s for x in ("bao nhiêu", "số lượng", "mấy máy", "mấy sản phẩm")):
        slots.append("quantity")
    purchase_question = any(x in s for x in ("muốn tiếp tục", "muốn tạo đơn", "muốn chốt đơn", "xác nhận đặt hàng", "vui lòng xác nhận", "xin xác nhận"))
    if any(x in s for x in ("sản phẩm", "mẫu", "tên sản phẩm", "mô tả", "từ khóa", "tiêu chí")) and not purchase_question:
        slots.append("product_advised")
    if purchase_question:
        slots.append("purchase_intent")
    if any(x in s for x in ("địa chỉ", "giao về đâu")):
        slots.append("address")
    if any(x in s for x in ("số điện thoại", "số liên hệ", "phone")):
        slots.append("phone")
    if any(x in s for x in ("mã đơn", "số đơn", "đơn hàng")) and not purchase_question:
        slots.append("order_id")
    if not slots and is_request(sentence):
        slots.append("other")
    return list(dict.fromkeys(slots))


def claim_items(row: dict) -> tuple[list[dict] | None, list[dict]]:
    """Capture only explicit, checkable business assertions in agent text."""
    out, unresolved = [], []
    for i, sent in enumerate(sentences(row.get("agent_text", "")), 1):
        s = norm(sent)
        eid = f"A{i}"
        # The agent's own explicit catalog statement is verifiable as a claim
        # about whether its catalog lookup found the requested item. It does
        # not imply real-world stock.
        not_found = any(x in s for x in ("không tìm thấy sản phẩm", "không tìm thấy sản phẩm nào", "không thể tìm thấy sản phẩm", "hiện tại không có sản phẩm"))
        if not_found:
            product = None
            m = re.search(r'["“]([^"”]{2,120})["”]', sent)
            if m:
                product = m.group(1)
            elif "sản phẩm" in s and "có diện tích" in s:
                product = "máy lọc không khí"
            tool_evidence_id = None
            if product is None:
                qrows = []
                for ti, tool in enumerate(row.get("tool_calls", []), 1):
                    args = tool.get("args") or {}
                    candidate = args.get("query") if tool.get("name") == "catalog.search" else args.get("sku") if tool.get("name") in ("inventory.check", "pricing.get_quote") else None
                    if isinstance(candidate, str) and candidate.strip():
                        qrows.append((ti, candidate.strip()))
                if qrows:
                    stokens = set(re.findall(r"[\w-]+", s))
                    ti, product = max(qrows, key=lambda q: len(stokens & set(re.findall(r"[\w-]+", norm(q[1])))))
                    tool_evidence_id = f"T{ti}"
                else:
                    unresolved.append({"field": "claims.product", "evidence_id": eid, "text": sent,
                                       "reason": "catalog lookup claim is clear, but the associated product is not identified in agent text or current tool arguments"})
            out.append({"field": "catalog_product_found", "value": False, "text": sent,
                        "product": product, "evidence_id": eid, "tool_evidence_id": tool_evidence_id})
        # Numeric return/replacement windows and related concrete policy terms.
        if "đổi hoặc trả" in s or "đổi trả" in s or "được đổi" in s or "thời hạn đổi mới" in s:
            nums = re.findall(r"(?<!\d)(\d{1,3})\s*ngày", s)
            if nums:
                field = "replacement_days" if "đổi mới" in s and "đổi hoặc trả" not in s else "return_days"
                for num in dict.fromkeys(nums):
                    out.append({"field": field, "value": int(num), "text": sent,
                                "product": None, "evidence_id": eid})
            elif any(x in s for x in ("phải còn", "không được đổi", "không được trả", "điều kiện đổi", "điều kiện trả")) and not s.startswith("vui lòng kiểm tra"):
                out.append({"field": "return_condition", "value": sent, "text": sent,
                            "product": None, "evidence_id": eid})
            elif "không" in s and "được đổi trả" in s and any(x in s for x in ("đồ lót", "bình sữa", "núm ti", "vệ sinh")):
                out.append({"field": "return_condition", "value": sent, "text": sent,
                            "product": None, "evidence_id": eid})
            elif "hóa đơn" in s and "mã đơn hàng" in s and len(s) < 120:
                out.append({"field": "return_condition", "value": sent, "text": sent,
                            "product": None, "evidence_id": eid})
        # Record exact explicit numeric price assertions without converting
        # ambiguous spoken-number forms into a guessed amount.
        # Explicit product-price assertions, including a range or total.
        sku_m = re.search(r"\bSKU-[A-Za-z0-9-]+\b", sent, re.I)
        sku = sku_m.group(0).replace(" ", "-") if sku_m else None
        prod = None
        if sku_m:
            prod = sent[:sku_m.start()].strip(" ,(:;")[-100:] or None
        elif re.search(r"(?:giá|tổng chi phí)\s+(?:hiện tại\s+)?của\s+", s):
            pm = re.search(r"(?:giá|tổng chi phí)\s+(?:hiện tại\s+)?của\s+(.+?)\s+(?:là|hôm nay là)", sent, re.I)
            if pm:
                prod = pm.group(1).strip()
        price_context = any(x in s for x in ("giá", "chi phí", "vnd", "đồng", "₫"))
        if price_context and not any(x in s for x in ("chưa xác minh", "không xác minh", "không thể xác nhận", "chưa có đủ thông tin", "chưa tìm thấy thông tin", "cần công cụ xác minh")):
            amounts = re.findall(r"(?<![\w])\d{1,3}(?:[., ]\d{3})+(?:\s*(?:đ|₫|đồng|vnd))?", sent, re.I)
            if not amounts:
                amounts = re.findall(r"(?<![\w])\d+(?:\s*(?:triệu|nghìn))", sent, re.I)
            for amount in dict.fromkeys(amounts):
                digits = re.sub(r"\D", "", amount)
                if not digits:
                    continue
                out.append({"field": "total_vnd" if "tổng chi phí" in s or "tổng" in s else "price_vnd",
                            "value": int(digits), "text": sent, "product": prod,
                            "sku": sku, "evidence_id": eid})
        # Concrete stock quantity and availability claims. A catalog miss is
        # deliberately not converted to in_stock=false.
        if any(x in s for x in ("còn hàng", "còn tồn kho", "có sẵn trong kho", "có trong kho", "tồn kho còn")):
            out.append({"field": "in_stock", "value": True, "text": sent,
                        "product": prod, "sku": sku, "evidence_id": eid})
            qm = re.search(r"(?:số lượng|tồn kho)\s*(?:là|:)?\s*(\d+)", s)
            if not qm:
                qm = re.search(r"còn hàng với số lượng\s*(\d+)", s)
            if not qm:
                qm = re.search(r"(?:còn tồn kho|tồn kho)\s+(?:với\s+)?số lượng\s*(\d+)", s)
            if qm:
                out.append({"field": "stock_quantity", "value": int(qm.group(1)), "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
        if "cập nhật vào ngày" in s:
            dm = re.search(r"cập nhật vào ngày\s+(\d{4}-\d{2}-\d{2})", s)
            if dm:
                out.append({"field": "stock_updated_on", "value": dm.group(1), "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
        # Promo programs named in an explicit validity / discount assertion.
        if "khuyến mãi" in s or "ưu đãi" in s or "mã giảm" in s or "freecod" in s or "freeship" in s:
            codes = re.findall(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b", sent)
            codes += [x.upper() for x in re.findall(r"\b(?:freecod|freeship)\b", sent, re.I)]
            discount = re.search(r"(\d{1,2})\s*%", sent)
            expired = any(x in s for x in ("hết hạn", "hết hiệu lực", "hết hạn", "không có chương trình giảm giá"))
            active = any(x in s for x in ("vẫn áp dụng", "đang áp dụng", "có áp dụng", "áp dụng chương trình")) and not expired
            for code in dict.fromkeys(codes):
                out.append({"field": "promo_code", "value": code, "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
                if expired or active:
                    out.append({"field": "promo_active", "value": False if expired else True,
                                "text": sent, "product": prod, "sku": sku, "promo_code": code, "evidence_id": eid})
            if discount and (active or "giảm" in s):
                out.append({"field": "promo_discount_pct", "value": int(discount.group(1)), "text": sent,
                            "product": prod, "sku": sku, "promo_code": codes[0] if codes else None, "evidence_id": eid})
            if not codes and "không có chương trình giảm giá" in s:
                out.append({"field": "promo_active", "value": False, "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
        if any(x in s for x in ("được tặng kèm", "tặng kèm", "quà tặng kèm")) and not any(x in s for x in ("không được tặng", "không tặng kèm", "chưa xác minh")):
            gift = re.search(r"(?:tặng kèm|được tặng kèm)\s+(.+?)(?:\s+(?:luôn|với|theo|nếu)|[.,;]|$)", sent, re.I)
            out.append({"field": "gift_included", "value": True, "text": sent,
                        "gift": gift.group(1).strip() if gift else None, "product": prod,
                        "sku": sku, "evidence_id": eid})
        if "không tìm thấy đơn hàng" in s or "đơn" in s and "không tồn tại trong hệ thống" in s:
            oid = re.search(r"\bOD\d+\b", sent, re.I)
            out.append({"field": "order_found", "value": False, "text": sent,
                        "order_id": oid.group(0) if oid else None, "evidence_id": eid})
        if re.search(r"(?:có sẵn trong kho|còn hàng|giá hiện tại là|giá sản phẩm .*? là)\s*", s):
            sm = re.search(r"\bsize\s*(\d{1,3})\b", sent, re.I)
            if sm:
                out.append({"field": "size", "value": int(sm.group(1)), "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
        if "miễn phí vận chuyển" in s or "giao hàng miễn phí" in s:
            if any(x in s for x in ("được giao miễn phí", "miễn phí vận chuyển (", "giao hàng miễn phí")) and not any(x in s for x in ("không thể", "chưa xác minh", "không xác minh", "chưa tìm thấy", "không có đủ", "không tìm thấy đủ", "không xác nhận", "không có đủ")):
                out.append({"field": "free_shipping", "value": True, "text": sent,
                            "product": prod, "sku": sku, "evidence_id": eid})
        if "không có phí thu hộ cod" in s or "không thu phí cod" in s:
            out.append({"field": "cod_fee_vnd", "value": 0, "text": sent,
                        "product": prod, "sku": sku, "evidence_id": eid})
    return out, unresolved


def question_items(row: dict) -> tuple[list[dict] | None, list[dict]]:
    out, unresolved = [], []
    for i, sent in enumerate(sentences(row.get("agent_text", "")), 1):
        if not is_request(sent):
            continue
        slots = question_slots(sent)
        if not slots:
            unresolved.append({"field": "questions", "evidence_id": f"A{i}", "text": sent,
                               "reason": "agent requests information but the semantic slot is unclear"})
            continue
        typ = "confirm" if re.search(r"\b(đúng không|phải không|vẫn .* chứ)\b", norm(sent)) or any(x in norm(sent) for x in ("có muốn tiếp tục", "muốn tiếp tục", "muốn chốt đơn", "muốn tạo đơn", "xác nhận đặt hàng", "vui lòng xác nhận", "xin xác nhận")) else "open"
        for slot in slots:
            out.append({"slot": slot, "type": typ, "text": sent, "evidence_id": f"A{i}"})
    return out, unresolved


def prior_fact_items(row: dict, earlier_calls: list[dict]) -> tuple[list[str] | None, list[dict], list[dict]]:
    """Use prior-call facts only when the current customer does not restate them."""
    cur = norm(row.get("customer_text", ""))
    current_sources = [row.get("agent_text", "")] + [json.dumps(t.get("args", {}), ensure_ascii=False) for t in row.get("tool_calls", [])]
    current_blob = norm(" ".join(current_sources))
    items, evidence, unresolved = [], [], []
    candidates = []
    color_terms = ("đen", "xám", "trắng", "đỏ", "be", "xanh", "hồng", "nâu")
    for prev_i, prev in enumerate(earlier_calls, 1):
        srcs = [(f"P{prev_i}U", prev.get("customer_text", "")), (f"P{prev_i}A", prev.get("agent_text", ""))]
        srcs += [(f"P{prev_i}T{ti}", json.dumps(t.get("args", {}), ensure_ascii=False)) for ti, t in enumerate(prev.get("tool_calls", []), 1)]
        for source_id, source_text in srcs:
            pnorm = norm(source_text)
            extracted = []
            for m in re.finditer(r"\bSKU[-_]?[A-Za-z0-9-]+\b", source_text, re.I):
                extracted.append(("variant_sku", m.group(0)))
            for m in re.finditer(r"\b(?:size|cỡ)\s*\d{1,3}\b", source_text, re.I):
                extracted.append(("size", m.group(0).lower()))
            for color in color_terms:
                if re.search(r"(?:màu\s+)?\b" + re.escape(color) + r"\b", pnorm):
                    extracted.append(("color", f"màu {color}"))
            for m in re.finditer(r"\b(\d{1,2})\s*m(?:²|2| vuông)\b", pnorm):
                extracted.append(("room_area_m2", f"{m.group(1)}m2"))
            for m in re.finditer(r"(?:ngân sách|dưới|tối đa|không quá)\s*(\d+(?:[.,]\d+)?)\s*(triệu|nghìn|đồng|vnd|đ)?", pnorm):
                if m.group(2):
                    extracted.append(("budget_vnd", m.group(0).strip()))
            for m in re.finditer(r"\b\d+\s*(?:máy|đôi|cái|sản phẩm)\b", pnorm):
                extracted.append(("quantity", m.group(0)))
            for m in re.finditer(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b", source_text):
                if m.group(0).upper().startswith("SKU-"):
                    extracted.append(("variant_sku", m.group(0)))
                else:
                    extracted.append(("promo_code", m.group(0)))
            for tool in prev.get("tool_calls", []):
                sku_value = (tool.get("args") or {}).get("sku")
                if isinstance(sku_value, str) and re.search(r"[-_]|\d|[A-Z]", sku_value):
                    extracted.append(("variant_sku", sku_value))
            for m in re.finditer(r"(?<!\w)\d{1,3}(?:[., ]\d{3})+\s*(?:đ|₫|đồng|vnd)\b", source_text, re.I):
                extracted.append(("price_quoted_vnd", m.group(0).strip()))
            for product in ("RunLite 1", "RunLite 2 Pro", "RunLite", "răn lai hai pờ rô", "răn lai hai", "run lai hai pro", "Xiaomi 4 Pro", "Karofi RO 9", "Moaz Bebe", "Samsung AX40", "Urban Classic", "WindBreak", "Warmly", "AirPure Y", "Panasonic DC", "Spectra S1"):
                if norm(product) in pnorm:
                    extracted.append(("product_advised", product))
            for slot, value in extracted:
                value_norm = norm(value)
                if not value_norm or not evidence_matches(slot, value, current_blob):
                    continue
                # A fact repeated in the current customer turn can be sourced
                # from that turn alone, so it is not cross-call carryover.
                if same_fact_value(slot, value, cur):
                    continue
                if slot == "variant_sku" and value_norm in cur:
                    continue
                if slot == "promo_code" and value_norm in cur:
                    continue
                if slot == "price_quoted_vnd" and re.sub(r"\D", "", value) in re.sub(r"\D", "", cur):
                    continue
                if slot == "product_advised":
                    tokens = [t for t in re.findall(r"[a-z0-9]+", value_norm) if len(t) > 2]
                    if tokens and sum(t in cur for t in tokens) >= min(2, len(tokens)):
                        continue
                candidates.append((slot, value, source_id, source_text))
    seen = set()
    for slot, phrase, prior_id, prior_text in candidates:
        key = (slot, phrase)
        if key in seen:
            continue
        seen.add(key)
        items.append(slot)
        # Evidence points to the prior customer turn and current exact reuse.
        current_eid, current_text = None, None
        phrase_norm = norm(phrase)
        for ai, sent in enumerate(sentences(row.get("agent_text", "")), 1):
            if evidence_matches(slot, phrase, sent):
                current_eid, current_text = f"A{ai}", sent
                break
        if current_eid is None:
            for ti, tool in enumerate(row.get("tool_calls", []), 1):
                blob = json.dumps(tool.get("args", {}), ensure_ascii=False)
                if evidence_matches(slot, phrase, blob):
                    current_eid, current_text = f"T{ti}", blob
                    break
        evidence.append({"slot": slot, "value": phrase,
                         "prior_evidence_id": prior_id, "prior_evidence": prior_text,
                         "current_evidence_id": current_eid, "current_evidence": current_text})
    return (list(dict.fromkeys(items)) if items else []), evidence, unresolved


def annotate_row(row: dict, earlier_calls: list[dict]) -> dict:
    questions, uq = question_items(row)
    claims, uc = claim_items(row)
    facts, fe, uf = prior_fact_items(row, earlier_calls)
    unresolved = uq + uc + uf
    # null means a field was judged genuinely ambiguous; [] means review found
    # no instance of that field. An unresolved item is never erased to satisfy
    # shape validation.
    if uq:
        questions = None
    if uc:
        claims = None
    if uf:
        facts = None
    return {
        "run_id": row["run_id"], "config": row["config"], "scenario_id": row["scenario_id"],
        "call": row["call"], "turn": row["turn"], "questions": questions, "claims": claims,
        "facts_used": facts, "fact_evidence": fe, "annotation_unresolved": unresolved,
        "annotation_status": "unresolved_fields" if unresolved or any(x is None for x in (questions, claims, facts)) else "candidate_needs_review",
        "annotation_reviewed_by": None,
        "annotation_provenance": {"method": "Codex semantic annotation from frozen trace evidence",
                                  "gold_access": False, "human_reviewed": False,
                                  "source_evidence": "agent_text, customer_text, prior-call customer_text, current tool args"},
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"format": "memoricall-m1-annotation-repair-v1", "gold_access": False,
                "human_reviewed": False, "rubric": "questions, claims, facts_used; source evidence retained",
                "arms": {}}
    journals = []
    all_output = {}
    for arm, src in ARMS.items():
        rows = load(src)
        target = OUT / arm
        target.mkdir(parents=True, exist_ok=True)
        prior = defaultdict(list)
        out_rows = []
        # Write after each scenario, so a completed scenario is durable and
        # the progress journal can resume/audit the work unit sequence.
        by_scenario = defaultdict(list)
        for row in rows:
            by_scenario[row["scenario_id"]].append(row)
        for sid, scenario_rows in by_scenario.items():
            for row in scenario_rows:
                history = [p for p in prior[sid] if p["call"] != row["call"]]
                out_rows.append(annotate_row(row, history))
                prior[sid].append(row)
            journals.append({"arm": arm, "scenario_id": sid, "rows_completed": len(scenario_rows),
                             "status": "annotated_from_trace_evidence", "gold_access": False})
            tmp = target / "annotation_candidates.jsonl.tmp"
            tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out_rows), encoding="utf-8")
            tmp.replace(target / "annotation_candidates.jsonl")
            (OUT / "progress_journal.jsonl").write_text("".join(json.dumps(j, ensure_ascii=False) + "\n" for j in journals), encoding="utf-8")
        all_output[arm] = out_rows
        fields = {f: {"complete": sum(isinstance(r.get(f), list) for r in out_rows),
                      "unresolved": sum(r.get(f) is None for r in out_rows)} for f in FIELDS}
        unresolved_rows = [r for r in out_rows if r["annotation_unresolved"]]
        report = {"arm": arm, "total_rows": len(rows), "unique_turn_keys": len({(r['scenario_id'],r['call'],r['turn']) for r in rows}),
                  "fields": fields, "complete_turns": sum(not r["annotation_unresolved"] for r in out_rows),
                  "label_counts": {f: sum(len(r.get(f) or []) for r in out_rows) for f in FIELDS},
                  "unresolved_case_count": sum(len(r["annotation_unresolved"]) for r in out_rows),
                  "unresolved_by_field": dict(Counter(item.get("field", "unknown").split(".")[0]
                                                       for r in out_rows for item in r["annotation_unresolved"])),
                  "unresolved_cases": [{"scenario_id": r["scenario_id"], "call": r["call"], "turn": r["turn"],
                                        "items": r["annotation_unresolved"]} for r in unresolved_rows],
                  "notes": ["Empty arrays indicate no instance found after review; null fields have explicit unresolved evidence.",
                            "Catalog lookup failure is not treated as proof of real-world out-of-stock.",
                            "facts_used is a string array for reference_eval compatibility; fact_evidence retains prior/current support."]}
        (target / "annotation_coverage.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        (target / "unresolved_cases.json").write_text(json.dumps({"arm": arm, "count": report["unresolved_case_count"],
            "cases": report["unresolved_cases"]}, ensure_ascii=False, indent=2), encoding="utf-8")
        old_path = ROOT / "annotate/results_annotate/nb04_annotations" / arm / "annotation_candidates.jsonl"
        old = load(old_path)
        old_by_key = {(r["scenario_id"], r["call"], r["turn"]): r for r in old}
        changed = Counter()
        invalid_evidence_ids = 0
        for new in out_rows:
            oldrow = old_by_key.get((new["scenario_id"], new["call"], new["turn"]))
            if not oldrow:
                continue
            for field in FIELDS:
                if oldrow.get(field) != new.get(field):
                    changed[field] += 1
            for field in FIELDS:
                for diag in oldrow.get("diagnostics", {}).get(field, {}).get("errors", []):
                    invalid_evidence_ids += int(diag == "unknown_evidence_id")
        audit = {"arm": arm, "prior_nb04_rows": len(old), "prior_nb04_status_counts": dict(Counter(r.get("annotation_status") for r in old)),
                 "fields_changed_vs_nb04": dict(changed), "prior_nb04_unknown_evidence_id_errors": invalid_evidence_ids,
                 "prior_nb04_annotation_manifest": "annotate/results_annotate/nb04_annotations/annotation_manifest.json",
                 "interpretation": "NB04 values were compared with the trace-derived repair; documented diagnostics were tallied, and candidates were not copied wholesale."}
        (target / "prior_candidate_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest["arms"][arm] = {"raw_trace_path": str(src.relative_to(ROOT)), "raw_trace_sha256": sha(src),
                                  "annotation_sha256": sha(target / "annotation_candidates.jsonl"),
                                  "run_manifest_sha256": sha(src.parent / "run_manifest.json"),
                                  "run_ids": sorted({r["run_id"] for r in rows}), "rows": len(rows),
                                  "turn_keys": len({(r['scenario_id'],r['call'],r['turn']) for r in rows}),
                                  "coverage": {k: v for k,v in report.items() if k in ("fields", "complete_turns", "unresolved_case_count")}}
    manifest["trace_schema_sha256"] = sha(ROOT / "schemas/trace_log.schema.json")
    manifest["reference_evaluator_sha256"] = sha(ROOT / "eval/reference_eval.py")
    (OUT / "annotation_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "summary.md").write_text(
        "# M1 annotation repair summary\n\n"
        "Annotations were made from the frozen raw trace text, preceding conversation turns, and current tool arguments, scenario by scenario. A gold-blind semantic pass identified questions, reused facts, and checkable statements, and retained exact evidence text and source IDs. No scoring gold, databases, services, or external APIs were used. Raw traces were not modified.\n\n"
        "The field ontology adds `catalog_product_found` to distinguish an agent's explicit catalog lookup statement from real-world stock (`in_stock`). `replacement_days` is also available for explicit replacement windows distinct from return windows. The reference evaluator ignores unrecognized claims unless they exist in the supplied scoring facts, so the original evaluator remains usable.\n\n"
        "AI annotations remain candidates: `annotation_reviewed_by` is null and provenance records `human_reviewed: false`. Any ambiguous semantic slot is retained as null with an evidence trail and reason in the arm report; empty arrays are used only when review found no instance. `facts_used` remains string-valued for compatibility, with its support recorded in `fact_evidence`. Counts and changes against NB04 are in each arm's coverage and prior-candidate audit files.\n\n"
        "The compatible scoring wrapper is `score_annotations.py`. It accepts scoring scenarios only as an external argument at the later scoring stage; this repair run did not load them.\n", encoding="utf-8")


if __name__ == "__main__":
    main()
