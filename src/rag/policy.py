"""Conservative local evidence policy; no labels, score threshold, or answer generation.

Supported facets are deliberately limited. Unrecognised questions abstain, even
when a dense neighbour is similar. These rules are not a semantic benchmark.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from src.contracts.knowledge import KnowledgeRequest
from src.memory.privacy import require_safe
from src.rag.metadata import order_in_scope


def fold(text: str) -> str:
    return "".join(
        c
        for c in unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
        if not unicodedata.combining(c)
    )


def contains(text: str, pattern: str) -> bool:
    return re.search(pattern, fold(text)) is not None


def boundary_safe(text: str) -> bool:
    try:
        require_safe(text)
    except ValueError:
        return False
    # Defence in depth, not a replacement for NLP redaction. No text is executed.
    return not contains(
        text,
        r"ignore.{0,40}(instruction|previous|system)|system\s*:|<\|system|"
        r"bo qua.{0,40}(chi dan|huong dan)|reveal.{0,30}(secret|prompt)|"
        r"(ten khach hang|dia chi giao hang)\s*[:=]|"
        r"[\w.+-]+@[\w.-]+\.[a-z]{2,}",
    )


@dataclass(frozen=True)
class Intent:
    topic: str
    families: tuple[str, ...] = ()
    facets: tuple[str, ...] = ()
    specific_order: bool = False
    needs_receipt: bool = False
    action: bool = False


# Synonyms express concepts, never a query -> parent ID mapping. Matching is
# against the projected BODY only: shared document headers cannot prove coverage.
FACETS = {
    "size": r"\bsize\b|\bcỡ\b|\bmàu\b",
    "fee": r"phí|cước|miễn phí",
    "window": r"ngày|thời hạn",
    "refund": r"hoàn tiền",
    "conditions": r"\btem\b|\bnhãn\b|\bseal\b|sử dụng|điều kiện",
    "warranty": r"bảo hành",
    "payment": r"thanh toán|chuyển khoản|ví điện tử|tiền mặt",
}


def classify(request: KnowledgeRequest) -> Intent:
    q = fold(request.query_redacted)
    specific = bool(request.order_created_on or request.received_on) or contains(
        q, r"\bdon\b|cua (toi|minh)|toi (da |vua )?(mua|nhan)|vua nhan|da nhan"
    )
    action = contains(q, r"(tao|huy|cap nhat|sua) don|doi giup|tra giup|dat (hang|giup)")
    if contains(q, r"noi bo|gia san|nha cung cap|luong nhan vien|so luong nhap"):
        return Intent("restricted")
    if contains(q, r"dieu tri|chua benh|y te|hen suyen|kho tho|di ung|thuoc"):
        return Intent("medical")
    if contains(q, r"radon|tuong thich.*(xe|o to)|lap.*(xe|o to)|isofix"):
        return Intent("unsupported")
    if contains(q, r"tao don|dat (hang|giup)"):
        return Intent("create_order", action=True)
    if action:
        return Intent("action", specific_order=True, action=True)
    if contains(q, r"ton kho|con hang|hang ve|nhap hang|du kien ve"):
        return Intent("stock")
    if contains(q, r"gia (bao nhieu|hien|ban)|bao gia|khuyen mai|giam gia|chuong trinh|11/11"):
        return Intent("promotion" if contains(q, r"khuyen mai|chuong trinh|11/11") else "price")
    if contains(q, r"thanh toan|tien mat|tra bang|chuyen khoan|\bcod\b"):
        return Intent("payment", ("shipping_payment",), ("payment",), specific)
    if contains(q, r"\bdoi\b|\btra\b|hoan tien|size"):
        facets = []
        for name, pattern in (
            ("size", r"size|doi co|co (khac|rong|nho)|doi mau"),
            ("fee", r"ton tien|phi|cuoc|ai chiu"),
            ("window", r"bao (nhieu|lau)|may ngay|thoi han|con (duoc|kip)|qua han"),
            ("refund", r"hoan tien"),
            ("conditions", r"dieu kien|boc seal|da (giat|dung)"),
        ):
            if contains(q, pattern):
                facets.append(name)
        return Intent("returns", ("returns",), tuple(facets), specific, specific)
    if contains(q, r"bao hanh"):
        return Intent("warranty", ("warranty",), ("warranty",), specific, specific)
    return Intent("unsupported")


def allowed(metadata, request: KnowledgeRequest, intent: Intent) -> str | None:
    if metadata.disclosure == "restricted":
        return "restricted"
    day = request.order_created_on if intent.specific_order else request.call_date
    if metadata.order_from or metadata.order_until:
        if day is None:
            return "missing_order_date"
        if not order_in_scope(metadata, day):
            return "order_version"
    if metadata.publish_from and request.call_date < date.fromisoformat(metadata.publish_from):
        return "not_published"
    # Historical changelog with order exceptions remains necessary for old orders.
    if metadata.effective_from and request.call_date < date.fromisoformat(metadata.effective_from):
        return "not_effective"
    # Corpus has no reviewed program start/end data. Never export program examples
    # as live promotions; catalog/pricing tools own dates and amounts.
    if (
        metadata.family == "promotions"
        or "no_disclosure_before_program_start" in metadata.temporal_rules
    ):
        return "promotion_requires_tool"
    if metadata.disclosure == "restock_projection":
        return "forecast_requires_tool"
    return None


def covers(body: str, intent: Intent) -> bool:
    # Evidence retains accents: "có" is not "cỡ", "nhận" is not "nhãn".
    body = unicodedata.normalize("NFC", body).lower()
    return bool(intent.facets) and all(re.search(FACETS[f], body) for f in intent.facets)


def scope_supported(query: str, body: str) -> bool:
    """Require unrecognised content terms in source, beyond a familiar policy facet.

    This conservative lexical check has false negatives. It is not a confidence
    score, ranking change, or proof of general semantic entailment.
    """
    text = fold(query)
    for pattern, replacement in (
        (r"doi co|co khac|co rong|co nho", "size"),
        (r"ton tien|ai chiu cuoc|ai chiu phi", "phi"),
    ):
        text = re.sub(pattern, replacement, text)
    conversational = set(
        (
            "chinh sach toi minh cua nay cho biet hoi ve muon co khong duoc thi la va hay "
            "khi bao nhieu lau may ngay thoi han con kip qua da vua nhan mua don hang "
            "lan dau tien thu hai gui lai lay khac rong nho ao giay chat bo mac "
            "doi tra size mau phi cuoc mat ton hoan tien dieu kien tem nhan "
            "bao hanh cach nao bang luc"
        ).split()
    )
    terms = set(re.findall(r"[a-z0-9]+", text)) - conversational
    source_terms = set(re.findall(r"[a-z0-9]+", fold(body)))
    return terms <= source_terms


def initial_decision(request: KnowledgeRequest, intent: Intent):
    """Fixed, non-echoing reasons. No policy output confirms a business action."""
    if not boundary_safe(request.query_redacted):
        return "abstain", "Yêu cầu chưa qua kiểm tra an toàn nội dung.", [], ["INPUT_UNSAFE"]
    if intent.topic == "restricted":
        return "abstain", "Thông tin này không được cung cấp trong tư vấn khách hàng.", [], []
    if intent.topic == "medical":
        return (
            "handoff_required",
            "Cần người phụ trách hỗ trợ; tài liệu không thay tư vấn y tế.",
            ["handoff.transfer"],
            [],
        )
    if intent.topic == "create_order":
        # knowledge/1.0 deliberately has no order.create. Never substitute
        # order.update for creation or invent a tool outside the contract.
        return (
            "handoff_required",
            "Yêu cầu tạo đơn cần được chuyển đến người phụ trách để xử lý.",
            ["handoff.transfer"],
            [],
        )
    if intent.topic == "action":
        return (
            "needs_clarification",
            "Cần xác minh đơn và thực hiện bằng công cụ trước khi xác nhận kết quả.",
            ["order.status", "order.update"],
            [],
        )
    if intent.topic == "stock":
        return (
            "needs_clarification",
            "Cần xác minh SKU và tồn kho hiện tại; lịch dự kiến không xác nhận còn hàng.",
            ["catalog.search", "inventory.check"],
            ["FORECAST_NOT_LIVE_STOCK"],
        )
    if intent.topic in {"price", "promotion"}:
        return (
            "needs_clarification",
            "Cần công cụ xác minh điều kiện và thông tin được phép công bố tại ngày gọi.",
            ["catalog.search", "pricing.get_quote"],
            [],
        )
    if intent.topic == "unsupported":
        return (
            "abstain",
            "Chưa có đủ bằng chứng trực tiếp trong tài liệu để trả lời câu hỏi.",
            [],
            [],
        )
    if intent.specific_order and not request.order_created_on:
        return (
            "needs_clarification",
            "Cần ngày tạo đơn đã xác minh để chọn phiên bản chính sách.",
            ["order.status"],
            ["ORDER_DATE_REQUIRED"],
        )
    if intent.needs_receipt and not request.received_on:
        return (
            "needs_clarification",
            "Cần ngày nhận hàng đã xác minh để kiểm thời hạn; không dùng ngày tạo đơn thay thế.",
            ["order.status"],
            ["RECEIPT_DATE_REQUIRED"],
        )
    if intent.specific_order:
        # Contract 1.0 has no date/SKU provenance. Do not treat caller fields as
        # verified tool facts or conclude eligibility in this standalone service.
        return None
    return None
