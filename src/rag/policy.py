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
    "window": r"(?:đổi|trả)[^.\n]*(?:trong vòng|thời hạn)[^.\n]*ngày",
    "payment_window": r"(?:thời hạn thanh toán|thanh toán trong vòng)[^.\n]*(?:ngày|giờ)",
    "refund": r"hoàn tiền",
    "return_request": r"(?:gọi hotline|nhắn Zalo OA)[^.\n]*mã đơn hàng[^.\n]*lý do",
    "conditions": r"\btem\b|\bnhãn\b|\bseal\b|sử dụng|điều kiện",
    "warranty": r"bảo hành",
    "payment": r"thanh toán|chuyển khoản|ví điện tử|tiền mặt",
    "payment_methods": r"chuyển khoản.*(?:ví|thẻ)",
    "installments": r"trả góp",
    "cod": r"\bcod\b",
    "cod_limit": (
        r"chấp nhận\s+COD[^;\n!?]*?đơn\s+dưới\s+\d[\d.]*đ|"
        r"đơn\s+trên\s+\d[\d.]*đ\s+không\s+áp dụng\s+COD"
    ),
    "cod_fee": r"phí thu hộ",
    "refund_channel": r"hoàn.*(?:chuyển khoản|phương thức)|(?:cod|online).*→",
    "refund_window": r"hoàn tiền[^.\n]*(?:\d+[–-]\d+|\d+)\s+ngày",
    "unavailable_size": r"size/màu mới còn hàng.*hết hàng",
    "delivery_time": r"ngày làm việc.*(?:nội thành|khu vực)|khu vực.*ngày làm việc",
    "delivery_attempts": r"giao tối đa.*lần.*hoàn về",
    "opening_hours": r"thứ hai.*thứ bảy.*chủ nhật",
    "maintenance": r"(?:màng|lõi) lọc.*(?:thay|tháng)|thay.*(?:màng|lõi)",
    "privacy_process": r"xóa hồ sơ[^.\n]*\d+\s+giờ",
    "battery": r"pin(?: sạc)?.*(?:giờ|aa|adapter)",
    "noise": r"độ ồn|\bdb\b",
    "power": r"cần điện|công suất|\d+\s*w\b",
    "child_lock": r"khóa trẻ em",
    "material": r"chất liệu|vải|upper|da tổng hợp",
    "size_chart": r"chiều dài.*\(cm\).*runlite|size.*ngực.*\(cm\)",
    "cod_confirmation": r"(?:gọi xác nhận|gọi trong).*?(?:giữ|hủy)",
    "cod_contact_window": r"không liên lạc được[^.\n]*\d+\s+lần gọi trong\s+\d+\s*h",
    "callback_hours": r"lịch gọi lại.*giờ làm việc",
    "calendar_exception": r"nghỉ.*tổng đài không hoạt động.*hẹn gọi lại",
    "room_choice": r"phòng.*(?:airpure|xiaomi).*m²|room_area_m2",
    "cadr_formula": r"cadr tối thiểu.*thể tích.*công thức",
    "pet_filter": r"thú cưng.*lớp lọc thô",
    "room_capacity": r"\|\s*SKU\s*\|\s*CADR.*Diện tích phù hợp",
    "water_source": r"nước máy[^.\n]*:\s*(?:RO|UF)",
    "water_constraints": r"nguồn nước phù hợp",
    "stock_guidance": r"inventory\.check.*in_stock.*false.*không tạo đơn chờ",
    "bundle_rules": r"combo.*SKU riêng.*không áp thêm.*thành phần",
    "promo_dates": r"ngày.*tạo đơn.*start.*end.*đơn đã tạo",
    "promo_stack": r"stackable: true.*stackable: false.*không.*cộng",
    "promo_choice": r"giá cuối.*giá niêm yết.*giá thấp nhất",
    "promo_conditions": r"conditions.*min_qty.*exclude_variant_size",
    "promo_gifts": r"quà tặng.*sản phẩm chính còn hàng.*quà còn tồn",
    "promo_region": r"conditions.region.*địa chỉ giao hàng.*không theo đầu số",
    "promo_trade": r"đơn đã giao chứa.*CRM.*máy cũ.*không yêu cầu.*hoạt động",
    "promo_authority": r"không được tự giảm giá.*chuyển cho quản lý",
}


