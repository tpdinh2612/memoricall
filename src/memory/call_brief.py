"""MEM-004 local CallBrief generation with bounded reads and current business checks."""

from datetime import UTC, datetime
from queue import Empty, Queue
from threading import BoundedSemaphore, Thread
from time import perf_counter
from typing import Protocol

from src.contracts.btc import BTCMockTools, validate_btc
from src.contracts.context import ContextRead
from src.memory.freshness import FreshnessConfig, fresh_facts
from src.memory.identity import normalize_phone
from src.memory.privacy import redact
from src.memory.repository import MemoryRepository, validated

_READ_SLOTS = BoundedSemaphore(4)


class BusinessReader(Protocol):
    def execute(self, name: str, args: dict, *, call_date) -> dict: ...


class CallBriefService:
    def __init__(
        self,
        repository: MemoryRepository,
        business: BusinessReader | None = None,
        freshness: FreshnessConfig | None = None,
        timeout_s: float = 4.5,
    ):
        if not 0 < timeout_s <= 5:
            raise ValueError("BRIEF_TIMEOUT_RANGE")
        self.repository = repository
        self.business = business or BTCMockTools()
        self.freshness = validated(freshness or FreshnessConfig())
        self.timeout_s = timeout_s

    def build_call_brief(
        self,
        request: ContextRead,
        *,
        request_started_at: float | None = None,
        qty: int = 1,
        basket_skus: list[str] | None = None,
    ) -> dict:
        request = validated(request)
        if type(qty) is not int or qty < 1:
            raise ValueError("QUOTE_QUANTITY")
        start = perf_counter() if request_started_at is None else request_started_at
        if start > perf_counter():
            raise ValueError("INVALID_RECOGNITION_CLOCK")
        deadline = start + self.timeout_s
        result: Queue = Queue(maxsize=1)
        brief = self._minimal(request)
        if _READ_SLOTS.acquire(blocking=False):

            def work():
                try:
                    result.put(self._build(request, deadline, qty, basket_skus or []))
                except Exception:
                    # No traceback/tool payload/DSN escapes into the agent packet.
                    result.put(None)
                finally:
                    _READ_SLOTS.release()

            Thread(target=work, daemon=True, name="call-brief-read").start()
            try:
                value = result.get(timeout=max(0, deadline - perf_counter()))
                if value is not None:
                    brief = value
                else:
                    brief["stale_warnings"].append("memory_unavailable:confirm_current_need")
            except Empty:
                brief["stale_warnings"].append("brief_timeout:confirm_current_need")
        else:
            brief["stale_warnings"].append("brief_busy:confirm_current_need")
        brief["generated_at"] = datetime.now(UTC).isoformat()
        brief["latency_ms"] = round((perf_counter() - start) * 1000)
        validate_btc("call_brief", brief)
        brief["latency_ms"] = round((perf_counter() - start) * 1000)
        return brief

    @staticmethod
    def model_view(brief: dict) -> dict:
        validate_btc("call_brief", brief)
        return redact(brief)

    @staticmethod
    def _minimal(request: ContextRead) -> dict:
        try:
            phone = normalize_phone(request.identity.phone) if request.identity.phone else ""
        except ValueError:
            phone = ""
        return {
            "customer_phone": phone,
            "customer_name": None,
            "honorific": None,
            "is_returning": False,
            "n_previous_sessions": 0,
            "last_session": None,
            "profile_facts": {},
            "products_advised": [],
            "orders": [],
            "open_blockers": [],
            "must_not_ask": [],
            "stale_warnings": [],
            "precomputed_parts": [],
            "suggested_opening": "Mình xác nhận nhu cầu hiện tại để tiếp tục tư vấn nhé.",
            "generated_at": datetime.now(UTC).isoformat(),
            "latency_ms": 0,
        }

    def _build(self, request: ContextRead, deadline: float, qty: int, basket: list[str]) -> dict:
        packet = self.repository.read_context(request)
        brief = self._minimal(request)
        if packet.identity_status != "resolved":
            brief["stale_warnings"].append("identity_unresolved:no_customer_history")
            return brief
        if request.identity.namespace.config == "baseline_no_memory":
            brief["stale_warnings"].append("baseline:cross_session_memory_disabled")
            return brief
        metadata = self.repository.brief_metadata(request)
        brief["customer_phone"] = metadata["phone"]
        brief["n_previous_sessions"] = metadata["count"]
        brief["is_returning"] = metadata["count"] > 0
        scopes = {"customer", f"need:{packet.working.need_id}"}
        facts = [f for f in packet.profile.facts if f.scope_id in scopes] if packet.profile else []
        current, warnings = fresh_facts(facts, request.as_of, self.freshness)
        brief["stale_warnings"].extend(warnings)
        current = [
            f
            for f in current
            if f.subject == "self" or (f.subject == "household" and f.key == "has_children")
        ]
        brief["profile_facts"] = {
            f.key: {
                "value": f.value,
                "scope_id": f.scope_id,
                "subject": f.subject,
                "source": f.source.model_dump(mode="json"),
                "observed_at": f.observed_at.isoformat(),
            }
            for f in current
        }
        brief["must_not_ask"] = sorted({f.key for f in current})
        brief["open_blockers"] = [str(f.value) for f in current if f.key == "blocker"]
        episodes = [
            e for e in packet.episodes if e.need_id is None or e.need_id == packet.working.need_id
        ]
        if episodes:
            latest = episodes[0]
            # Raw seed summaries can contain addresses; only a safe outcome template is used.
            brief["last_session"] = {
                "session_id": latest.session_id,
                "date": latest.call_date.isoformat(),
                "channel": metadata["channels"].get(latest.session_id, "other"),
                "summary": "Phiên trước đã kết thúc; kết quả: " + (latest.outcome or "khac"),
                "outcome": latest.outcome or "khac",
            }
            for episode in episodes:
                age = (request.as_of.date() - episode.call_date).days
                if age >= self.freshness.history_warning_days:
                    brief["stale_warnings"].append(
                        "old_history:" + episode.session_id + ":confirm_current_need"
                    )
            for episode in episodes:
                if (
                    request.as_of.date() - episode.call_date
                ).days < self.freshness.history_warning_days:
                    brief["open_blockers"].extend(episode.open_items)
        if brief["is_returning"]:
            details = []
            values = {f.key: f.value for f in current}
            if "room_area_m2" in values:
                details.append(f"phòng {values['room_area_m2']} m²")
            if "budget_vnd" in values:
                details.append(f"ngân sách {int(values['budget_vnd']):,} đồng")
            brief["suggested_opening"] = (
                "Mình tiếp tục nhu cầu " + ", ".join(details) + " như đã trao đổi nhé."
                if details
                else "Mình đã trao đổi trước đây; em xác nhận nhu cầu hiện tại của mình nhé."
            )
        products = {}
        for episode in episodes:
            for advice in reversed(episode.advice):
                products.setdefault(advice.sku, advice)
        if len(products) > 8:
            brief["stale_warnings"].append("products_truncated:latest_8")
        region_address = {"bac": "Hà Nội", "trung": "Đà Nẵng", "nam": "HCM"}.get(metadata["region"])
        if not metadata["phone_unique"]:
            brief["stale_warnings"].append("shared_phone:customer_pricing_and_orders_unverified")
        for sku, advice in list(products.items())[:8]:
            item = {
                "sku": sku,
                "quoted_on": advice.quoted_on.isoformat(),
                "promo_code": advice.promo_code,
                "promo_still_active": None,
            }
            if advice.price_quoted_vnd is not None:
                item["price_quoted_vnd"] = advice.price_quoted_vnd
            for name in ("pricing.get_quote", "inventory.check"):
                if name == "pricing.get_quote" and not metadata["phone_unique"]:
                    continue
                if perf_counter() >= deadline:
                    raise TimeoutError()
                args = {"sku": sku}
                if name == "pricing.get_quote":
                    args.update(
                        qty=qty,
                        customer_phone=metadata["phone"],
                        address=region_address,
                        basket_skus=basket,
                    )
                try:
                    value: dict = self.business.execute(name, args, call_date=request.as_of.date())
                except Exception:
                    value = {"error": "unavailable"}
                if "error" in value:
                    brief["stale_warnings"].append(f"{sku}:{name}:unverified")
                    continue
                if name == "pricing.get_quote":
                    item["current_quote"] = {
                        "final_price_vnd": value["final_price_vnd"],
                        "on": request.as_of.date().isoformat(),
                        "qty": qty,
                        "basket_skus": basket,
                        "region": metadata["region"],
                        "address_basis": "CRM region only",
                        "applied_promos": [
                            p["promo_code"] for p in value.get("applied_promos", [])
                        ],
                    }
                    code = advice.promo_code
                    applied = item["current_quote"]["applied_promos"]
                    invalid = value.get("expired_promos", []) + [
                        p["promo_code"] for p in value.get("ineligible_promos", [])
                    ]
                    if code:
                        item["promo_still_active"] = (
                            True if code in applied else False if code in invalid else None
                        )
                        if item["promo_still_active"] is not True:
                            brief["stale_warnings"].append(f"{sku}:historical_promo_not_confirmed")
                    if (
                        advice.price_quoted_vnd is not None
                        and advice.price_quoted_vnd != value["final_price_vnd"]
                    ):
                        brief["stale_warnings"].append(f"{sku}:price_changed")
                else:
                    item["in_stock"] = value.get("in_stock", False)
                    item["inventory_checked_on"] = request.as_of.date().isoformat()
                    if not item["in_stock"]:
                        brief["stale_warnings"].append(f"{sku}:out_of_stock")
            brief["products_advised"].append(item)
        if perf_counter() >= deadline:
            raise TimeoutError()
        try:
            if not metadata["phone_unique"]:
                return brief
            orders = self.business.execute(
                "order.status",
                {"customer_phone": metadata["phone"]},
                call_date=request.as_of.date(),
            )
            brief["orders"] = [
                {
                    "order_id": o["order_id"],
                    "variant_sku": o.get("variant_sku", o.get("sku", "")),
                    "status": o.get("status", "unknown"),
                }
                for o in orders.get("orders", [])
            ]
        except Exception:
            brief["stale_warnings"].append("orders:unverified")
        brief["open_blockers"] = list(dict.fromkeys(brief["open_blockers"]))
        brief["stale_warnings"] = list(dict.fromkeys(brief["stale_warnings"]))
        return brief
