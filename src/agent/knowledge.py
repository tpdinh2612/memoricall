"""Trusted-host context broker and explicit tool/model boundary for RAG integration.

No planner, business formulas or authentication are invented here. Authorization
is an injected host policy, denied by default. Resolver success is not auth.
"""

import re
from copy import deepcopy
from datetime import date
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

from src.contracts.knowledge import KnowledgeRequest
from src.memory.identity import resolve_identity
from src.memory.models import IdentityRequest
from src.rag.commerce import SKU, basket_lines, quote_context, reconcile_basket
from src.rag.config import digest
from src.rag.policy import boundary_safe, commerce_claims
from src.rag.subjects import resolve_catalog_subject
from src.rag.trust import issue
from src.tools.session import source_fingerprint

READ_TOOLS = {"catalog.search", "inventory.check", "pricing.get_quote", "order.status"}
CANONICAL_TOOLS = READ_TOOLS | {
    "crm.get_customer",
    "order.create",
    "order.update",
    "schedule.callback",
    "handoff.transfer",
}


def public_observation(name, raw, *, call_date):
    """Explicit projection; never recursive passthrough of unknown backend fields."""
    try:
        return _public_observation(name, raw, call_date=call_date)
    except (TypeError, ValueError, KeyError, AttributeError):
        return {"error": "TOOL_CONTENT_UNSAFE", "tool": "unavailable"}


def _public_observation(name, raw, *, call_date):
    result: dict[str, Any]
    if name not in CANONICAL_TOOLS:
        return {"error": "UNKNOWN_TOOL", "tool": "unavailable"}
    if "error" in raw:
        codes = {
            "timeout",
            "tool_busy_timeout",
            "backend_session_unavailable",
            "backend_worker_error",
            "backend_error",
            "invalid_backend_result",
            "tool_disabled",
            "unknown_tool",
            "invalid_args",
            "order_access_denied",
            "call_date_mismatch",
            "tool_source_changed",
        }
        return {
            "error": raw["error"] if raw["error"] in codes else "TOOL_OPERATION_FAILED",
            "tool": name,
            "outcome_unknown": raw.get("outcome_unknown") is True,
        }
    fields = {
        "inventory.check": ("sku", "in_stock", "discontinued", "successor_sku", "restock_expected"),
        "pricing.get_quote": ("sku", "list_price_vnd", "final_price_vnd", "freeship"),
        "order.create": (
            "order_id",
            "status",
            "total_vnd",
            "needs_confirmation_call",
            "estimated_delivery",
        ),
        "order.update": (
            "action",
            "status",
            "fee_vnd",
            "price_diff_vnd",
            "refund_vnd",
            "extra_payment_vnd",
            "refund_days",
        ),
        "schedule.callback": ("callback_at", "status"),
        "handoff.transfer": ("ticket_id", "status"),
    }
    if name == "catalog.search":
        attrs = {
            "warranty_months",
            "room_area_m2",
            "child_safe_lock",
            "discontinued",
            "successor_sku",
        }
        result = {
            "items": [
                {
                    "sku": p.get("sku"),
                    "product_name": p.get("name"),
                    "list_price_vnd": p.get("list_price_vnd"),
                    "attributes": {k: v for k, v in p.get("attributes", {}).items() if k in attrs},
                    "variants": [
                        {
                            k: v
                            for k, v in x.items()
                            if k in {"variant_sku", "size", "color", "price_delta_vnd"}
                        }
                        for x in p.get("variants", [])
                    ],
                }
                for p in raw.get("items", [])
            ]
        }
    elif name == "order.status":
        result = {
            "orders": [
                {k: v for k, v in x.items() if k in {"sku", "status", "created_on", "received_on"}}
                for x in raw.get("orders", [])
            ]
        }
    else:
        result = {k: raw[k] for k in fields.get(name, ()) if k in raw}
    if name == "pricing.get_quote":
        if type(result.get("final_price_vnd")) is not int or result["final_price_vnd"] < 0:
            return {"error": "TOOL_CONTENT_UNSAFE", "tool": name}
        if "list_price_vnd" in result and (
            type(result["list_price_vnd"]) is not int
            or result["final_price_vnd"] > result["list_price_vnd"]
        ):
            return {"error": "TOOL_CONTENT_UNSAFE", "tool": name}
        if "applied_promos" in raw:
            from src.rag.config import ROOT
            from src.rag.promotions import quote_programs

            result["applied_promos"] = quote_programs(raw, call_date, ROOT)
    if name == "inventory.check" and result.get("restock_expected", "9999") < call_date.isoformat():
        result["forecast_stale"] = True  # Do not change in_stock from a forecast.

    def safe(value):
        if isinstance(value, str):
            return boundary_safe(value)
        if isinstance(value, dict):
            containers = {
                "items": list,
                "variants": list,
                "orders": list,
                "attributes": dict,
                "applied_promos": list,
            }
            booleans = {
                "in_stock",
                "discontinued",
                "child_safe_lock",
                "freeship",
                "needs_confirmation_call",
                "forecast_stale",
            }
            numbers = {
                "list_price_vnd",
                "final_price_vnd",
                "price_delta_vnd",
                "total_vnd",
                "fee_vnd",
                "price_diff_vnd",
                "refund_vnd",
                "extra_payment_vnd",
                "warranty_months",
                "room_area_m2",
                "discount_vnd",
            }
            strings = {
                "sku",
                "product_name",
                "variant_sku",
                "size",
                "color",
                "successor_sku",
                "status",
                "created_on",
                "received_on",
                "restock_expected",
                "order_id",
                "estimated_delivery",
                "callback_at",
                "ticket_id",
                "action",
                "refund_days",
                "promo_code",
                "type",
                "gift_sku",
            }
            for k, v in value.items():
                if k == "size" and type(v) is int and 0 < v < 1000:
                    continue
                if k in containers:
                    if not isinstance(v, containers[k]) or not safe(v):
                        return False
                elif k in booleans:
                    if type(v) is not bool:
                        return False
                elif k in numbers:
                    if v is not None and type(v) is not int:
                        return False
                elif k in strings:
                    if v is not None and (not isinstance(v, str) or not safe(v)):
                        return False
                else:
                    return False
            return True
        if isinstance(value, list):
            return all(safe(v) for v in value)
        return value is None or isinstance(value, (int, float, bool))

    required = {
        "catalog.search": {"items"},
        "inventory.check": {"sku", "in_stock"},
        "pricing.get_quote": {"sku", "final_price_vnd"},
        "order.status": {"orders"},
        "order.create": {"order_id", "status"},
        "order.update": {"status"},
        "schedule.callback": {"callback_at"},
        "handoff.transfer": {"ticket_id"},
    }
    return (
        result
        if name in required and required[name] <= result.keys() and safe(result)
        else {"error": "TOOL_CONTENT_UNSAFE", "tool": name}
    )