def classify(request: KnowledgeRequest) -> Intent:
    q = fold(request.query_redacted)
    specific = bool(request.order_created_on or request.received_on) or contains(
        q,
        r"don (nay|cua|tao|mua)|\bod\d+\b|cua (toi|minh)|"
        r"toi (da |vua )?(mua|nhan)|vua nhan|da nhan",
    )
    action = contains(q, r"(tao|huy|cap nhat|sua) don|doi giup|tra giup|dat (hang|giup)")
    # This published customer-facing calendar uses "ngày nghỉ nội bộ" as its
    # heading; that phrase alone does not request confidential internal data.
    if contains(q, r"ngay nghi noi bo|lich nghi (cua )?(shop|tong dai)") and not contains(
        q, r"gia san|nha cung cap|luong nhan vien|so luong nhap|bien loi nhuan|gia nhap"
    ):
        return Intent("opening", ("opening_calendar",), ("calendar_exception",))
    if contains(
        q,
        r"noi bo|gia san|nha cung cap|luong nhan vien|so luong nhap|"
        r"bien loi nhuan|gia nhap|nhap vao",
    ):
        return Intent("restricted")
    if contains(q, r"dieu tri|chua benh|y te|hen suyen|kho tho|di ung|khang sinh") or re.search(
        r"\bthuốc\b", request.query_redacted.lower()
    ):
        return Intent("medical")
    if contains(q, r"radon|tuong thich.*(xe|o to)|lap.*(xe|o to)|isofix"):
        return Intent("unsupported")
    if contains(q, r"tao don|dat (hang|giup)"):
        return Intent("create_order", action=True)
    if action:
        return Intent("action", specific_order=True, action=True)
    if contains(
        q,
        r"thu cu doi moi|trade.in|gift.filter|tang kem|tang them|qua tang|cong don|"
        r"combo.*(?:tang|qua|cong don)",
    ):
        return Intent("promotion")
    if "stock" in commerce_claims(q) and not contains(
        q, r"doi (?:size|co|mau)|(?:doi|tra) (?:lai )?(?:hang|san pham)|hoan tien"
    ):
        return Intent("stock")
    if contains(q, r"\bgia\b|tong bao nhieu|re nhat|khuyen mai|giam gia|chuong trinh|11/11"):
        return Intent("promotion" if contains(q, r"khuyen mai|chuong trinh|11/11") else "price")
    if contains(q, r"hen goi lai|dat lich|lich goi lai"):
        facets = ("callback_hours",)
        if contains(q, r"\d{1,2}/\d{1,2}|ngay nghi|thu hai|chu nhat"):
            facets += ("calendar_exception",)
        return Intent("callback", ("opening_calendar",), facets)
    if contains(q, r"(?:chan|nguc|chieu cao|can nang).*(?:size|co)|chon size") and not contains(
        q, r"doi|tra"
    ):
        return Intent("fitting", ("spec_fashion_baby",), ("size_chart",))
    if contains(q, r"phong|dien tich") and contains(q, r"chon|cadr|phu hop"):
        facets = ["room_choice", "room_capacity"]
        if contains(q, r"cadr|the tich|tran"):
            facets.append("cadr_formula")
        if contains(q, r"thu cung"):
            facets.append("pet_filter")
        return Intent("room", ("faq", "spec_appliances"), tuple(facets))
    if contains(q, r"may loc nuoc") and contains(q, r"nao|chon|phu hop"):
        facets = ["water_source", "water_constraints"]
        if contains(q, r"dien"):
            facets.append("power")
        return Intent("water_choice", ("faq", "spec_appliances"), tuple(facets))
    # Refund channels belong to returns, even when COD is mentioned. Otherwise
    # a payment paragraph could mask the missing refund evidence.
    if contains(q, r"thanh toan|tien mat|tra bang|chuyen khoan|\bcod\b|tra gop") and not contains(
        q, r"hoan tien|tra hang|hoan hang"
    ):
        if contains(q, r"tra gop"):
            return Intent("payment", ("shipping_payment",), ("installments",), specific)
        if contains(q, r"\bcod\b"):
            if contains(q, r"xac nhan|khong nghe may|bi huy|tam giu"):
                facets = ("cod_confirmation",)
                if contains(q, r"bao lau|huy|khong nghe may|khong lien lac|may lan"):
                    facets += ("cod_contact_window",)
                return Intent("payment", ("shipping_payment", "cod_returns"), facets)
            facets = ["cod"]
            if contains(q, r"toi da|gioi han|trieu|bao nhieu"):
                facets.append("cod_limit")
            if contains(q, r"thu ho"):
                facets.append("cod_fee")
            return Intent("payment", ("shipping_payment", "cod_returns"), tuple(facets), specific)
        facets = ("payment",)
        if contains(q, r"cach nao|phuong thuc|tra bang|khong co tien mat"):
            facets = ("payment_methods",)
        if contains(q, r"bao lau|may ngay|thoi han|bao nhieu ngay"):
            facets += ("payment_window",)
        return Intent("payment", ("shipping_payment",), facets, specific)
    if contains(q, r"\bdoi\b|\btra\b|hoan tien|hoan hang|size|gui lai.*(?:co|cuoc)"):
        facets = []
        for name, pattern in (
            ("size", r"size|doi co|co (khac|rong|nho)|doi mau"),
            ("fee", r"ton tien|phi|cuoc|ai chiu"),
            ("window", r"bao (nhieu|lau)|may ngay|thoi han|con (duoc|kip)|qua han"),
            ("refund", r"hoan tien"),
            ("conditions", r"dieu kien|boc seal|da (giat|dung)"),
            ("refund_channel", r"(?:hoan|tra).*(?:kieu gi|kenh|phuong thuc|cod|online)"),
            ("unavailable_size", r"(?:size|co|mau).*het hang"),
            (
                "return_request",
                r"(?:cach|quy trinh|thu tuc|lam sao).*(?:hoan hang|tra hang|doi hang|doi tra)",
            ),
        ):
            if contains(q, pattern):
                facets.append(name)
        if not facets and contains(q, r"\b(?:hoan hang|tra hang|doi hang)\b"):
            facets.append("return_request")
        if "refund" in facets and contains(q, r"\d+\s*ngay") and "window" not in facets:
            facets.append("window")
        if "refund" in facets and "window" in facets:
            facets[facets.index("window")] = "refund_window"
        return Intent("returns", ("returns",), tuple(facets), specific, specific)
    if contains(q, r"bao hanh"):
        return Intent("warranty", ("warranty",), ("warranty",), specific, specific)
    if contains(q, r"giao|nhan.*hang"):
        if contains(q, r"may lan|bao nhieu lan|that bai"):
            return Intent("shipping", ("shipping_payment",), ("delivery_attempts",), specific)
        if contains(q, r"may ngay|bao lau|thoi gian|bao nhieu ngay"):
            return Intent("shipping", ("shipping_payment",), ("delivery_time",), specific)
    if contains(q, r"tong dai|gio lam viec"):
        return Intent("opening", ("opening_calendar",), ("opening_hours",))
    if contains(q, r"thay.*(mang|loi)|(mang|loi).*thay"):
        return Intent("maintenance", ("warranty", "spec_appliances"), ("maintenance",))
    if contains(q, r"xoa.*(thong tin|du lieu|ho so)"):
        if contains(q, r"^(?:hay|xin|lam on)\b|giup (toi|minh)|cho (toi|minh)|cua (toi|minh)"):
            return Intent("privacy_action", action=True)
        return Intent("privacy", ("cod_returns",), ("privacy_process",))
    # Source-derived attribute vocabulary, not product/query IDs. Unknown brands,
    # measurements and relations still need literal source support below.
    specs = tuple(
        name
        for name, pattern in (
            ("battery", r"\bpin\b"),
            ("noise", r"do on|\bdb\b"),
            ("power", r"can dien|cong suat"),
            ("child_lock", r"khoa tre em"),
            ("material", r"chat lieu|vai gi|da gi"),
        )
        if contains(q, pattern)
    )
    if specs:
        return Intent("specifications", ("spec_appliances", "spec_fashion_baby"), specs)
    return Intent("unsupported")


