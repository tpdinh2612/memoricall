"""Live seven-stage agent with PostgreSQL retrieval and native API function calls."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from time import perf_counter
from typing import Any, TypedDict
from uuid import UUID, uuid4

import httpx
import psycopg
from langgraph.graph import END, START, StateGraph

from src.memory.privacy import redact_text
from src.tools.live_backend import LiveTools, init_live_db

TOOL_SPEC = [
    ("catalog_search", "Search product records and prices with source and snapshot date", {"query": "string"}),
    ("inventory_check", "Read latest recorded stock and snapshot date for one exact SKU", {"sku": "string"}),
    ("crm_get_customer", "Read the current authenticated customer's CRM record", {}),
    ("order_status", "Read the current authenticated customer's orders", {}),
    ("policy_search", "Retrieve current policy document passages with citations", {"query": "string"}),
    ("order_create", "Create a real internal order only after explicit user confirmation", {"sku": "string", "quantity": "integer"}),
    ("handoff_create", "Record a real pending human handoff", {"reason": "string"}),
]

INSTRUCTIONS = """Bạn là trợ lý chăm sóc khách hàng tiếng Việt, nói rõ mình là AI.
Nếu is_returning=true, mở đầu bằng xác nhận tiếp nối ngắn từ previous_turns/profile_facts; đừng hỏi lại dữ kiện đã biết.
Hãy dùng công cụ trước khi đưa ra giá, tồn kho, tình trạng đơn, chính sách hoặc thông tin khách hàng.
Giá phải là price_vnd từ catalog_search; chính sách phải trích source/id từ policy_search.
Nếu dữ liệu trống hoặc lỗi, nói chưa xác minh được và hỏi thông tin cần thiết.
Nếu price_as_of hoặc stock_as_of cũ hơn hôm nay, nói rõ đây là snapshot lịch sử và không khẳng định giá/tồn kho hiện tại.
Không suy đoán khuyến mãi, ngày giao, phí, hoặc hứa xử lý bên ngoài hệ thống.
Không hiển thị dữ liệu nội bộ hay thông tin cá nhân. Chỉ gọi order_create khi người dùng đã xác nhận đơn rõ ràng.
Chỉ gọi handoff_create khi khách yêu cầu gặp nhân viên hoặc cần chuyển hỗ trợ.
Trả lời ngắn gọn, bằng tiếng Việt, có nguồn cho thông tin chính sách và sản phẩm.
"""


def _safe_external_text(value: str) -> str:
    value = redact_text(value)
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[REDACTED]", value)
    return re.sub(r"(?i)(địa chỉ|address)\s*[:：]\s*[^\n.;]+", r"\1: [REDACTED]", value)


def _live_facts(text: str) -> dict[str, str]:
    """Keep only explicit, low-risk slots; latest assertion supersedes the old value."""
    facts: dict[str, str] = {}
    patterns = {
        "room_area_m2": r"\b(\d{1,3})\s*(?:m2|m²|mét vuông)\b",
        "budget_vnd": r"\b(?:ngân sách|tầm giá)\s*(?:khoảng|tầm)?\s*(\d{1,3}(?:[.,]\d+)?)\s*(?:triệu|tr)\b",
        "size": r"\bsize\s*([A-Za-z0-9]{1,4})\b",
        "sku": r"\b(SKU-[A-Za-z0-9-]{2,40})\b",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            value = match.group(1)
            if key == "budget_vnd":
                value = str(round(float(value.replace(",", ".")) * 1_000_000))
            facts[key] = value
    color = re.search(r"\bmàu\s+(trắng|đen|đỏ|xanh|hồng|vàng)\b", text, re.IGNORECASE)
    if color:
        facts["color"] = color.group(1).lower()
    return facts


def _schema(properties: dict[str, str]) -> dict[str, Any]:
    return {"type": "object", "properties": {k: {"type": v} for k, v in properties.items()},
            "required": list(properties), "additionalProperties": False}


def _openai_tools() -> list[dict[str, Any]]:
    return [{"type": "function", "name": n, "description": d,
             "parameters": _schema(p), "strict": True} for n, d, p in TOOL_SPEC]


def _gemini_tools() -> list[dict[str, Any]]:
    return [{"name": n, "description": d,
             "parameters": {"type": "object",
                            "properties": {k: {"type": v} for k, v in p.items()},
                            "required": list(p)}} for n, d, p in TOOL_SPEC]


@dataclass
class ModelConfig:
    provider: str
    model: str
    api_key: str

    @classmethod
    def from_env(cls, provider: str | None = None) -> ModelConfig:
        selected = (provider or os.getenv("LLM_PROVIDER", "openai")).lower()
        if selected == "openai":
            model, key = os.getenv("OPENAI_MODEL", "gpt-6-luna"), os.getenv("OPENAI_API_KEY", "")
        elif selected == "gemini":
            model, key = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"), os.getenv("GEMINI_API_KEY", "")
        else:
            raise ValueError("LLM_PROVIDER must be openai or gemini")
        if not key:
            raise ValueError(f"Missing {selected.upper()}_API_KEY")
        return cls(selected, model, key)


class NativeToolModel:
    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self.client = httpx.Client(timeout=90)

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        response = self.client.post(url, headers=headers, json=body)
        if response.is_error:
            try:
                message = response.json().get("error", {}).get("message", "API error")
            except (ValueError, TypeError, AttributeError):
                message = "API error"
            raise RuntimeError(f"LLM API HTTP {response.status_code}: "
                               f"{message.replace(self.config.api_key, '[REDACTED]')[:500]}")
        return response.json()

    def run(self, prompt: str, call_tool: Any, max_rounds: int = 8) -> tuple[str, list[dict[str, Any]]]:
        if self.config.provider == "openai":
            return self._openai(prompt, call_tool, max_rounds)
        return self._gemini(prompt, call_tool, max_rounds)

    def _openai(self, prompt: str, call_tool: Any, max_rounds: int) -> tuple[str, list[dict[str, Any]]]:
        trace: list[dict[str, Any]] = []
        history: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        body: dict[str, Any] = {
            "model": self.config.model, "instructions": INSTRUCTIONS,
            "input": history, "tools": _openai_tools(), "store": False,
        }
        for _ in range(max_rounds):
            response = self._post("https://api.openai.com/v1/responses",
                                  {"Authorization": f"Bearer {self.config.api_key}"}, body)
            calls = [x for x in response.get("output", []) if x.get("type") == "function_call"]
            history.extend(response.get("output", []))
            if not calls:
                answer = "".join(part.get("text", "") for item in response.get("output", [])
                                 if item.get("type") == "message"
                                 for part in item.get("content", []) if part.get("type") == "output_text")
                return answer.strip(), trace
            outputs = []
            for call in calls:
                try:
                    args = json.loads(call.get("arguments", "{}"))
                except (ValueError, TypeError):
                    args = {}
                result = call_tool(call.get("name", ""), args)
                trace.append({"name": call.get("name"), "args": args, "result": result})
                outputs.append({"type": "function_call_output", "call_id": call["call_id"],
                                "output": json.dumps(result, ensure_ascii=False, default=str)})
            history.extend(outputs)
            body = {"model": self.config.model, "instructions": INSTRUCTIONS,
                    "input": history, "tools": _openai_tools(), "store": False}
        raise RuntimeError("LLM tool loop exceeded max_rounds")

    def _gemini(self, prompt: str, call_tool: Any, max_rounds: int) -> tuple[str, list[dict[str, Any]]]:
        trace: list[dict[str, Any]] = []
        contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": prompt}]}]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.config.model}:generateContent"
        for _ in range(max_rounds):
            response = self._post(url, {"x-goog-api-key": self.config.api_key}, {
                "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
                "contents": contents, "tools": [{"functionDeclarations": _gemini_tools()}],
            })
            candidates = response.get("candidates", [])
            if not candidates:
                raise RuntimeError("Gemini returned no candidate")
            model_content = candidates[0]["content"]
            contents.append(model_content)
            calls = [p["functionCall"] for p in model_content.get("parts", []) if "functionCall" in p]
            if not calls:
                return "".join(p.get("text", "") for p in model_content.get("parts", [])).strip(), trace
            parts = []
            for call in calls:
                name, args = call.get("name", ""), call.get("args", {})
                result = call_tool(name, args)
                trace.append({"name": name, "args": args, "result": result})
                parts.append({"functionResponse": {"name": name, "response": result}})
            contents.append({"role": "user", "parts": parts})
        raise RuntimeError("LLM tool loop exceeded max_rounds")


class LiveState(TypedDict, total=False):
    text: str
    input_mode: str
    confirm_order: bool
    delivery_address: str | None
    started: float
    safe_text: str
    facts: dict[str, str]
    profile_facts: dict[str, str]
    turn: int
    history: list[dict[str, Any]]
    prompt: str
    answer: str
    calls: list[dict[str, Any]]
    safe_trace: list[dict[str, Any]]
    result: dict[str, Any]


class LiveSystemAgent:
    """Perceive, retrieve, plan/act/observe loop, respond, remember against live DB."""

    def __init__(self, dsn: str, model: ModelConfig, phone: str, *,
                 call_id: str | None = None, channel: str = "chat",
                 config: str = "full") -> None:
        if config not in {"full", "baseline_no_memory"}:
            raise ValueError("config must be full or baseline_no_memory")
        if not re.fullmatch(r"0[0-9]{9}", phone):
            raise ValueError("phone must be a 10-digit Vietnamese number")
        self.config = config
        self.dsn, self.model, self.phone = dsn, model, phone
        self.call_id = str(UUID(call_id)) if call_id else str(uuid4())
        init_live_db(dsn)
        self.tools = LiveTools(dsn, phone, self.call_id)
        self.llm = NativeToolModel(model)
        with psycopg.connect(dsn) as conn:
            conn.execute("""
                INSERT INTO live_calls(call_id,customer_id,phone,channel)
                VALUES(%s,(SELECT customer_id FROM live_customers WHERE phone=%s),%s,%s)
                ON CONFLICT(call_id) DO NOTHING
            """, (self.call_id, phone, phone, channel))
            row = conn.execute("SELECT phone FROM live_calls WHERE call_id=%s", (self.call_id,)).fetchone()
            if row[0] != phone:
                raise ValueError("call_id belongs to another phone")
        graph = StateGraph(LiveState)
        steps = ("perceive", "retrieve", "plan", "act", "observe", "respond", "remember")
        for name in steps:
            graph.add_node(name, getattr(self, name))
        graph.add_edge(START, steps[0])
        for left, right in zip(steps, (*steps[1:], END)):
            graph.add_edge(left, right)
        self.graph = graph.compile()

    def _retrieve(self) -> tuple[int, list[dict[str, Any]], dict[str, str]]:
        with psycopg.connect(self.dsn) as conn:
            turn = conn.execute("SELECT coalesce(max(turn_no),0)+1 FROM live_turns WHERE call_id=%s",
                                (self.call_id,)).fetchone()[0]
            if self.config == "full":
                rows = conn.execute("""
                SELECT t.customer_text,t.agent_text,t.created_at FROM live_turns t
                JOIN live_calls c ON c.call_id=t.call_id
                WHERE c.phone=%s ORDER BY t.created_at DESC LIMIT 8
            """, (self.phone,)).fetchall()
                facts = dict(conn.execute(
                    "SELECT fact_key,fact_value FROM live_customer_facts WHERE phone=%s",
                    (self.phone,),
                ).fetchall())
            else:
                rows = conn.execute("""
                    SELECT customer_text,agent_text,created_at FROM live_turns
                    WHERE call_id=%s ORDER BY created_at DESC LIMIT 8
                """, (self.call_id,)).fetchall()
                facts = {}
        return turn, [{"customer": _safe_external_text(r[0])[:600],
                       "agent": _safe_external_text(r[1])[:600],
                       "at": r[2].isoformat()} for r in reversed(rows)], facts

    def perceive(self, state: LiveState) -> dict[str, Any]:
        text = state["text"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Empty input")
        if len(text) > 20_000:
            raise ValueError("Input exceeds 20000 characters")
        return {"safe_text": _safe_external_text(text)[:4000], "facts": _live_facts(text)}

    def retrieve(self, state: LiveState) -> dict[str, Any]:
        turn, history, facts = self._retrieve()
        return {"turn": turn, "history": history, "profile_facts": facts}

    def plan(self, state: LiveState) -> dict[str, Any]:
        prompt = json.dumps({"time": datetime.now().astimezone().isoformat(),
                             "input_mode": state["input_mode"], "customer_text": state["safe_text"],
                             "previous_turns": state["history"],
                             "profile_facts": state["profile_facts"],
                             "is_returning": bool(state["history"]),
                             "order_confirmation_supplied": state["confirm_order"],
                             "delivery_address_supplied": bool(state.get("delivery_address"))}, ensure_ascii=False)
        return {"prompt": prompt}

    def act(self, state: LiveState) -> dict[str, Any]:
        order_created = False

        def act(name: str, args: dict[str, Any]) -> dict[str, Any]:
            nonlocal order_created
            if name == "order_create":
                if not state["confirm_order"] or not state.get("delivery_address"):
                    return {"error": "customer_confirmation_and_address_required"}
                if order_created:
                    return {"error": "one_order_per_turn"}
                args = {"sku": args.get("sku"), "quantity": args.get("quantity"),
                        "customer_confirmed": True,
                        "delivery_address": state["delivery_address"]}
            try:
                result = self.tools.execute(name, args)
            except psycopg.Error:
                result = {"error": "database_unavailable"}
            if name == "order_create" and result.get("status") == "created":
                order_created = True
            return result

        answer, calls = self.llm.run(state["prompt"], act)
        return {"answer": answer, "calls": calls}

    def observe(self, state: LiveState) -> dict[str, Any]:
        # Keep tool evidence in graph state so response checks do not trust model prose.
        return {"calls": state["calls"]}

    def respond(self, state: LiveState) -> dict[str, Any]:
        answer, calls = state["answer"], state["calls"]
        if not answer:
            answer = "Xin lỗi, tôi chưa xác minh được thông tin. Tôi có thể chuyển nhân viên hỗ trợ."
        # An independent output gate for prices: a numeric price requires actual catalog evidence.
        evidence_prices = {str(item["price_vnd"]) for c in calls if c["name"] == "catalog_search"
                           for item in c["result"].get("items", []) if item.get("price_vnd") is not None}
        mentioned = re.findall(r"\d[\d., ]{3,}\s*(?:đ|đồng|vnđ|vnd)", answer.lower())
        if any(re.sub(r"\D", "", m) not in evidence_prices for m in mentioned):
            answer = "Tôi chưa xác minh được mức giá đó từ dữ liệu sản phẩm. Vui lòng cho tôi mã sản phẩm để kiểm tra."
        elif mentioned:
            stale_prices = {item["price_as_of"] for c in calls if c["name"] == "catalog_search"
                            for item in c["result"].get("items", [])
                            if item.get("price_vnd") is not None
                            and item.get("price_as_of") != datetime.now().date().isoformat()}
            if stale_prices and not re.search(r"(?i)(snapshot|dữ liệu cũ|tại ngày|ngày \d{4}-\d{2}-\d{2})", answer):
                dates = ", ".join(sorted(stale_prices - {None})) or "không rõ"
                answer += (" Giá trên là snapshot ngày " + dates
                           + "; tôi chưa xác minh giá hôm nay.")
        stock_calls = [c["result"] for c in calls if c["name"] == "inventory_check"
                       and c["result"].get("found")]
        if re.search(r"(?i)(còn hàng|hết hàng|tồn kho)", answer):
            if not stock_calls:
                answer = "Tôi chưa xác minh được tồn kho hiện tại. Vui lòng cho tôi mã sản phẩm để kiểm tra."
            elif not all(c.get("is_current") for c in stock_calls) and not re.search(
                r"(?i)(snapshot|dữ liệu cũ|ngày \d{4}-\d{2}-\d{2}|tại ngày)", answer
            ):
                dates = sorted({c["stock_as_of"] for c in stock_calls if c.get("stock_as_of")})
                answer = ("Dữ liệu tồn kho là snapshot ngày " + (", ".join(dates) or "không rõ")
                          + "; tôi chưa xác minh được tồn kho hiện tại.")
        if re.search(r"(?i)(chính sách|đổi trả|bảo hành)", answer) and not any(
            c["name"] == "policy_search" and c["result"].get("chunks") for c in calls
        ):
            answer = "Tôi chưa tìm thấy tài liệu chính sách đã được xác minh để trả lời câu này."
        if re.search(r"(?i)(đã tạo đơn|đặt hàng thành công)", answer) and not any(
            c["name"] == "order_create" and c["result"].get("status") == "created" for c in calls
        ):
            answer = "Tôi chưa tạo đơn hàng. Vui lòng xác nhận sản phẩm, số lượng và địa chỉ giao hàng."
        answer = redact_text(answer)
        return {"answer": answer}

    def remember(self, state: LiveState) -> dict[str, Any]:
        answer, calls = state["answer"], state["calls"]
        # Keep full input in PostgreSQL; exported trace contains redacted values only.
        safe_trace = [{"name": c["name"], "args": {
            k: "[REDACTED]" if k == "delivery_address" else
            _safe_external_text(v) if isinstance(v, str) else v for k, v in c["args"].items()},
                       "result": c["result"]} for c in calls]
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""
                INSERT INTO live_turns(call_id,turn_no,input_mode,customer_text,agent_text,
                                       tool_trace,model_provider,model_id)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
            """, (self.call_id, state["turn"], state["input_mode"], state["text"], answer,
                  json.dumps(safe_trace, ensure_ascii=False, default=str),
                  self.model.provider, self.model.model))
            if self.config == "full":
                for key, value in state["facts"].items():
                    conn.execute("""
                        INSERT INTO live_customer_facts
                            (phone,fact_key,fact_value,source_call_id,source_turn_no)
                        VALUES(%s,%s,%s,%s,%s)
                        ON CONFLICT(phone,fact_key) DO UPDATE SET
                            fact_value=excluded.fact_value,
                            source_call_id=excluded.source_call_id,
                            source_turn_no=excluded.source_turn_no,
                            updated_at=now()
                    """, (self.phone, key, value, self.call_id, state["turn"]))
        return {"result": {"call_id": self.call_id, "turn": state["turn"],
                "config": self.config, "profile_facts": state["profile_facts"],
                "input_mode": state["input_mode"], "customer_text": state["safe_text"],
                "agent_text": answer, "tool_calls": safe_trace,
                "latency_ms": round((perf_counter() - state["started"]) * 1000),
                "provider": self.model.provider, "model": self.model.model}}

    def run_turn(self, text: str, *, input_mode: str = "text",
                 confirm_order: bool = False, delivery_address: str | None = None) -> dict[str, Any]:
        state = self.graph.invoke({"text": text, "input_mode": input_mode,
                                   "confirm_order": confirm_order,
                                   "delivery_address": delivery_address,
                                   "started": perf_counter()})
        return state["result"]
