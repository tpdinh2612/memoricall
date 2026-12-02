"""Live seven-stage agent with PostgreSQL retrieval and native API function calls."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from time import perf_counter
from typing import Any, TypedDict
from uuid import UUID, uuid4

import httpx
import psycopg
from langgraph.graph import END, START, StateGraph

from src.agent.context_manager import build_turn_context
from src.agent.query_routing import QueryRoute, fallback_route, validate_route
from src.agent.mcp_gateway import (MCPCatalogAdapter, MCPCallError, MCPMemoryAdapter,
                                   LiveMCPGateway)
from src.memory.privacy import redact_text, require_safe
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

EVAL_TOOL_SPEC: list[tuple[str, str, dict[str, Any]]] = [
    ("pricing_get_quote", "Get the reference price, promotion and eligibility for this call date",
     {"sku": "string", "qty": "integer", "address": "string"}),
    ("pricing_quote_order", "Quote all items in one basket for this call date",
     {"lines": {"type": "array", "items": {
         "type": "object", "properties": {"sku": {"type": "string"},
                                              "qty": {"type": "integer"}},
         "required": ["sku", "qty"], "additionalProperties": False}},
      "address": "string"}),
    ("order_status", "Read an order belonging to the authenticated customer",
     {"order_id": "string"}),
    ("order_create", "Create a confirmed order using the quoted per-unit price",
     {"sku": "string", "quantity": "integer", "price_vnd": "integer",
      "payment": "string", "address": "string"}),
    ("order_update", "Update an owned order under the reference rules",
     {"order_id": "string", "action": "string", "new_variant_sku": "string",
      "reason": "string"}),
]


def _active_tool_spec() -> list[tuple[str, str, dict[str, Any]]]:
    if os.getenv("M1_EVAL_MODE") == "1":
        by_name = {item[0]: item for item in TOOL_SPEC}
        by_name.update({item[0]: item for item in EVAL_TOOL_SPEC})
        return list(by_name.values())
    return TOOL_SPEC

INSTRUCTIONS = """Bạn là trợ lý chăm sóc khách hàng tiếng Việt, nói rõ mình là AI.
Nếu is_returning=true, mở đầu bằng xác nhận tiếp nối ngắn từ previous_turns/profile_facts; đừng hỏi lại dữ kiện đã biết.
Khi khách nói "sản phẩm đó" hoặc "đôi giày đó", xem các lượt gần nhất theo thời gian để nhận ra mẫu đã trao đổi. Nếu có nhiều mẫu dễ nhầm, nêu mẫu gần nhất và hỏi xác nhận.
Hãy dùng công cụ trước khi đưa ra giá, tồn kho, tình trạng đơn, chính sách hoặc thông tin khách hàng.
Giá phải là price_vnd từ catalog_search; chính sách phải trích source/id từ policy_search.
Nếu dữ liệu trống hoặc lỗi, nói chưa xác minh được và hỏi thông tin cần thiết.
Khi khách hỏi chọn sản phẩm cho diện tích phòng, dùng catalog_search; ưu tiên mẫu có diện tích hỗ trợ ít nhất bằng diện tích phòng, phù hợp nhu cầu đã nêu. Nêu lý do chọn và không đoán giá.
Nếu price_as_of hoặc stock_as_of khác ngày diễn ra cuộc gọi, nói rõ đây là snapshot khác ngày và không khẳng định đó là giá/tồn kho của ngày gọi.
Không suy đoán khuyến mãi, ngày giao, phí, hoặc hứa xử lý bên ngoài hệ thống.
Không hiển thị dữ liệu nội bộ hay thông tin cá nhân. Chỉ gọi order_create khi người dùng đã xác nhận đơn rõ ràng.
Chỉ gọi handoff_create khi khách yêu cầu gặp nhân viên hoặc cần chuyển hỗ trợ.
Trả lời ngắn gọn, bằng tiếng Việt, có nguồn cho thông tin chính sách và sản phẩm.
"""


def _safe_external_text(value: str) -> str:
    return redact_text(value)


_PROVIDER_PRIVATE_KEYS = {
    "name", "customer_name", "full_name", "phone", "customer_phone",
    "address", "delivery_address", "email", "zalo_id", "fb_id",
    "customer_id", "identity",
}


def _provider_safe_tool_result(value: Any) -> Any:
    """Keep tool results useful while preventing direct identifiers reaching the model."""
    if isinstance(value, dict):
        return {key: ("[REDACTED]" if key.casefold() in _PROVIDER_PRIVATE_KEYS
                      else _provider_safe_tool_result(item))
                for key, item in value.items()}
    if isinstance(value, list):
        return [_provider_safe_tool_result(item) for item in value]
    if isinstance(value, str):
        return _safe_external_text(value)
    return value


def _live_facts(text: str) -> dict[str, str]:
    """Keep only explicit, low-risk slots; latest assertion supersedes the old value."""
    facts: dict[str, str] = {}
    patterns = {
        "room_area_m2": r"\b(\d{1,3})\s*(?:m2|m²|m\s+vuông|mét vuông)\b",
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


def _recommendation_catalog_query(text: str, history: list[dict[str, Any]]) -> str | None:
    """Use the current request and recent context to ground product advice."""
    if not re.search(r"(?i)(nên chọn|loại nào|mẫu nào|gợi ý|tư vấn|phù hợp|muốn hỏi.+cho phòng)", text):
        return None
    context = " ".join([text, *(str(turn.get("customer", "")) + " " + str(turn.get("agent", ""))
                                for turn in history[-4:])]).lower()
    if "máy lọc không khí" in context:
        return "Máy lọc không khí"
    return None


def _simple_reply(text: str, *, returning: bool) -> str | None:
    """Only phrases with no policy, commerce, or order implication are answered locally."""
    short = re.sub(r"[!?.\s]+", " ", text.casefold()).strip()
    if short in {"xin chào", "chào", "chào bạn", "hello", "hi"}:
        return ("Chào bạn, tôi là trợ lý AI MemoriCall. Mình tiếp tục hỗ trợ bạn nhé."
                if returning else "Chào bạn, tôi là trợ lý AI MemoriCall. Bạn cần hỗ trợ gì?")
    if short in {"cảm ơn", "cám ơn", "thank you"}:
        return "Rất vui được hỗ trợ bạn. Bạn cần thêm thông tin gì không?"
    return None


def _policy_excerpt(result: dict[str, Any]) -> str | None:
    """Render verified public evidence without another model round trip."""
    chunks = result.get("chunks") or []
    if result.get("decision") != "answerable" or not 1 <= len(chunks) <= 2:
        return None
    lines = []
    for chunk in chunks:
        body = str(chunk.get("text", "")).strip()
        body = re.sub(r"(?is)^.*?(?=##\s*\[[A-Z-]+-\d{2}\]|$)", "", body).strip() or body
        body = re.sub(r"(?i)\s*\(tool\s+`[^`]+`[^)]*\)", "", body)
        body = re.sub(r"\s+", " ", body)[:1200]
        if not body or not chunk.get("id") or not chunk.get("source"):
            return None
        lines.append(f"{body} (Nguồn: {chunk['source']} [{chunk['id']}])")
    return "Theo tài liệu chính sách: " + " ".join(lines)


def _needs_query_normalization(text: str) -> bool:
    """Avoid a provider round trip for already legible retrieval queries."""
    return bool(re.search(
        r"(?i)\b(mún|muốn hỏi cx|ko|hok|đc|dc|bao hanh|thoi han|hoan hang|"
        r"cash|hnang|thơi|tiet|hom nay|ntn)\b", text
    ))


def _known_fact_reply(text: str, facts: dict[str, str]) -> str | None:
    if not re.search(r"(?i)(trước|đã nói|đã lưu|lần trước)", text) or re.search(
        r"(?i)(đổi|khác|không phải|nhầm|giá (?:sản phẩm|của)|tồn|đặt|bảo hành|chính sách)", text
    ):
        return None
    slots = (
        (r"(?i)(diện tích|phòng)", "room_area_m2", "diện tích phòng", " m²"),
        (r"(?i)(ngân sách|tầm giá)", "budget_vnd", "ngân sách", "đ"),
        (r"(?i)\bsize\b", "size", "size", ""),
        (r"(?i)màu", "color", "màu", ""),
        (r"(?i)\bsku\b", "sku", "SKU", ""),
    )
    for pattern, key, label, unit in slots:
        if re.search(pattern, text) and (value := facts.get(key)):
            if key in {"room_area_m2", "budget_vnd"} and not value.isdigit():
                return None
            if key == "room_area_m2" and not 1 <= int(value) <= 999:
                return None
            if key == "size" and not re.fullmatch(r"[A-Za-z0-9]{1,4}", value):
                return None
            if key == "color" and value not in {"trắng", "đen", "đỏ", "xanh", "hồng", "vàng"}:
                return None
            if key == "sku" and not re.fullmatch(r"SKU-[A-Za-z0-9-]{2,40}", value):
                return None
            if key == "budget_vnd":
                value = f"{int(value):,}"
            return f"Theo thông tin bạn đã cung cấp, {label} là {value}{unit}."
    return None


def _schema(properties: dict[str, Any]) -> dict[str, Any]:
    shaped = {key: ({"type": value} if isinstance(value, str) else value)
              for key, value in properties.items()}
    return {"type": "object", "properties": shaped,
            "required": list(properties), "additionalProperties": False}


def _openai_tools() -> list[dict[str, Any]]:
    return [{"type": "function", "name": n, "description": d,
             "parameters": _schema(p), "strict": True} for n, d, p in _active_tool_spec()]


def _gemini_tools() -> list[dict[str, Any]]:
    return [{"name": n, "description": d,
             "parameters": {"type": "object",
                            "properties": {k: {"type": v} for k, v in p.items()},
                            "required": list(p)}} for n, d, p in _active_tool_spec()]


@dataclass
class ModelConfig:
    provider: str
    model: str
    api_key: str

    @classmethod
    def from_env(cls, provider: str | None = None,
                 model_id: str | None = None) -> ModelConfig:
        selected = (provider or os.getenv("LLM_PROVIDER", "openai")).lower()
        if selected == "openai":
            model, key = os.getenv("OPENAI_MODEL", "gpt-6-luna"), os.getenv("OPENAI_API_KEY", "")
            if model_id is not None:
                if model_id not in {"gpt-6-luna", "gpt-5-nano"}:
                    raise ValueError("Unsupported OpenAI model_id")
                model = model_id
        elif selected == "gemini":
            if model_id is not None:
                raise ValueError("model_id is only supported for OpenAI")
            model, key = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite"), os.getenv("GEMINI_API_KEY", "")
        elif selected == "local_vllm":
            model = model_id or os.getenv("LOCAL_LLM_MODEL", "Qwen/Qwen3-8B")
            key = os.getenv("LOCAL_LLM_API_KEY", "local-only")
            base_url = os.getenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:8000/v1")
            from urllib.parse import urlsplit
            parsed = urlsplit(base_url)
            if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("LOCAL_LLM_BASE_URL must use loopback HTTP")
        else:
            raise ValueError("LLM_PROVIDER must be openai, gemini, or local_vllm")
        if not key:
            raise ValueError(f"Missing {selected.upper()}_API_KEY")
        return cls(selected, model, key)


class NativeToolModel:
    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self.client = httpx.Client(timeout=90)
        self.first_token_at: float | None = None
        self.stream_metrics = os.getenv("LLM_STREAM_METRICS", "true").lower() == "true"

    @staticmethod
    def _provider_error_label(response: httpx.Response) -> str:
        """Extract bounded, non-content provider diagnostics for local error logs."""
        try:
            if not response.is_stream_consumed:
                response.read()
            error = response.json().get("error", {})
        except (ValueError, TypeError, AttributeError):
            error = {}
        if not isinstance(error, dict):
            return "provider_error"
        labels = []
        for key in ("code", "type", "param"):
            value = error.get(key)
            if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.\[\]-]{1,80}", value):
                labels.append(f"{key}={value}")
        if labels:
            return " ".join(labels)
        message = str(error.get("message", "")).casefold()
        if "schema" in message:
            return "category=schema_error"
        if "stream" in message:
            return "category=streaming_error"
        if "tool" in message:
            return "category=tool_error"
        if "model" in message:
            return "category=model_error"
        return "category=provider_error"

    def _post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        response = self.client.post(url, headers=headers, json=body)
        if response.is_error:
            detail = self._provider_error_label(response)
            raise RuntimeError(f"LLM API HTTP {response.status_code} {detail}")
        return response.json()

    def run(self, prompt: str, call_tool: Any, max_rounds: int = 8) -> tuple[str, list[dict[str, Any]]]:
        self.first_token_at = None
        if self.config.provider in {"openai", "local_vllm"}:
            return self._openai(prompt, call_tool, max_rounds)
        return self._gemini(prompt, call_tool, max_rounds)

    def _responses_endpoint(self) -> tuple[str, dict[str, str]]:
        if self.config.provider == "local_vllm":
            base = os.getenv("LOCAL_LLM_BASE_URL", "http://127.0.0.1:8000/v1").rstrip("/")
            return f"{base}/responses", {"Authorization": f"Bearer {self.config.api_key}"}
        return "https://api.openai.com/v1/responses", {
            "Authorization": f"Bearer {self.config.api_key}"}

    def _local_generation_options(self) -> dict[str, Any]:
        if self.config.provider != "local_vllm":
            return {}
        return {
            "temperature": float(os.getenv("LOCAL_LLM_TEMPERATURE", "0.2")),
            "top_p": float(os.getenv("LOCAL_LLM_TOP_P", "0.9")),
            "max_output_tokens": int(os.getenv("LOCAL_LLM_MAX_TOKENS", "768")),
            "chat_template_kwargs": {"enable_thinking": False},
        }

    def _stream_post(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        """Collect a provider response while marking the first visible text delta."""
        if not self.stream_metrics:
            return self._post(url, headers, body)
        is_openai = self.config.provider in {"openai", "local_vllm"}
        stream_url = (url if is_openai else url.replace(":generateContent", ":streamGenerateContent")
                      + ("" if is_openai else "?alt=sse"))
        stream_body = {**body, "stream": True} if is_openai else body
        completed: dict[str, Any] | None = None
        parts: list[dict[str, Any]] = []
        with self.client.stream("POST", stream_url, headers=headers, json=stream_body) as response:
            if response.is_error:
                detail = self._provider_error_label(response)
                raise RuntimeError(f"LLM API HTTP {response.status_code} {detail}")
            data_lines: list[str] = []
            for line in response.iter_lines():
                if line.startswith("data:"):
                    data_lines.append(line[5:].strip())
                    continue
                if line or not data_lines:
                    continue
                data = "\n".join(data_lines)
                data_lines.clear()
                if data == "[DONE]":
                    continue
                event = json.loads(data)
                if is_openai:
                    if event.get("type") == "response.output_text.delta" and event.get("delta"):
                        self.first_token_at = self.first_token_at or perf_counter()
                    elif event.get("type") == "response.completed":
                        completed = event.get("response")
                    elif event.get("type") in {"error", "response.failed"}:
                        raise RuntimeError("LLM_STREAM_FAILED")
                else:
                    for candidate in event.get("candidates", [])[:1]:
                        for part in candidate.get("content", {}).get("parts", []):
                            if part.get("thought"):
                                continue
                            if part.get("text"):
                                self.first_token_at = self.first_token_at or perf_counter()
                                if parts and "text" in parts[-1]:
                                    parts[-1]["text"] += part["text"]
                                else:
                                    parts.append({"text": part["text"]})
                            elif "functionCall" in part:
                                parts.append({"functionCall": part["functionCall"]})
            if data_lines:
                raise RuntimeError("LLM_STREAM_INCOMPLETE")
        if is_openai:
            if not completed:
                raise RuntimeError("LLM_STREAM_INCOMPLETE")
            return completed
        if not parts:
            raise RuntimeError("LLM_STREAM_EMPTY")
        return {"candidates": [{"content": {"role": "model", "parts": parts}}]}

    def normalize_query(self, query: str) -> str:
        """Ask the selected provider to normalize Vietnamese retrieval wording only."""
        instruction = (
            "Chuẩn hóa câu hỏi tiếng Việt để tìm kiếm tài liệu. "
            "Sửa lỗi chính tả/viết tắt như 'cash trả hnang' thành 'cách trả hàng', "
            "'thơi tiet hom nay ntn' thành 'thời tiết hôm nay như thế nào', "
            "mún, cx, đc, thoi han, bao hanh; nếu ý nghĩa không rõ thì giữ nguyên; "
            "giữ nguyên sản phẩm, SKU, số tiền, ngày tháng và ý định. "
            'Chỉ trả JSON dạng {"query":"..."}, không trả lời câu hỏi.'
        )
        if self.config.provider in {"openai", "local_vllm"}:
            url, headers = self._responses_endpoint()
            response = self._post(
                url, headers,
                {
                    "model": self.config.model,
                    "instructions": instruction,
                    "input": query,
                    "store": False,
                    **self._local_generation_options(),
                },
            )
            text = "".join(
                part.get("text", "")
                for item in response.get("output", [])
                if item.get("type") == "message"
                for part in item.get("content", [])
                if part.get("type") == "output_text"
            )
        else:
            response = self._post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.config.model}:generateContent",
                {"x-goog-api-key": self.config.api_key},
                {
                    "systemInstruction": {"parts": [{"text": instruction}]},
                    "contents": [{"role": "user", "parts": [{"text": query}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
            )
            text = response["candidates"][0]["content"]["parts"][0].get("text", "")
        normalized = json.loads(text).get("query")
        if not isinstance(normalized, str) or not normalized.strip():
            raise RuntimeError("QUERY_NORMALIZATION_INVALID")
        normalized = normalized.strip()[:4000]
        require_safe([normalized])
        protected = re.findall(r"(?i)\bSKU-[A-Za-z0-9-]+\b|\b\d[\d.,/-]*\b", query)
        if any(token.casefold() not in normalized.casefold() for token in protected):
            raise RuntimeError("QUERY_NORMALIZATION_CHANGED_IDENTIFIER")
        return normalized

    def process_query(self, context: dict[str, Any]) -> dict[str, Any]:
        """Normalize, resolve references, classify and propose one route in one call."""
        instruction = (
            "Bạn là bộ xử lý truy vấn cho shop BTC. Chỉ xuất một JSON object gồm "
            "normalized_query, rewritten_query, intent, path, entities. "
            "intent chỉ nhận greeting, policy, catalog, order, memory, other; "
            "path chỉ nhận fast, complex, out_of_scope. "
            "Sửa lỗi gõ/viết tắt: 'đk trả hàng' là 'điều kiện trả hàng', "
            "'có tốn tiền j ko z' là 'có tốn tiền gì không', và dùng recent_turns/active_intent "
            "để viết lại câu thiếu chủ thể. Giữ nguyên SKU, số, ngày và không đoán dữ kiện mới. "
            "FAQ/chính sách chung và chào hỏi có thể là fast; đơn cụ thể, tư vấn nhiều bước, "
            "Memory, đặt hàng và tool nghiệp vụ là complex; ngoài phạm vi shop là out_of_scope. "
            "Không trả lời câu hỏi, không lặp số điện thoại hay dữ liệu cá nhân."
        )
        payload = json.dumps(context, ensure_ascii=False)
        if self.config.provider in {"openai", "local_vllm"}:
            url, headers = self._responses_endpoint()
            response = self._post(
                url, headers,
                {"model": self.config.model, "instructions": instruction,
                 "input": payload, "store": False,
                 **self._local_generation_options()},
            )
            output = "".join(
                part.get("text", "") for item in response.get("output", [])
                if item.get("type") == "message" for part in item.get("content", [])
                if part.get("type") == "output_text"
            )
        else:
            response = self._post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.config.model}:generateContent",
                {"x-goog-api-key": self.config.api_key},
                {"systemInstruction": {"parts": [{"text": instruction}]},
                 "contents": [{"role": "user", "parts": [{"text": payload}]}],
                 "generationConfig": {"responseMimeType": "application/json"}},
            )
            output = "".join(p.get("text", "") for p in response["candidates"][0]["content"]["parts"])
        parsed = json.loads(output)
        if not isinstance(parsed, dict):
            raise ValueError("QUERY_PROCESSOR_INVALID")
        return parsed

    def _openai(self, prompt: str, call_tool: Any, max_rounds: int) -> tuple[str, list[dict[str, Any]]]:
        trace: list[dict[str, Any]] = []
        history: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        body: dict[str, Any] = {
            "model": self.config.model, "instructions": INSTRUCTIONS,
            "input": history, "tools": _openai_tools(), "store": False,
            **self._local_generation_options(),
        }
        for _ in range(max_rounds):
            url, headers = self._responses_endpoint()
            response = self._stream_post(url, headers, body)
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
                                "output": json.dumps(_provider_safe_tool_result(result),
                                                     ensure_ascii=False, default=str)})
            history.extend(outputs)
            body = {"model": self.config.model, "instructions": INSTRUCTIONS,
                    "input": history, "tools": _openai_tools(), "store": False,
                    **self._local_generation_options()}
        raise RuntimeError("LLM tool loop exceeded max_rounds")

    def _gemini(self, prompt: str, call_tool: Any, max_rounds: int) -> tuple[str, list[dict[str, Any]]]:
        trace: list[dict[str, Any]] = []
        contents: list[dict[str, Any]] = [{"role": "user", "parts": [{"text": prompt}]}]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.config.model}:generateContent"
        for _ in range(max_rounds):
            response = self._stream_post(url, {"x-goog-api-key": self.config.api_key}, {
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
                parts.append({"functionResponse": {
                    "name": name, "response": _provider_safe_tool_result(result)}})
            contents.append({"role": "user", "parts": parts})
        raise RuntimeError("LLM tool loop exceeded max_rounds")


class LiveState(TypedDict, total=False):
    text: str
    request_id: str | None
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
    brief_ms: int | None
    path: str
    query_normalized: bool
    route: QueryRoute
    working_state: dict[str, Any]
    memory_episodes: list[dict[str, Any]]
    mcp_events: list[dict[str, Any]]


class LiveSystemAgent:
    """Perceive, retrieve, plan/act/observe loop, respond, remember against live DB."""

    def __init__(self, dsn: str, model: ModelConfig, phone: str, *,
                 call_id: str | None = None, channel: str = "chat",
                 config: str = "full", mcp_gateway: LiveMCPGateway | None = None) -> None:
        if config not in {"full", "baseline_no_memory"}:
            raise ValueError("config must be full or baseline_no_memory")
        if not re.fullmatch(r"0[0-9]{9}", phone):
            raise ValueError("phone must be a 10-digit Vietnamese number")
        self.config = config
        self.dsn, self.model, self.phone = dsn, model, phone
        self.call_id = str(UUID(call_id)) if call_id else str(uuid4())
        self.mcp_gateway = mcp_gateway or LiveMCPGateway(dsn)
        self._owns_mcp_gateway = mcp_gateway is None
        init_live_db(dsn)
        self.tools = LiveTools(dsn, phone, self.call_id)
        self.llm = NativeToolModel(model)
        with psycopg.connect(dsn) as conn:
            customer_id = self.tools.customer_id(conn)
            self.customer_id = customer_id
            conn.execute("""
                INSERT INTO live_calls(call_id,customer_id,phone,channel)
                VALUES(%s,%s,%s,%s)
                ON CONFLICT(call_id) DO NOTHING
            """, (self.call_id, customer_id, phone, channel))
            row = conn.execute("SELECT phone,customer_id,ended_at,call_date,channel FROM live_calls WHERE call_id=%s",
                               (self.call_id,)).fetchone()
            if (row[0] != phone or row[1] != customer_id or row[2] is not None
                    or row[4] != channel):
                raise ValueError("call_id belongs to another phone")
            self.call_date = row[3]
            self.tools.call_date = self.call_date
            self.eval_business = None
            if os.getenv("M1_EVAL_MODE") == "1":
                from src.tools.eval_business_adapter import EvaluationBusinessAdapter

                self.eval_business = EvaluationBusinessAdapter(phone, self.call_date)
            accepted = conn.execute("""
                SELECT 1 FROM live_handoffs WHERE call_id=%s AND status='accepted' LIMIT 1
            """, (self.call_id,)).fetchone()
            if accepted:
                raise ValueError("SESSION_HANDED_OFF")
        self.mcp_memory = MCPMemoryAdapter(self.mcp_gateway, self.call_id,
                                           phone, customer_id)
        self.mcp_catalog = MCPCatalogAdapter(self.mcp_gateway, self.call_id,
                                              phone, customer_id)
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
            rows = conn.execute("""
                SELECT customer_text,agent_text,created_at FROM live_turns
                WHERE call_id=%s ORDER BY created_at DESC LIMIT 8
            """, (self.call_id,)).fetchall()
        return turn, [{"customer": _safe_external_text(r[0])[:600],
                       "agent": _safe_external_text(r[1])[:600],
                       "at": r[2].isoformat()} for r in reversed(rows)], {}

    def perceive(self, state: LiveState) -> dict[str, Any]:
        text = state["text"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Empty input")
        if len(text) > 20_000:
            raise ValueError("Input exceeds 20000 characters")
        return {"safe_text": _safe_external_text(text)[:4000], "facts": _live_facts(text)}

    def retrieve(self, state: LiveState) -> dict[str, Any]:
        brief_started = perf_counter()
        turn, history, facts = self._retrieve()
        working, episodes, memory_error = {}, [], None
        mcp_events: list[dict[str, Any]] = []
        if self.config == "full":
            memory_context = self.mcp_memory.read_context()
            working = memory_context["working_state"]
            episodes = memory_context["recent_episodes"]
            history = memory_context.get("history", history)
            facts = memory_context.get("profile_facts", {})
            mcp_events.append({"name": "memory_call_brief", "transport": "mcp",
                               "mcp_server": "memory", "mcp_tool": "memory_call_brief",
                               "result": {"status": "skipped" if self.mcp_memory.last_skipped
                                          else "ok"}})
        brief_ms = (round((perf_counter() - brief_started) * 1000)
                    if self.config == "full" else None)
        return {"turn": turn, "history": history, "profile_facts": facts,
                "brief_ms": brief_ms, "working_state": working,
                "memory_episodes": episodes, "memory_error": memory_error,
                "mcp_events": mcp_events}

    def plan(self, state: LiveState) -> dict[str, Any]:
        route = fallback_route(state["safe_text"])
        processor = getattr(self.llm, "process_query", None)
        if callable(processor):
            entities = dict(state.get("profile_facts", {}))
            for prior in state["history"][-4:]:
                entities.update(_live_facts(str(prior.get("customer", ""))))
            context = {"query": state["safe_text"],
                       "active_intent": state.get("working_state", {}).get("current_intent"),
                       "entities": entities,
                       "recent_turns": state["history"][-4:]}
            try:
                route = validate_route(processor(context), original=state["safe_text"],
                                       history=state["history"], today=self.call_date,
                                       active_intent=context["active_intent"])
            except (RuntimeError, ValueError, KeyError, TypeError, json.JSONDecodeError,
                    httpx.HTTPError):
                route = fallback_route(state["safe_text"])
        prompt = json.dumps(build_turn_context(
            safe_text=state["safe_text"], route=route, input_mode=state["input_mode"],
            history=state["history"], profile_facts=state["profile_facts"],
            episodes=state.get("memory_episodes", []),
            confirm_order=state["confirm_order"],
            delivery_address_supplied=bool(state.get("delivery_address")),
            now=self.call_date.isoformat(),
        ), ensure_ascii=False)
        if os.getenv("M1_EVAL_MODE") == "1":
            payload = json.loads(prompt)
            payload["business_tool_instructions"] = (
                "Business evaluation mode: use pricing_get_quote or pricing_quote_order for "
                "price and promotion eligibility, inventory_check for stock, and order tools "
                f"for this call date ({self.call_date.isoformat()}). The tools bind customer identity."
            )
            prompt = json.dumps(payload, ensure_ascii=False)
        return {"prompt": prompt, "route": route}

    def act(self, state: LiveState) -> dict[str, Any]:
        order_created = False
        executed_calls: list[dict[str, Any]] = []

        def act(name: str, args: dict[str, Any]) -> dict[str, Any]:
            nonlocal order_created
            if name == "order_create":
                supplied_address = args.get("address") or state.get("delivery_address")
                if not state["confirm_order"] or not supplied_address:
                    result = {"error": "customer_confirmation_and_address_required"}
                    executed_calls.append({"name": name, "args": dict(args), "result": result})
                    return result
                if order_created:
                    result = {"error": "one_order_per_turn"}
                    executed_calls.append({"name": name, "args": dict(args), "result": result})
                    return result
                if getattr(self, "eval_business", None):
                    args = {"sku": args.get("sku"),
                            "qty": args.get("qty", args.get("quantity")),
                            "price_vnd": args.get("price_vnd"),
                            "payment": args.get("payment", "COD"),
                            "customer_phone": self.phone,
                            "address": supplied_address}
                else:
                    args = {"sku": args.get("sku"), "quantity": args.get("quantity"),
                            "customer_confirmed": True,
                            "delivery_address": state["delivery_address"],
                            "idempotency_key": f"{self.call_id}:{state.get('request_id') or state['turn']}"}
            try:
                if getattr(self, "eval_business", None) and name in {
                        "catalog_search", "inventory_check", "crm_get_customer",
                        "pricing_get_quote", "pricing_quote_order", "order_status",
                        "order_create", "order_update"}:
                    args = self.eval_business.canonical_args(name, args)
                    result = self.eval_business.execute(name, args)
                else:
                    result = (self.mcp_catalog.execute(name, args)
                              if name in {"catalog_search", "inventory_check", "crm_get_customer"}
                              else self.tools.execute(name, args))
            except psycopg.Error:
                result = {"error": "database_unavailable"}
            if name == "order_create" and result.get("status") == "created":
                order_created = True
            executed_calls.append({"name": name, "args": dict(args), "result": result})
            return result

        prompt = state["prompt"]
        original_query = state["safe_text"]
        if re.search(r"(?i)(gặp nhân viên|gặp người thật|chuyển máy|tư vấn viên thật)",
                     original_query):
            args = {"reason": "Khách yêu cầu gặp nhân viên hỗ trợ."}
            handoff = act("handoff_create", args)
            answer = ("Tôi đã ghi nhận yêu cầu chuyển cho nhân viên hỗ trợ."
                      if handoff.get("status") in {"pending", "accepted"}
                      else "Tôi chưa tạo được yêu cầu chuyển nhân viên. Vui lòng thử lại sau.")
            return {"answer": answer,
                    "calls": executed_calls,
                    "path": "handoff"}
        route = state.get("route")
        lookup_query = route.rewritten_query if route else original_query
        if route and route.path == "out_of_scope":
            return {"answer": "Mình hỗ trợ thông tin sản phẩm, đơn hàng và chính sách Shop BTC. "
                    "Bạn muốn hỏi nội dung nào trong đó?", "calls": [], "path": "out_of_scope",
                    "query_normalized": route.normalized_query != original_query}
        fast_allowed = route is None or route.path == "fast"
        simple = (_simple_reply(lookup_query, returning=bool(state.get("history")))
                  if fast_allowed else None)
        if simple:
            return {"answer": simple, "calls": [], "path": "simple"}
        remembered = (_known_fact_reply(lookup_query, state.get("profile_facts", {}))
                      if fast_allowed else None)
        if remembered:
            return {"answer": remembered, "calls": [], "path": "memory"}
        sku_match = re.search(r"\bSKU-[A-Za-z0-9-]{2,40}\b", lookup_query, re.IGNORECASE)
        wants_price = bool(re.search(r"(?i)(giá|bao nhiêu tiền)", lookup_query))
        wants_stock = bool(re.search(r"(?i)(tồn kho|còn hàng|hết hàng)", lookup_query))
        if fast_allowed and sku_match and (wants_price or wants_stock) and not re.search(
            r"(?i)(đổi ý|đặt hàng|chốt đơn|khuyến mãi|ngoại lệ|chính sách|so sánh)", lookup_query
        ):
            sku = sku_match.group().upper()
            catalog = act("catalog_search", {"query": sku})
            items = [item for item in catalog.get("items", []) if item.get("sku", "").upper() == sku]
            if len(items) == 1:
                item = items[0]
                parts = [f"{item['name']} ({sku}):"]
                if wants_price:
                    price = item.get("price_vnd")
                    if isinstance(price, int):
                        parts.append(f"giá snapshot {price:,}đ tại ngày {item.get('price_as_of') or 'không rõ'}; tôi chưa xác minh giá hôm nay.")
                    else:
                        parts.append("chưa có giá đã xác minh.")
                if wants_stock:
                    stock = act("inventory_check", {"sku": sku})
                    if stock.get("found") and stock.get("is_current"):
                        parts.append(f"tồn kho ghi nhận hôm nay: {stock['stock_qty']} sản phẩm.")
                    else:
                        parts.append("chưa xác minh được tồn kho hiện tại.")
                return {"answer": " ".join(parts), "calls": executed_calls,
                        "path": "business_tool"}
        if route and route.path == "fast" and route.intent == "policy":
            args = {"query": lookup_query}
            result = act("policy_search", args)
            if answer := _policy_excerpt(result):
                return {"answer": answer, "calls": executed_calls, "path": "fast_policy",
                        "query_normalized": route.normalized_query != original_query}
            # Ambiguous or missing evidence needs the full agent/tool path.
        normalized_query = lookup_query
        normalizer = getattr(self.llm, "normalize_query", None)
        if route is None and callable(normalizer) and _needs_query_normalization(original_query):
            try:
                normalized_query = normalizer(original_query)
            except (RuntimeError, ValueError, KeyError, TypeError,
                    json.JSONDecodeError, httpx.HTTPError):
                normalized_query = original_query
        if re.search(r"(?i)(thời tiết|thơi\s+tiet|thoi\s+tiet)", normalized_query):
            return {"answer": "Tôi chưa có dữ liệu thời tiết trực tiếp để kiểm tra hôm nay. "
                    "Bạn vui lòng xem ứng dụng thời tiết theo địa điểm của mình.",
                    "calls": [], "path": "unsupported", "query_normalized": normalized_query != original_query}
        payload = json.loads(prompt)
        payload["retrieval_query"] = normalized_query
        payload["original_customer_text"] = original_query
        prompt = json.dumps(payload, ensure_ascii=False)
        # A provider can omit tool calls or shorten the query to a policy keyword.
        # Prefetch the customer's redacted wording for policy topics and pass only
        # the verified, projected tool result to the provider.
        from src.contracts.knowledge import KnowledgeRequest
        from src.rag.policy import classify

        try:
            policy_intent = classify(KnowledgeRequest(
                knowledge_schema_version="knowledge/1.0",
                request_id="live-policy-prefetch",
                query_redacted=normalized_query,
                call_date=self.call_date,
            ))
        except ValueError:
            policy_intent = None
        policy_topics = {
            "returns", "warranty", "payment", "shipping", "callback", "opening",
            "maintenance", "fitting", "room", "water_choice", "privacy",
            "specifications", "price", "promotion",
        }
        if policy_intent is not None and policy_intent.topic in policy_topics:
            args = {"query": normalized_query}
            result = act("policy_search", args)
            payload = json.loads(prompt)
            payload["verified_policy_search"] = {
                "decision": result.get("decision", "abstain"),
                "chunks": result.get("chunks", []),
            }
            prompt = json.dumps(payload, ensure_ascii=False)
        catalog_query = _recommendation_catalog_query(state["safe_text"], state.get("history", []))
        if catalog_query:
            args = {"query": catalog_query}
            result = act("catalog_search", args)
            payload = json.loads(prompt)
            payload["verified_catalog_search"] = result
            prompt = json.dumps(payload, ensure_ascii=False)
        answer, _calls = self.llm.run(prompt, act)
        return {"answer": answer, "calls": executed_calls, "path": "complex",
                "query_normalized": normalized_query != original_query}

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
        if getattr(self, "eval_business", None):
            evidence_prices.update(
                str(price) for c in calls if c["name"] in {"pricing_get_quote", "pricing_quote_order"}
                for price in (c["result"].get("final_price_vnd"), c["result"].get("total_vnd"))
                if isinstance(price, int)
            )
        mentioned = re.findall(r"\d[\d., ]{3,}\s*(?:đ|đồng|vnđ|vnd)", answer.lower())
        if any(re.sub(r"\D", "", m) not in evidence_prices for m in mentioned):
            answer = "Tôi chưa xác minh được mức giá đó từ dữ liệu sản phẩm. Vui lòng cho tôi mã sản phẩm để kiểm tra."
        elif mentioned:
            stale_prices = {item["price_as_of"] for c in calls if c["name"] == "catalog_search"
                            for item in c["result"].get("items", [])
                            if item.get("price_vnd") is not None
                            and item.get("price_as_of") != self.call_date.isoformat()}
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
        safe_trace = list(state.get("mcp_events", [])) + [{"name": c["name"], "args": {
            k: "[REDACTED]" if k == "delivery_address" else
            _safe_external_text(v) if isinstance(v, str) else v for k, v in c["args"].items()},
                       "result": dict(c["result"]),
                       "transport": "mcp" if hasattr(c["result"], "mcp_server") else "direct",
                       **({"mcp_server": c["result"].mcp_server,
                           "mcp_tool": c["result"].mcp_tool}
                          if hasattr(c["result"], "mcp_server") else {})} for c in calls]
        with psycopg.connect(self.dsn) as conn:
            conn.execute("""
                INSERT INTO live_turns(call_id,turn_no,input_mode,customer_text,agent_text,
                                       tool_trace,model_provider,model_id)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
            """, (self.call_id, state["turn"], state["input_mode"], state["text"], answer,
                  json.dumps(safe_trace, ensure_ascii=False, default=str),
                  self.model.provider, self.model.model))
        working = state.get("working_state", {})
        memory_error = state.get("memory_error")
        if self.config == "full" and not memory_error:
            try:
                route = state.get("route")
                working = self.mcp_memory.observe(
                    state["turn"], route.normalized_query if route else state["safe_text"],
                    route.intent if route else "other", state["input_mode"],
                    state["facts"])
                safe_trace.append({"name": "memory_observe_turn", "transport": "mcp",
                                   "mcp_server": "memory", "mcp_tool": "memory_observe_turn",
                                   "result": {
                                       "status": "skipped" if self.mcp_memory.last_skipped else "ok",
                                       "memory_writes": self.mcp_memory.last_writes}})
            except MCPCallError as exc:
                safe_trace.append({"name": "memory_observe_turn", "transport": "mcp",
                                   "mcp_server": "memory", "mcp_tool": "memory_observe_turn",
                                   "result": {"error": str(exc)}})
                with psycopg.connect(self.dsn) as conn:
                    conn.execute("UPDATE live_turns SET tool_trace=%s WHERE call_id=%s AND turn_no=%s",
                                 (json.dumps(safe_trace, ensure_ascii=False, default=str),
                                  self.call_id, state["turn"]))
                raise
            with psycopg.connect(self.dsn) as conn:
                conn.execute("UPDATE live_turns SET tool_trace=%s WHERE call_id=%s AND turn_no=%s",
                             (json.dumps(safe_trace, ensure_ascii=False, default=str),
                              self.call_id, state["turn"]))
        completed_at = perf_counter()
        first_text_at = getattr(self.llm, "first_token_at", None)
        return {"result": {"call_id": self.call_id, "turn": state["turn"],
                "config": self.config, "profile_facts": state["profile_facts"],
                "history_turns": len(state["history"]),
                "input_mode": state["input_mode"], "customer_text": state["safe_text"],
                "agent_text": answer, "tool_calls": safe_trace,
                "latency_ms": round((perf_counter() - state["started"]) * 1000),
                "metrics": {"call_brief_loading_ms": state.get("brief_ms"),
                            "chat_ttft_ms": round((first_text_at - state["started"]) * 1000)
                            if first_text_at is not None else None,
                            "chat_total_latency_ms": round((completed_at - state["started"]) * 1000),
                            "request_start_monotonic_ns": int(state["started"] * 1_000_000_000),
                            "first_provider_text_monotonic_ns": (
                                int(first_text_at * 1_000_000_000)
                                if first_text_at is not None else None),
                            "completion_monotonic_ns": int(completed_at * 1_000_000_000),
                            "streaming_transport": "provider_sse" if first_text_at is not None else None,
                            "voice_ttfa_ms": None},
                "path": state.get("path", "complex"),
                "route": state["route"].model_dump() if state.get("route") else None,
                "working_state": {k: working.get(k) for k in
                                  ("revision", "current_intent", "status", "last_turn_index")},
                "memory_episodes": len(state.get("memory_episodes", [])),
                "memory_error": memory_error,
                "query_normalized": state.get("query_normalized", False),
                "provider": self.model.provider, "model": self.model.model}}

    def run_turn(self, text: str, *, input_mode: str = "text",
                 confirm_order: bool = False, delivery_address: str | None = None,
                 started_at: float | None = None,
                 request_id: str | None = None) -> dict[str, Any]:
        try:
            state = self.graph.invoke({"text": text, "input_mode": input_mode,
                                       "request_id": request_id,
                                       "confirm_order": confirm_order,
                                       "delivery_address": delivery_address,
                                       "started": started_at if started_at is not None else perf_counter()})
            return state["result"]
        finally:
            if self._owns_mcp_gateway:
                self.mcp_gateway.close()