def allowed(
    metadata, request: KnowledgeRequest, intent: Intent, *, promotion_reviewed=False
) -> str | None:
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
    # A reviewed calendar permits conditional application guidance only.
    # Pricing tools still own amounts/eligibility; this is not proof of a quote.
    if (
        metadata.family == "promotions"
        or "no_disclosure_before_program_start" in metadata.temporal_rules
    ) and not promotion_reviewed:
        return "promotion_requires_tool"
    if metadata.disclosure == "restock_projection":
        return "forecast_requires_tool"
    return None


def covers(body: str, intent: Intent) -> bool:
    # Evidence retains accents: "có" is not "cỡ", "nhận" is not "nhãn".
    body = unicodedata.normalize("NFC", body).lower()
    return bool(intent.facets) and set(intent.facets) <= covered_facets(body, intent)


def covered_facets(body: str, intent: Intent) -> set[str]:
    """Claim coverage in source BODY, never in a score or shared document header."""
    body = unicodedata.normalize("NFC", body).lower().replace("**", "")
    return {f for f in intent.facets if re.search(FACETS[f], body, flags=re.DOTALL | re.IGNORECASE)}


def guidance_intent(request: KnowledgeRequest, intent: Intent) -> Intent | None:
    """Optional conditional context for a decision which STILL needs a tool.

    This never proves all query claims, changes a decision or authorizes an action.
    Only reviewed public guidance is eligible; promotion/forecast denials remain.
    """
    q = request.query_redacted
    if intent.topic == "callback":
        return intent
    if intent.topic == "stock" and contains(q, r"het hang|tra loi|tu van|xu ly"):
        return Intent("stock_guidance", ("faq",), ("stock_guidance",))
    if intent.topic in {"price", "promotion"}:
        facets = []
        for facet, pattern in (
            ("promo_dates", r"het han|ngay|hom|thang|bao gia|giu gia"),
            ("promo_stack", r"cong (?:don|them|voi|chung)|dong thoi|ket hop"),
            ("promo_choice", r"co loi|tot nhat|chon.*chuong trinh"),
            ("promo_conditions", r"dieu kien|may thu (?:hai|2)|size|so luong"),
            ("promo_gifts", r"tang|qua|gift"),
            ("promo_region", r"vung|mien|dia chi|dau so"),
            ("promo_trade", r"thu cu doi moi|trade.in"),
            ("promo_authority", r"giam them|ngoai.*chuong trinh"),
        ):
            if contains(q, pattern):
                facets.append(facet)
        if contains(q, r"\bcombo\b"):
            facets.append("bundle_rules")
        if facets:
            return Intent("promotion_guidance", ("promotions", "faq"), tuple(facets))
    if intent.topic == "price" and contains(q, r"phong|dien tich") and contains(q, r"cadr|chon"):
        facets = ["room_choice", "room_capacity"]
        if contains(q, r"cadr|the tich|tran"):
            facets.append("cadr_formula")
        if contains(q, r"thu cung"):
            facets.append("pet_filter")
        return Intent("room", ("faq", "spec_appliances"), tuple(facets))
    return None


