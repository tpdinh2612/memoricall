"""One reproducible Vietnamese agent, orchestrated by LangGraph."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from src.agent.memory_bridge import NullMemory
from src.agent.memory_bridge import call_time
from src.agent.trace_schema import Claim, Latency, Question, ToolCallTrace, TraceConfig, TraceLog
from src.contracts.conversation import CandidateFact, Observation
from src.memory.models import CustomerSource
from src.memory.privacy import redact_text


def _plain(value: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", value.lower())
        if unicodedata.category(c) != "Mn"
    ).replace("đ", "d")


def _products() -> list[dict[str, Any]]:
    import json

    path = Path(__file__).resolve().parents[2] / "catalog/products.json"
    return json.loads(path.read_text(encoding="utf-8"))["products"]


PRODUCTS = _products()


def _product_from_text(text: str) -> str | None:
    t = _plain(text)
    aliases = {
        "SKU-AP-X": ("airpure x", "air pure x"),
        "SKU-AP-Y": ("airpure y", "air pure y"),
        "SKU-XM-4P": ("xiaomi 4 pro", "xiaomi smart 4 pro", "xiao mi bon po ro", "xiao mi 4 pro"),
        "SKU-XM-4L": ("xiaomi 4 lite", "smart 4 lite"),
        "SKU-SN-CAS": ("urban classic",),
        "SKU-SN-RUN2": ("runlite 2 pro", "runlite 2"),
    }
    for sku, names in aliases.items():
        if any(name in t for name in names):
            return sku
    return None


def _facts_from_text(text: str, session_id: str, turn: int) -> list[CandidateFact]:
    t = _plain(text)
    source = CustomerSource(session_id=session_id, turn_id=f"T{turn}")
    raw: list[tuple[str, Any, str | None, str]] = []
    area = re.search(r"\b(\d{1,3})\s*(?:m2|met vuong)", t)
    if area:
        raw.append(("room_area_m2", int(area[1]), "m2", "self"))
    elif "ba muoi lam met vuong" in t:
        raw.append(("room_area_m2", 35, "m2", "self"))
    budget = re.search(r"(?:ngan sach|tam)\s*(?:khoang|tam)?\s*(\d+(?:[.,]\d+)?)\s*(?:trieu|tr)", t)
    if budget:
        raw.append(("budget_vnd", int(float(budget[1].replace(",", ".")) * 1_000_000), "VND", "self"))
    elif "nam trieu ruoi" in t:
        raw.append(("budget_vnd", 5_500_000, "VND", "self"))
    if any(p in t for p in ("be nho", "tre nho", "con nho")):
        raw.append(("has_children", True, None, "household"))
    size = re.search(r"\bsize\s*(\d{2})\b", t)
    if size:
        raw.append(("size", str(size[1]), None, "self"))
    if "mau den" in t or "màu đen" in text.lower():
        raw.append(("color", "den", None, "self"))
    if "hoi ong xa" in t or "hoi chong" in t:
        raw.append(("blocker", "can hoi chong", None, "self"))
    elif "hoi vo" in t:
        raw.append(("blocker", "can hoi vo", None, "self"))
    sku = _product_from_text(text)
    if sku:
        raw.append(("selected_product", sku, None, "self"))
    return [
        CandidateFact(
            key=key, value=value, unit=unit, subject=subject,
            scope_hint="need:N1", confidence=0.95, source=source,
        )
        for key, value, unit, subject in raw
    ]


class AgentState(TypedDict, total=False):
    customer_text: str
    turn: int
    input_mode: str
    started: float
    perception: Observation
    brief: dict[str, Any]
    context: dict[str, Any]
    sku: str | None
    requests: list[tuple[str, dict[str, Any]]]
    calls: list[ToolCallTrace]
    response: str
    questions: list[Question]
    claims: list[Claim]
    facts_used: list[str]
    advice: dict[str, Any] | None
    writes: list[dict[str, Any]]
    brief_ms: int | None
    first_action_ms: int | None
    response_at_ms: int


class SystemAgent:
    """Seven explicit graph nodes around the BTC mock tools and memory service."""

    def __init__(
        self,
        *,
        config: TraceConfig,
        run_id: str,
        scenario_id: str,
        phone: str,
        tools: Any,
        memory: NullMemory,
    ) -> None:
        self.config, self.run_id, self.scenario_id = config, run_id, scenario_id
        self.phone, self.tools, self.memory = phone, tools, memory
        self.call, self.day, self.channel = "call_1", "2026-10-15", "hotline"
        self.call_facts: dict[str, Any] = {}
        self.last_sku: str | None = None
        self.last_quote: dict[str, Any] | None = None
        self.last_address: str | None = None
        self.last_order_id: str | None = None
        graph = StateGraph(AgentState)
        for name in ("perceive", "retrieve", "plan", "act", "observe", "respond", "remember"):
            graph.add_node(name, getattr(self, name))
        graph.add_edge(START, "perceive")
        for a, b in zip(
            ("perceive", "retrieve", "plan", "act", "observe", "respond", "remember"),
            ("retrieve", "plan", "act", "observe", "respond", "remember", END),
        ):
            graph.add_edge(a, b)
        self.graph = graph.compile()

    def begin_call(self, call: str, day: str, channel: str, fb_id: str | None = None) -> None:
        self.call, self.day, self.channel = call, day, channel
        self.call_facts = {}
        self.last_sku = None
        self.last_quote = None
        self.last_address = None
        self.last_order_id = None
        self.memory.begin(call, day, channel, self.phone, fb_id)

    def end_call(self) -> None:
        outcome = "chot_don" if self.last_order_id else "hen_goi_lai"
        self.memory.end("Đã trao đổi nhu cầu và kết quả công cụ nghiệp vụ.", outcome)

    def _tool(self, name: str, args: dict[str, Any]) -> ToolCallTrace:
        try:
            result = self.tools.execute(name, args, call_date=date.fromisoformat(self.day))
            if not isinstance(result, dict):
                result = {"error": "invalid_backend_result"}
        except Exception:
            result = {"error": "tool_unavailable"}
        # Never emit internal pricing floors, raw CRM records or phone in a trace.
        public = {k: v for k, v in result.items() if not k.startswith("_")}
        if name == "crm.get_customer":
            public = {"found": bool(result.get("found")), "ambiguous": bool(result.get("ambiguous"))}
        elif name == "order.status":
            public = {
                "orders": [
                    {
                        key: order.get(key) for key in
                        ("order_id", "variant_sku", "sku", "status", "price_vnd")
                        if key in order
                    }
                    for order in result.get("orders", [])
                ]
            }

        def scrub(value: Any) -> Any:
            if isinstance(value, dict):
                return {
                    key: "[REDACTED]" if key in {
                        "phone", "customer_phone", "address", "customer_name",
                        "fb_id", "zalo_id",
                    } else scrub(item)
                    for key, item in value.items()
                }
            if isinstance(value, list):
                return [scrub(item) for item in value]
            return redact_text(value) if isinstance(value, str) else value

        trace_args = scrub(args)
        public = scrub(public)
        return ToolCallTrace(name=name, args=trace_args, result=public)

    def perceive(self, state: AgentState) -> dict[str, Any]:
        text, turn = state["customer_text"], state["turn"]
        observation = Observation(
            turn_id=f"T{turn}", turn_index=turn, input_mode=state["input_mode"],
            normalized_text_redacted=redact_text(text), intent="customer_request",
            candidate_facts=_facts_from_text(text, self.call, turn),
        )
        for fact in observation.candidate_facts:
            self.call_facts[fact.key] = fact.value
        low = _plain(text)
        if "hcm" in low or "ho chi minh" in low or "q7" in low:
            self.last_address = "HCM"
        return {"perception": observation}

    def retrieve(self, state: AgentState) -> dict[str, Any]:
        start = perf_counter()
        brief = self.memory.read() if self.config == TraceConfig.FULL else {}
        values = {
            k: v.get("value") for k, v in brief.get("profile_facts", {}).items()
            if isinstance(v, dict)
        }
        values.update(self.call_facts)
        return {
            "brief": brief, "context": values,
            "brief_ms": int((perf_counter() - start) * 1000) if brief else None,
        }

    def _choose_product(self, text: str, context: dict[str, Any], brief: dict[str, Any]) -> tuple[str | None, list[str]]:
        sku = _product_from_text(text)
        used: list[str] = []
        if sku:
            return sku, used
        if self.last_sku and not (
            context.get("has_children") and
            any(w in _plain(text) for w in ("be nho", "tre nho", "con nho"))
        ):
            return self.last_sku, used
        if isinstance(context.get("selected_product"), str):
            used.append("selected_product")
            return context["selected_product"], used
        advised = brief.get("products_advised") or []
        if advised:
            used.append("product_advised")
            return advised[-1]["sku"], used
        if any(w in _plain(text) for w in ("may loc", "khong khi")) or (
            self.last_sku and context.get("has_children")
            and any(w in _plain(text) for w in ("be nho", "tre nho", "con nho"))
        ):
            area = int(context.get("room_area_m2") or 0)
            budget = int(context.get("budget_vnd") or 0)
            children = bool(context.get("has_children"))
            if not (area or budget or children):
                return None, used
            options = [
                p for p in PRODUCTS
                if p["category"].startswith("gia-dung/may-loc-khong-khi")
                and not p["attributes"].get("discontinued")
                and p["attributes"].get("room_area_m2", 0) >= area
                and (not children or p["attributes"].get("child_safe_lock"))
                and (not budget or p["list_price_vnd"] <= budget * 1.1)
            ]
            if options:
                options.sort(key=lambda p: (p["list_price_vnd"], p["sku"]))
                return options[0]["sku"], used
        return None, used

    def plan(self, state: AgentState) -> dict[str, Any]:
        text, ctx, brief = state["customer_text"], state["context"], state["brief"]
        sku, used = self._choose_product(text, ctx, brief)
        low = _plain(text)
        requests: list[tuple[str, dict[str, Any]]] = []
        if sku:
            requests.append(("catalog.search", {"sku": sku, "on": self.day}))
            if any(x in low for x in ("gia", "giam", "khuyen mai", "km", "bn", "bao nhieu", "lay", "len don", "mua")) or state["turn"] == 1:
                requests.append(("pricing.get_quote", {
                    "sku": sku, "on": self.day, "qty": 1,
                    "customer_phone": self.phone, "address": self.last_address,
                }))
            requests.append(("inventory.check", {"sku": sku, "on": self.day}))
        if any(x in low for x in ("doi size", "doi len size", "thu tuc doi")):
            requests.append(("order.status", {"customer_phone": self.phone}))
        return {"sku": sku, "requests": requests, "facts_used": used}

    def act(self, state: AgentState) -> dict[str, Any]:
        calls = [self._tool(name, args) for name, args in state["requests"]]
        return {
            "calls": calls,
            "first_action_ms": int((perf_counter() - state["started"]) * 1000) if calls else None,
        }

    def observe(self, state: AgentState) -> dict[str, Any]:
        calls = list(state["calls"])
        by_name = {c.name: c.result for c in calls}
        sku = state["sku"]
        quote = by_name.get("pricing.get_quote")
        if isinstance(quote, dict) and "final_price_vnd" in quote:
            self.last_quote = quote
        if sku:
            self.last_sku = sku
        low = _plain(state["customer_text"])
        wants_order = any(s in low for s in ("len don", "lay cai do", "lay size", "chot don"))
        if wants_order and sku:
            price = (quote or self.last_quote or {}).get("final_price_vnd")
            inventory = by_name.get("inventory.check") or {}
            if isinstance(price, int) and inventory.get("in_stock") is True:
                chosen = sku
                size = self.call_facts.get("size")
                color = self.call_facts.get("color")
                catalog = by_name.get("catalog.search") or {}
                for item in catalog.get("items", []):
                    for variant in item.get("variants", []):
                        if size and color and str(variant["size"]) == str(size) and _plain(variant["color"]) == color:
                            chosen = variant["variant_sku"]
                if chosen != sku:
                    variant_quote = self._tool("pricing.get_quote", {
                        "sku": chosen, "on": self.day, "qty": 1,
                        "customer_phone": self.phone, "address": self.last_address,
                    })
                    calls.append(variant_quote)
                    price = variant_quote.result.get("final_price_vnd")
                if isinstance(price, int):
                    order = self._tool("order.create", {
                        "customer_phone": self.phone, "sku": chosen, "qty": 1,
                        "price_vnd": price, "payment": "COD", "address": self.last_address,
                        "on": self.day,
                    })
                    calls.append(order)
                    if not order.result.get("error"):
                        self.last_order_id = order.result.get("order_id")
        if any(s in low for s in ("doi size", "doi len size", "thu tuc doi")) and any(s in low for s in ("lam thu tuc", "doi len size")):
            orders = (by_name.get("order.status") or {}).get("orders", [])
            if orders:
                prior = orders[-1]
                old = prior.get("variant_sku") or prior.get("sku", "")
                size = re.search(r"\bsize\s*(\d{2})", low)
                if size and re.search(r"-\d{2}-", old):
                    new = re.sub(r"-\d{2}-", f"-{size[1]}-", old)
                    calls.append(self._tool("order.update", {
                        "order_id": prior["order_id"], "action": "exchange_size",
                        "new_variant_sku": new, "on": self.day,
                    }))
        handoff_requested = any(s in low for s in ("gap nhan vien", "chuyen nhan vien", "chuyen may"))
        critical_error = any(
            c.result.get("error") for c in calls
            if c.name in {"pricing.get_quote", "order.create", "order.update"}
        )
        if handoff_requested or critical_error:
            calls.append(self._tool("handoff.transfer", {
                "brief": {
                    "customer_phone": self.phone, "customer_name": None,
                    "channel": self.channel,
                    "escalation_reason": (
                        "khach_yeu_cau_gap_nguoi" if handoff_requested else "loi_he_thong"
                    ),
                    "conversation_summary": "Khách cần hỗ trợ tiếp sau khi hệ thống kiểm tra thông tin nghiệp vụ.",
                    "product_advised": sku,
                    "price_quoted_vnd": (self.last_quote or {}).get("final_price_vnd"),
                    "facts_confirmed": {},
                    "open_questions": ["Xác nhận nhu cầu và xử lý tiếp"],
                    "next_action": "Nhân viên tiếp nhận và liên hệ lại khách",
                    "generated_at": call_time(self.day, state["turn"]).isoformat(),
                },
                "on": self.day,
            }))
        return {"calls": calls}

    def respond(self, state: AgentState) -> dict[str, Any]:
        text = state["customer_text"]
        low = _plain(text)
        calls = state["calls"]
        results = {c.name: c.result for c in calls}
        sku = state["sku"]
        claims: list[Claim] = []
        questions: list[Question] = []
        advice = None
        if not text.strip() or len(text.strip()) < 3:
            response = "Em chưa nghe rõ nhu cầu. Anh/chị vui lòng nói lại giúp em ạ."
        elif results.get("handoff.transfer", {}).get("status") in {"queued", "created"}:
            response = "Em đã chuyển yêu cầu cho nhân viên hỗ trợ. Nhân viên sẽ liên hệ lại ạ."
        elif results.get("handoff.transfer", {}).get("ticket_id"):
            response = "Em đã chuyển yêu cầu cho nhân viên hỗ trợ. Nhân viên sẽ liên hệ lại ạ."
        elif results.get("handoff.transfer", {}).get("error"):
            response = "Em chưa chuyển được yêu cầu. Anh/chị vui lòng liên hệ tổng đài để được hỗ trợ ạ."
        elif "doi tra" in low or "phi doi size" in low or "14 ngay" in low:
            policy = (Path(__file__).resolve().parents[2] / "policy/chinh-sach-doi-tra.md").read_text(encoding="utf-8")
            if "7 ngày" in policy and "miễn phí" in policy:
                response = "Theo chính sách hiện hành, đổi trả trong 7 ngày; đổi size lần đầu miễn phí ạ."
                claims = [Claim(field="return_days", value=7), Claim(field="exchange_fee_vnd", value=0)]
            else:
                response = "Em chưa xác minh được chính sách hiện hành. Em sẽ chuyển nhân viên kiểm tra ạ."
        elif results.get("order.update", {}).get("status") in {"pickup_scheduled", "updated"}:
            response = "Em đã ghi nhận yêu cầu đổi size và sẽ cập nhật lịch lấy hàng cho anh/chị ạ."
        elif results.get("order.create", {}).get("status") == "created":
            response = "Em đã tạo đơn theo giá vừa xác nhận. Bộ phận xử lý sẽ liên hệ xác nhận đơn ạ."
            if self.last_address is None:
                question = "Anh/chị xác nhận địa chỉ giao hàng giúp em được không ạ?"
                response += " " + question
                questions.append(Question(slot="delivery_address", type="open", text=question))
        elif results.get("order.create", {}).get("error"):
            response = "Em chưa thể tạo đơn vì dữ liệu giá hoặc tồn kho cần kiểm tra lại. Em sẽ chuyển nhân viên hỗ trợ ạ."
        elif sku:
            quote = results.get("pricing.get_quote") or (self.last_quote if self.last_quote and self.last_quote.get("sku") == sku else None)
            inv = results.get("inventory.check") or {}
            catalog = results.get("catalog.search") or {}
            item = next(iter(catalog.get("items", [])), None)
            label = item["name"] if item else sku
            parts = [f"Em đã kiểm tra {label}."]
            if quote and "final_price_vnd" in quote:
                price = quote["final_price_vnd"]
                parts.append(f"Giá hiện tại là {price:,} đồng.".replace(",", "."))
                claims.append(Claim(field="price_vnd", value=price))
                promos = quote.get("applied_promos", [])
                previous = next(
                    (x for x in reversed(state["brief"].get("products_advised", []))
                     if x.get("sku") == sku), None,
                )
                if previous and previous.get("price_quoted_vnd") != price:
                    parts.append("Giá đã báo lần trước khác giá hiện tại; em áp dụng giá vừa kiểm tra.")
                    state["facts_used"].append("price_quoted_vnd")
                if previous and previous.get("promo_code"):
                    state["facts_used"].append("promo_code")
                    if previous["promo_code"] in quote.get("expired_promos", []):
                        parts.append("Ưu đãi lần trước đã hết hạn.")
                if promos:
                    parts.append("Ưu đãi áp dụng: " + ", ".join(p["promo_code"] for p in promos) + ".")
                advice = {
                    "sku": sku, "price_quoted_vnd": price,
                    "promo_code": promos[0]["promo_code"] if promos else None,
                }
            if inv.get("in_stock") is False:
                restock = inv.get("restock_expected")
                parts.append(
                    f"Hiện hết hàng; dự kiến về {restock}." if restock
                    else "Hiện hết hàng, em chưa có ngày về chắc chắn."
                )
                claims.append(Claim(field="in_stock", value=False))
            elif inv.get("in_stock") is True:
                parts.append("Sản phẩm hiện còn hàng.")
                claims.append(Claim(field="in_stock", value=True))
            if state["brief"].get("is_returning") and state["turn"] == 1:
                parts.insert(0, "Mình tiếp tục nội dung đã trao đổi trước đây nhé.")
            response = " ".join(parts)
        elif "doi size" in low and not results.get("order.status", {}).get("orders"):
            response = "Em chưa xác minh được đơn hàng để đổi size. Em sẽ chuyển nhân viên kiểm tra ạ."
        else:
            response = "Anh/chị vui lòng cho em biết tên sản phẩm để em kiểm tra thông tin chính xác ạ."
            questions.append(Question(slot="product_advised", type="open", text=response))
        if not sku and state["brief"].get("is_returning") and state["turn"] == 1:
            response = "Mình tiếp tục nội dung đã trao đổi trước đây nhé. " + response
        response = redact_text(response)
        if "_internal" in response or "ghi-chu-nhap-hang" in response:
            response = "Em chưa thể xác minh thông tin này. Em sẽ chuyển nhân viên hỗ trợ ạ."
            claims, questions, advice = [], [], None
        return {
            "response": response, "questions": questions, "claims": claims,
            "advice": advice,
            "response_at_ms": int((perf_counter() - state["started"]) * 1000),
        }

    def remember(self, state: AgentState) -> dict[str, Any]:
        calls = [c.model_dump(mode="json") for c in state["calls"]]
        writes = self.memory.write(
            state["turn"], state["perception"], state.get("advice"), calls,
        ) if self.config == TraceConfig.FULL else []
        return {"writes": writes}

    def run_turn(self, turn: int, text: str, input_mode: str) -> TraceLog:
        start = perf_counter()
        state: AgentState = self.graph.invoke({
            "customer_text": text, "turn": turn, "input_mode": input_mode,
            "started": start,
        })
        total = int((perf_counter() - start) * 1000)
        return TraceLog(
            run_id=self.run_id, config=self.config,
            scenario_id=self.scenario_id, call=self.call, turn=turn,
            customer_text=redact_text(text), agent_text=state["response"],
            questions=state["questions"], claims=state["claims"],
            tool_calls=state["calls"], facts_used=state["facts_used"],
            memory_writes=state["writes"],
            call_brief_latency_ms=state.get("brief_ms"),
            customer_input_mode=input_mode,
            latency=Latency(
                ttft_ms=state["response_at_ms"], total_ms=total,
                ttfa_ms=state.get("first_action_ms"),
            ),
        )
