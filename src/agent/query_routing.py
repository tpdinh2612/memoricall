"""Validate one provider-produced query rewrite before choosing a live agent path."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.knowledge import KnowledgeRequest
from src.memory.privacy import require_safe
from src.rag.policy import classify


class QueryRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    normalized_query: str = Field(min_length=1, max_length=4000)
    rewritten_query: str = Field(min_length=1, max_length=4000)
    intent: Literal["greeting", "policy", "catalog", "order", "memory", "other"]
    path: Literal["fast", "complex", "out_of_scope"]
    entities: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def safe_projection(self):
        require_safe([self.normalized_query, self.rewritten_query, self.entities])
        if len(self.entities) > 12 or any(len(k) > 40 or len(v) > 120 for k, v in self.entities.items()):
            raise ValueError("QUERY_ENTITIES_TOO_LARGE")
        return self


def _policy_intent(query: str, today):
    try:
        return classify(KnowledgeRequest(
            knowledge_schema_version="knowledge/1.0", request_id="live-route",
            query_redacted=query, call_date=today,
        ))
    except ValueError:
        return None


def validate_route(raw: dict, *, original: str, history: list[dict], today,
                   active_intent: str | None = None) -> QueryRoute:
    """The model may rewrite wording, never invent an identifier or grant a fast route."""
    route = QueryRoute.model_validate(raw)
    source = " ".join([original, *(str(t.get("customer", "")) + " " + str(t.get("agent", ""))
                                   for t in history[-4:])])
    original_ids = re.findall(r"(?i)\bSKU-[A-Za-z0-9-]+\b|\b\d[\d.,/-]*\b", original)
    for query in (route.normalized_query, route.rewritten_query):
        if any(token.casefold() not in query.casefold() for token in original_ids):
            raise ValueError("QUERY_REWRITE_DROPPED_IDENTIFIER")
        for token in re.findall(r"(?i)\bSKU-[A-Za-z0-9-]+\b|\b\d[\d.,/-]*\b", query):
            if token.casefold() not in source.casefold():
                raise ValueError("QUERY_REWRITE_INVENTED_IDENTIFIER")
    # Force business actions and account-specific questions through tool reasoning.
    q = route.rewritten_query
    intent = _policy_intent(q, today)
    if re.search(r"(?i)(tạo đơn|đặt hàng|chốt đơn|hủy đơn|đổi giúp|trả giúp|mã đơn|đơn của)", q):
        route.path = "complex"
    elif active_intent in {"order", "catalog", "callback", "return_product"} and re.search(
        r"(?i)^\s*(?:ok|ừ|uh|đồng ý|lấy cái đó|lấy mẫu đó|thôi không lấy|đổi ý|"
        r"màu khác|mẫu khác|gọi lại|tiếp tục)\b", q
    ):
        route.path = "complex"
    elif intent and intent.topic in {"action", "create_order", "privacy_action", "stock",
                                    "price", "promotion", "restricted", "medical"}:
        route.path = "complex"
    elif intent and intent.topic in {"returns", "warranty", "payment", "shipping", "callback",
                                    "opening", "maintenance", "privacy", "fitting"}:
        route.intent = "policy"
        route.path = "fast" if not intent.specific_order and not intent.action else "complex"
    elif route.path == "fast" and route.intent not in {"greeting", "catalog", "memory"}:
        route.path = "complex"
    # Unknown topics may be out of scope, but known shop requests must still be handled.
    if route.path == "out_of_scope" and re.search(
        r"(?i)(shop|sản phẩm|giày|máy lọc|giá|hàng|đơn|khách|trước|lần trước|size|sku)", q
    ):
        route.path = "complex"
    return route


def fallback_route(query: str) -> QueryRoute:
    return QueryRoute(normalized_query=query, rewritten_query=query,
                      intent="other", path="complex", entities={})