def table_rows(body: str) -> tuple[list[str], list[list[str]]]:
    rows = [
        list(map(str.strip, line.strip().strip("|").split("|")))
        for line in body.splitlines()
        if line.strip().startswith("|")
    ]
    if len(rows) < 3 or any(len(r) != len(rows[0]) for r in rows[2:]):
        return [], []
    if len({r[0].upper() for r in rows[2:]}) != len(rows[2:]):
        return [], []
    return rows[0], rows[2:]


def recommendation_rows(query: str, body: str, intent: Intent) -> list[dict]:
    """Conjoin constraints on ONE source row, never across products or columns.

    These are candidate witnesses, not catalog availability or a final choice.
    Unknown attributes stay unresolved; no brand aliases or numeric defaults.
    """
    header, rows = table_rows(body)
    names = [fold(x).lower() for x in header]
    q = fold(query)
    fields: dict[str, int] = {}
    matches = []
    if intent.topic == "room":
        areas = re.findall(r"(?<![\d.,+\-])(\d+(?:[.,]\d+)?)\s*m[²2]\b", q)
        if len(areas) != 1 or "dien tich phu hop" not in names:
            return []
        area = float(areas[0].replace(",", "."))
        if area <= 0 or contains(q, r"\d+\s*(?:-|–|den)\s*\d+\s*m[²2]"):
            return []
        fields["room_area"] = names.index("dien tich phu hop")
        for row in rows:
            value = re.fullmatch(r"≤\s*(\d+(?:[.,]\d+)?)\s*m²", row[fields["room_area"]])
            if value and area <= float(value[1].replace(",", ".")):
                matches.append(row)
    elif intent.topic == "water_choice":
        if "can dien" not in names or "nguon nuoc phu hop" not in names:
            return []
        fields = {
            "power": names.index("can dien"),
            "water_source": names.index("nguon nuoc phu hop"),
        }
        # A query must state its source; an unknown source cannot borrow a row's.
        sources = [s for s in ("nuoc may", "nuoc gieng khoan", "nuoc nhiem phen") if s in q]
        if len(sources) != 1:
            return []
        if contains(q, r"khong (?:phai|chi|nhat thiet).{0,30}dien"):
            return []  # Negation scope is ambiguous; do not guess a boolean.
        technologies = set(re.findall(r"\b(?:ro|uf)\b", q))
        if len(technologies) > 1:
            return []
        if technologies and "cong nghe" not in names:
            return []
        no_power = contains(q, r"khong (?:can|dung|ton) dien")
        for row in rows:
            if technologies and fold(row[names.index("cong nghe")]) not in technologies:
                continue
            if sources[0] not in fold(row[fields["water_source"]]):
                continue
            if "power" in intent.facets and (
                (no_power and fold(row[fields["power"]]) != "khong")
                or (not no_power and not fold(row[fields["power"]]).startswith("co"))
            ):
                continue
            matches.append(row)
    return [
        {
            "sku": row[0],
            "cells": {f: {"header": header[i], "value": row[i]} for f, i in fields.items()},
        }
        for row in matches
        if re.fullmatch(r"SKU-[A-Z0-9]+(?:-[A-Z0-9]+)*", row[0])
    ]