class ContextBroker:
    def __init__(
        self,
        service,
        tools,
        key,
        *,
        call_date: date,
        identity_request: IdentityRequest | None = None,
        authorize=None,
        approve_action=None,
        backend_kind="reference_mock",
    ):
        self.service, self.tools, self._key = service, tools, key
        self.call_date, self.identity_request = call_date, identity_request
        self.authorize = authorize or (lambda identity: False)
        self.approve_action = approve_action or (lambda name, args: False)
        self.backend_kind = backend_kind
        self.fingerprint = source_fingerprint()
        self.events = []
        self._crm: dict[str, Any] | None = None
        self._identity_error = False
        tools.set_private_guard(self._can_access)

    def _identity(self):
        self._identity_error = False
        if self.identity_request is None:
            return None
        self._crm = None

        def lookup(namespace, kind, value):
            raw = self.tools.execute("crm.get_customer", {kind: value})
            if raw.get("error"):
                self._identity_error = True
            if raw.get("error") or not raw.get("found"):
                return set()
            if raw.get("ambiguous"):
                return {x["customer_id"] for x in raw.get("candidates", [])}
            self._crm = raw
            return {raw["customer_id"]}

        identity = resolve_identity(self.identity_request, lookup)
        if identity.status != "resolved" or self._crm is None:
            return None
        try:
            authorized = self.authorize(identity) is True
        except Exception:
            authorized = False
        if self._crm.get("customer_id") != identity.customer_id or not authorized:
            return None
        return identity

    def _can_access(self, args):
        if source_fingerprint() != self.fingerprint or self._identity() is None:
            return False
        assert self._crm is not None
        oid = args.get("order_id")
        if not oid:
            return False  # Never pass OR-by-phone broad status requests.
        if args.get("customer_phone") not in (None, self._crm.get("phone")):
            return False
        return any(x.get("order_id") == oid for x in self._crm.get("orders", []))

    def prepare(self, query, *, order_id=None, catalog_sku=None):
        if not boundary_safe(query):
            raise ValueError("INPUT_UNSAFE")
        fields, sources, values = set(), {}, {}
        context_error = None
        status = "no_order_context"
        name_resolution = None
        if catalog_sku is None and order_id is None and self.tools.reference_session is not None:
            # Pinned reference catalog only. Always verify the selected SKU with
            # the real registry tool below; no claim about production adapters.
            import json

            from src.tools.session import ROOT

            raw_catalog = {
                "items": json.loads((ROOT / "catalog/products.json").read_text("utf-8"))["products"]
            }
            if raw_catalog:
                name_resolution = resolve_catalog_subject(query, raw_catalog)
                if name_resolution["status"] == "unique":
                    catalog_sku = name_resolution["sku"]
                    name_resolution["original_query_hash"] = digest(query)
                    name_resolution["catalog_snapshot_hash"] = digest(raw_catalog)
                    query = name_resolution["canonical_query"]
        if catalog_sku is not None and order_id is None:
            raw = self.tools.execute("catalog.search", {"sku": catalog_sku})
            if raw.get("error"):
                context_error = "CONTEXT_TOOL_ERROR"
            elif public_observation("catalog.search", raw, call_date=self.call_date).get("error"):
                context_error = "CONTEXT_SOURCE_INVALID"
            items = raw.get("items", [])
            if len(items) == 1 and (
                items[0].get("sku") == catalog_sku
                or any(v.get("variant_sku") == catalog_sku for v in items[0].get("variants", []))
            ):
                fields.add("sku_refs")
                values["sku_refs"] = [catalog_sku]
                sources["sku_refs"] = {
                    "tool_call_id": uuid4().hex,
                    "tool": "catalog.search",
                    "response_hash": digest(raw),
                    "backend_hash": self.fingerprint,
                    "scope": "catalog_public_not_order_ownership",
                    "kind": self.backend_kind,
                }
                status = "catalog_sku_verified_not_order_ownership"
        if order_id is not None:
            raw = self.tools.execute("order.status", {"order_id": order_id})
            event_id = uuid4().hex
            if raw.get("error"):
                status = "order_context_unavailable"
                if raw["error"] != "order_access_denied" or self._identity_error:
                    context_error = "CONTEXT_TOOL_ERROR"
            else:
                if public_observation("order.status", raw, call_date=self.call_date).get("error"):
                    context_error = "CONTEXT_SOURCE_INVALID"
                matches = [x for x in raw.get("orders", []) if x.get("order_id") == order_id]
                if len(matches) == 1:
                    row = matches[0]
                    status = "authorized_order_source"
                    for field, backend_field in (
                        ("order_created_on", "created_on"),
                        ("received_on", "received_on"),
                    ):
                        if row.get(backend_field):
                            try:
                                values[field] = date.fromisoformat(row[backend_field])
                            except (ValueError, TypeError):
                                context_error = "CONTEXT_SOURCE_INVALID"
                                continue
                            fields.add(field)
                    if isinstance(row.get("sku"), str):
                        values["sku_refs"] = [row["sku"]]
                        fields.add("sku_refs")
                    sources = {
                        f: {
                            "tool_call_id": event_id,
                            "tool": "order.status",
                            "response_hash": digest(raw),
                            "source_ref_hash": digest(order_id),
                            "backend_hash": self.fingerprint,
                            "kind": self.backend_kind,
                        }
                        for f in fields
                    }
                else:
                    status = "order_context_ambiguous"
            self.events.append({"tool_call_id": event_id, "tool": "order.status", "status": status})
        base = {
            "knowledge_schema_version": "knowledge/1.0",
            "request_id": uuid4().hex,
            "query_redacted": query,
            "call_date": self.call_date,
        }
        try:
            request = KnowledgeRequest(**base, **values)
        except ValidationError:
            context_error = "CONTEXT_SOURCE_INVALID"
            request = KnowledgeRequest(**base)
        if context_error:
            fields, sources = set(), {}
            request = KnowledgeRequest(**base)
        if source_fingerprint() != self.fingerprint:
            raise ValueError("TOOL_SOURCE_CHANGED")
        token = issue(self._key, request, fields, sources) if fields else None
        result = self.service.search_attested(request, token)
        if context_error:
            result = result.model_copy(
                update={
                    "decision": "abstain",
                    "reason": "Nguồn dữ kiện hoặc công cụ chưa sẵn sàng.",
                    "safe_evidence": [],
                    "retrieved_chunk_ids": [],
                    "required_tools": ["order.status"] if order_id else ["catalog.search"],
                    "warnings": ["OPERATIONAL_ERROR", context_error],
                }
            )
        if (
            order_id is not None
            and "order_created_on" not in fields
            and "OPERATIONAL_ERROR" not in result.warnings
        ):
            result = result.model_copy(
                update={
                    "decision": "needs_clarification",
                    "reason": (
                        "Chưa có ngày tạo đơn có nguồn và quyền truy cập hợp lệ để chọn chính sách."
                    ),
                    "safe_evidence": [],
                    "retrieved_chunk_ids": [],
                    "required_tools": ["order.status"],
                    "warnings": [*result.warnings, "ORDER_CONTEXT_UNAVAILABLE"],
                }
            )
        return {
            "request": request,
            "result": result,
            "sidecar": {
                "schema_version": "rag-integration/1",
                "request_id": request.request_id,
                "context_status": status,
                "context_error": context_error,
                "name_resolution": name_resolution,
                "verified_fields": sorted(fields),
                "sources": sources,
                "receipt_available": "received_on" in fields,
                "backend_kind": self.backend_kind,
                "backend_hash": self.fingerprint,
                "service_audit": deepcopy(self.service.last_trace),
                "answer_mode": "evidence_only",
                "ttft_ms": None,
                "tools": [],
                "post_tool": {"status": "pending", "facts": [], "missing_claims": []},
                "unavailable_required_tools": [
                    x for x in result.required_tools if not self.tools.available(x)
                ],
                "missing_required_tools": list(result.required_tools),
            },
        }

    def execute(self, prepared, name, args) -> dict[str, Any]:
        if name not in CANONICAL_TOOLS:
            return {"error": "unknown_tool", "tool": "unavailable"}
        result = prepared["result"]
        if result.decision == "abstain" or "OPERATIONAL_ERROR" in result.warnings:
            return {"error": "knowledge_blocks_tool", "tool": name}
        if result.decision == "handoff_required" and name not in result.required_tools:
            return {"error": "knowledge_blocks_tool", "tool": name}
        if name not in READ_TOOLS:
            try:
                approved = self.approve_action(name, args) is True
            except Exception:
                approved = False
            if not approved:
                return {"error": "action_not_authorized", "tool": name}
        if source_fingerprint() != self.fingerprint:
            return {"error": "tool_source_changed", "tool": name}
        # Bind date/identity to the trusted session, never accept planner overrides.
        args = dict(args)
        if args.get("on", self.call_date.isoformat()) != self.call_date.isoformat():
            return {"error": "call_date_mismatch", "tool": name}
        args["on"] = self.call_date.isoformat()
        if name == "pricing.get_quote":
            basket = args.get("basket_skus")
            subjects = (
                [args.get("sku"), *(basket or [])]
                if isinstance(basket, list) or basket is None
                else []
            )
            if (
                not subjects
                or any(not isinstance(s, str) or not re.fullmatch(SKU, s) for s in subjects)
                or type(args.get("qty", 1)) is not int
                or args.get("qty", 1) < 1
            ):
                # This context is exported in the local sidecar. Never copy
                # unvalidated caller text/PII into it even if a backend ignores
                # an unknown other SKU while returning a successful unit price.
                return {"error": "invalid_args", "tool": name}
        if name == "pricing.get_quote" and (args.get("customer_phone") or args.get("address")):
            if (
                self._identity() is None
                or self._crm is None
                or args.get("customer_phone") != self._crm.get("phone")
            ):
                return {"error": "customer_context_not_authorized", "tool": name}
        raw = self.tools.execute(name, args)
        prepared.setdefault("_local_calls", []).append(
            {"name": name, "args": deepcopy(args), "result": deepcopy(raw)}
        )
        safe = public_observation(name, raw, call_date=self.call_date)
        receipt = {
            "request_id": prepared["request"].request_id,
            "backend_hash": self.fingerprint,
            "tool_call_id": uuid4().hex,
            "tool": name,
            "status": "error" if raw.get("error") or safe.get("error") else "ok",
            "response_hash": digest(raw),
            "model_observation": safe,
            "subject_sku": safe.get("sku") if safe.get("sku") == args.get("sku") else None,
            "call_date": self.call_date.isoformat(),
        }
        if name == "pricing.get_quote" and receipt["status"] == "ok":
            receipt["quote_context"] = quote_context(args, self.call_date)
        prepared["sidecar"]["tools"].append(receipt)
        done = {x["tool"] for x in prepared["sidecar"]["tools"] if x["status"] == "ok"}
        prepared["sidecar"]["missing_required_tools"] = [
            x for x in result.required_tools if x not in done
        ]
        self.reconcile_tools(prepared)
        return safe

    def quote_basket(self, prepared, lines):
        """Read-only typed host seam, not a planner or a confirmed checkout.

        Supports one/two distinct explicit SKUs with qty=1. More complex baskets
        need a backend basket quote rather than extrapolating unit-tool formulas.
        Every invocation uses fresh calls; no response cache or caller provenance.
        """
        summary = {
            "status": "incomplete",
            "unit_quote_sum_vnd": None,
            "all_query_claims_proven": False,
            "decision_promoted": False,
        }
        prepared["sidecar"]["basket_quote"] = summary
        try:
            lines = basket_lines(prepared["request"].query_redacted, lines)
        except ValueError as exc:
            summary["error"] = str(exc)
            return summary
        for line in lines:
            catalog = self.execute(prepared, "catalog.search", {"sku": line["sku"]})
            items = catalog.get("items", [])
            if (
                catalog.get("error")
                or len(items) != 1
                or not (
                    items[0].get("sku") == line["sku"]
                    or any(
                        v.get("variant_sku") == line["sku"] for v in items[0].get("variants", [])
                    )
                )
            ):
                summary["error"] = "BASKET_CATALOG_UNVERIFIED"
                return summary
        receipts = []
        for line in lines:
            quote = self.execute(
                prepared,
                "pricing.get_quote",
                {
                    **line,
                    "basket_skus": [x["sku"] for x in lines if x != line],
                },
            )
            if quote.get("error"):
                summary["error"] = "BASKET_TOOL_ERROR"
                return summary
            receipts.append(prepared["sidecar"]["tools"][-1])
        summary = reconcile_basket(
            lines,
            receipts,
            request_id=prepared["request"].request_id,
            call_date=self.call_date,
            backend_hash=self.fingerprint,
        )
        prepared["sidecar"]["basket_quote"] = summary
        return summary

    def reconcile_tools(self, prepared):
        """Expose bound tool facts, never promote service decision or order eligibility."""
        import re

        request = prepared["request"]
        claims = commerce_claims(request.query_redacted)
        skus = set(
            re.findall(
                r"(?<![\w-])SKU-[A-Z0-9]+(?:-[A-Z0-9]+)*(?![\w-])", request.query_redacted.upper()
            )
        )
        if (
            not skus
            and (prepared["sidecar"].get("name_resolution") or {}).get("status") == "unique"
        ):
            skus = set(request.sku_refs)
        facts, missing = [], []
        for claim in claims:
            tool, field = (
                ("inventory.check", "in_stock")
                if claim == "stock"
                else ("pricing.get_quote", "final_price_vnd")
            )
            matches = [
                r
                for r in prepared["sidecar"]["tools"]
                if r["tool"] == tool
                and r["status"] == "ok"
                and r["call_date"] == request.call_date.isoformat()
                and len(skus) == 1
                and r["subject_sku"] in skus
                and r["model_observation"].get("sku") == r["subject_sku"]
                and field in r["model_observation"]
                and (
                    claim != "price"
                    or (
                        r.get("quote_context", {}).get("qty") == 1
                        and r.get("quote_context", {}).get("basket_skus") == []
                    )
                )
            ]
            if len(matches) != 1:
                missing.append(claim)
                continue
            r = matches[0]
            facts.append(
                {
                    "claim": claim,
                    "sku": r["subject_sku"],
                    "field": field,
                    "value": r["model_observation"][field],
                    "tool_call_id": r["tool_call_id"],
                    "response_hash": r["response_hash"],
                }
            )
        prepared["sidecar"]["post_tool"] = {
            "status": "bound_commerce_facts" if claims and not missing else "incomplete",
            "facts": facts,
            "missing_claims": missing,
            "all_query_claims_proven": False,
            "decision_promoted": False,
        }

    def safe_memory(self, memory):
        # Closed scalar slots only. Raw names/free-form summaries remain local.
        safe = {}
        import math

        for key in ("budget_vnd", "room_area_m2"):
            value = memory.get(key)
            if type(value) in (int, float) and math.isfinite(value) and value > 0:
                safe[key] = value
        if type(memory.get("has_children")) is bool:
            safe["has_children"] = memory["has_children"]
        return safe


def export_knowledge_turn(output):
    """Safe integration artifact; canonical raw receipts remain local for BTC aliases.

    Never serialize output wholesale: it can contain identity-bearing tool args,
    unprojected tool results and local perception. This is not a BTC TraceLog.
    """
    prepared = output["prepared"]
    return {
        "request": prepared["request"].model_dump(mode="json"),
        "result": prepared["result"].model_dump(mode="json"),
        "model_view": prepared["result"].model_view(),
        "sidecar": deepcopy(prepared["sidecar"]),
        "observations": deepcopy(output["observations"]),
        "answer": deepcopy(output["answer"]),
    }