def scope_supported(query: str, body: str, intent: Intent | None = None) -> bool:
    """Require unrecognised content terms in source, beyond a familiar policy facet.

    This conservative lexical check has false negatives. It is not a confidence
    score, ranking change, or proof of general semantic entailment.
    """
    text = fold(query)
    if intent is not None and intent.topic == "room":
        areas = [float(n.replace(",", ".")) for n in re.findall(r"(\d+(?:[.,]\d+)?)\s*m[²2]", text)]
        ranges = [
            (float(a), float(b)) for a, b in re.findall(r"(\d+)\s*[–-]\s*(\d+)\s*m[²2]", fold(body))
        ]
        ceilings = [float(n) for n in re.findall(r"phong\s+duoi\s*(\d+)\s*m[²2]", fold(body))]
        if areas and not all(
            any(lo <= area <= hi for lo, hi in ranges) or any(area < hi for hi in ceilings)
            for area in areas
        ):
            return False
    if intent is not None:
        text = scope_expression(text, intent, question=True)
        body = scope_expression(fold(body), intent, question=False)
    for pattern, replacement in (
        (r"doi co|co khac|co rong|co nho", "size"),
        (r"ton tien|ai chiu cuoc|ai chiu phi", "phi"),
        (r"shipper", "don vi van chuyen"),
        (r"ship\s+(?=cod)", ""),
    ):
        text = re.sub(pattern, replacement, text)
    conversational = set(
        (
            "chinh sach toi minh tui chao cua nay cho biet hoi ve muon co khong duoc thi la va hay "
            "khi bao nhieu lau may ngay thoi han con kip qua da vua nhan mua don hang "
            "lan dau tien thu hai gui lai lay khac rong nho ao giay chat bo mac "
            "doi tra size mau phi cuoc mat ton hoan tien dieu kien tem nhan "
            "bao hanh cach nao bang luc "
            "ben em anh chi xin vui long nhe a roi neu sao du thi se "
            "kieu gi den o mat phai nhung mot chiec vua ven hoi "
            "toi da thap nhat dung hay khach nhu the"
        ).split()
    )
    terms = set(re.findall(r"[a-z0-9]+", text)) - conversational
    source_terms = set(re.findall(r"[a-z0-9]+", fold(body)))
    return terms <= source_terms


def scope_expression(text: str, intent: Intent, *, question: bool) -> str:
    """Normalize typed operators/relations, not a growing list of ignored nouns.

    Quantities in correction questions are proposed values, not evidence. Only
    bound policy duration/COD queries get that treatment; attributes/entities
    and unsupported nouns remain mandatory source terms.
    """
    text = text.replace("**", "")
    if question and intent.topic == "opening":
        text = re.sub(r"\bcua shop\b", " ", text)
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)
    # Unit spacing is semantic formatting, not a term to ignore. Keep the
    # numeric value for source range checks performed before normalization.
    text = re.sub(r"(?<=\d)(?=m[²2])", " ", text)
    text = re.sub(r"\bm2\b", "m²", text)
    for pattern, replacement in (
        (r"thong tin ca nhan|du lieu ca nhan", "ho so"),
        (r"chan dai", "chieu dai chan"),
        (r"khong nghe may", "khong xac nhan"),
        (r"lam gi", "cach"),
        (r"\b(?:tui|toi|minh)\b", " "),
        (r"\b(?:mun|muon)\b", " "),
        (r"\b(?:hoi|ve)\b", " "),
        (r"\b(?:quy|trinh)\b", " "),
    ):
        text = re.sub(pattern, replacement, text)
    # Conjunctions are syntactic operators in either question or source.
    text = re.sub(r"\b(?:ma|nhung|neu|thi)\b", " ", text)
    if not question:
        text = re.sub(r"(\w+)\s+\d+\s*/\s*(\d+\s+\w+)", r"\g<0> \1 \2", text)
    if question and set(intent.facets) & {"refund_window", "cod_limit", "cod_confirmation"}:
        text = re.sub(r"\d+(?:[.,]\d+)*\s*(?:ngay(?: lam viec)?|gio|trieu)", " ", text)
    if question and intent.topic == "room":
        text = re.sub(r"\d+(?:[.,]\d+)?\s*m[²2]", "m²", text)
    if intent.topic == "fitting":
        text = re.sub(r"\bdi\b", "chon", text)
    text = re.sub(r"\bbi\s+(?=huy\b)", "", text)
    return text


def subject_body(query: str, body: str, intent: Intent) -> str:
    """For named prose products, bind attributes to the subject's own block.

    No assertion of general entailment: unknown subjects still fail scope.
    Tables retain headers/rows; a friendly name without a literal SKU requires
    catalog resolution downstream, never an inferred SKU alias here.
    """
    if intent.topic != "specifications" or "|" in body:
        return body
    blocks = re.split(r"(?<=[.!?])\s+(?=[A-ZĐ][^:\n]{1,45}:)", body)
    matches = []
    for block in blocks:
        if ":" not in block:
            continue
        subject = fold(block.split(":", 1)[0]).strip()
        brand = subject.split()[0] if subject else ""
        if subject in fold(query) or (
            len(brand) >= 3 and re.search(r"\b" + re.escape(brand) + r"\b", fold(query))
        ):
            matches.append(block)
    # Multi-entity comparison needs role alignment, not a union of attributes.
    if len(matches) > 1:
        return ""
    if len(blocks) > 1 and not matches:
        return ""
    return matches[0] if matches else body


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
    if intent.topic == "privacy_action":
        return (
            "handoff_required",
            "Cần người phụ trách xác minh yêu cầu xóa dữ liệu; chưa xác nhận đã xóa hồ sơ.",
            ["handoff.transfer"],
            ["PRIVACY_ACTION_NOT_EXECUTED"],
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
            ["catalog.search", "inventory.check"]
            + (["pricing.get_quote"] if "price" in commerce_claims(request.query_redacted) else []),
            ["FORECAST_NOT_LIVE_STOCK"],
        )
    if intent.topic == "callback":
        return (
            "needs_clarification",
            "Cần kiểm tra lịch làm việc và xác nhận khung giờ trước khi đặt lịch gọi lại.",
            ["schedule.callback"],
            ["CALLBACK_NOT_BOOKED"],
        )
    if intent.topic in {"price", "promotion"}:
        return (
            "needs_clarification",
            "Cần công cụ xác minh điều kiện và thông tin được phép công bố tại ngày gọi.",
            ["catalog.search", "pricing.get_quote"]
            + (
                ["inventory.check"]
                if contains(request.query_redacted, r"qua|tang|gift|het hang")
                else []
            ),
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


def commerce_claims(query):
    """Independent commerce predicates; no query/product/QA lookup table."""
    claims = []
    if contains(query, r"ton kho|(?:con|co|het) hang|hang ve|nhap hang|du kien ve|con ban"):
        claims.append("stock")
    if contains(query, r"\bgia\b|tong bao nhieu|re nhat|khuyen mai|giam gia|chuong trinh|11/11"):
        claims.append("price")
    return tuple(claims)


def table_claims(query, body, facets):
    """Bind each predicate to one explicit SKU row and its actual column.

    No friendly-name alias inference, comparisons, value arithmetic or ownership.
    The evidence text remains the compiler's verified original projection.
    """
    skus = set(re.findall(r"(?<![\w-])SKU-[A-Z0-9]+(?:-[A-Z0-9]+)*(?![\w-])", query.upper()))
    if len(skus) != 1:
        return None
    sku = next(iter(skus))
    rows = [
        list(map(str.strip, line.strip().strip("|").split("|")))
        for line in body.splitlines()
        if line.strip().startswith("|")
    ]
    if len(rows) < 3:
        return None
    header = rows[0]
    matches = [row for row in rows[2:] if row and row[0].upper() == sku]
    if len(matches) != 1 or len(matches[0]) != len(header):
        return None
    cells = {}
    for facet in facets:
        indexes = [
            i
            for i, name in enumerate(header)
            if facet in covered_facets(name, Intent("specifications", facets=(facet,)))
        ]
        if len(indexes) != 1:
            return None
        i = indexes[0]
        value = matches[0][i]
        if not value or value in {"-", "—", "?"}:
            return None
        cells[facet] = {"header": header[i], "value": value}
    return {"sku": sku, "cells": cells}
