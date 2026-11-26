"""Check real provider function-call envelopes without network or database access."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from scripts.ingest_live_data import _chunks
from src.agent.live_system import (
    LiveSystemAgent,
    ModelConfig,
    NativeToolModel,
    _gemini_tools,
    _live_facts,
    _safe_external_text,
)


class ProtocolTests(unittest.TestCase):
    def test_simple_and_memory_paths_do_not_call_provider(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(run=lambda *args: self.fail("provider called"))
        agent.tools = SimpleNamespace(execute=lambda *args: self.fail("tool called"))
        base = {"prompt": "{}", "confirm_order": False, "history": []}
        self.assertEqual(agent.act({**base, "safe_text": "Xin chào"})["path"], "simple")
        state = {**base, "safe_text": "Diện tích phòng trước tôi đã nói là bao nhiêu?",
                 "profile_facts": {"room_area_m2": "25"}}
        self.assertIn("25 m²", agent.act(state)["answer"])
        self.assertEqual(agent.act(state)["path"], "memory")

    def test_exact_sku_price_uses_business_tool_snapshot(self):
        calls = []
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.llm = SimpleNamespace(run=lambda *args: self.fail("provider called"))

        def execute(name, args):
            calls.append(name)
            if name == "catalog_search":
                return {"items": [{"sku": "SKU-AP-X", "name": "AirPure X",
                                   "price_vnd": 4890000, "price_as_of": "2026-10-15"}]}
            return {"found": False}

        agent.tools = SimpleNamespace(execute=execute)
        result = agent.act({"prompt": "{}", "safe_text": "Giá SKU-AP-X bao nhiêu?",
                            "confirm_order": False})
        self.assertEqual(result["path"], "business_tool")
        self.assertEqual(calls, ["catalog_search"])
        self.assertIn("snapshot", result["answer"])
        self.assertIn("chưa xác minh giá hôm nay", result["answer"])

    def test_changed_preference_uses_complex_path(self):
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        seen = []
        agent.llm = SimpleNamespace(run=lambda prompt, callback: (seen.append(prompt) or "Đã hiểu.", []))
        agent.tools = SimpleNamespace(execute=lambda name, args: {})
        result = agent.act({"prompt": "{}", "safe_text": "Tôi đổi ý, diện tích phòng trước là 25 m², giờ 30 m²",
                            "profile_facts": {"room_area_m2": "25"}, "confirm_order": False})
        self.assertEqual(result["path"], "complex")
        self.assertEqual(len(seen), 1)

    def test_followup_room_recommendation_uses_current_catalog_evidence(self):
        seen = []
        catalog = {"items": [{"sku": "SKU-AP-X", "name": "Máy lọc không khí AirPure X",
                              "room_area_m2": 25, "description": "25, chế độ ngủ",
                              "price_vnd": 4890000, "price_as_of": "2026-10-15"}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or catalog)

        def respond(prompt, callback):
            payload = json.loads(prompt)
            self.assertEqual(payload["verified_catalog_search"], catalog)
            return "AirPure X phù hợp phòng 25m², có chế độ ngủ; giá snapshot 4.890.000đ.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "25m vuông thì nên chọn loại nào nhỉ?"
        result = agent.act({"safe_text": question, "prompt": "{}", "history": [
            {"customer": "Máy lọc không khí cho phòng ngủ", "agent": "Có AirPure X và Y."}],
            "confirm_order": False})
        self.assertEqual(_live_facts(question)["room_area_m2"], "25")
        self.assertEqual(seen, [("catalog_search", {"query": "Máy lọc không khí"})])
        final = agent.respond({"answer": result["answer"], "calls": result["calls"]})
        self.assertIn("AirPure X", final["answer"])
        self.assertNotIn("Vui lòng cho tôi mã sản phẩm", final["answer"])

    def test_return_policy_is_prefetched_with_original_redacted_question(self):
        seen = []
        evidence = {"decision": "answerable", "chunks": [{"id": "DT-07", "source": "policy/chinh-sach-doi-tra.md", "text": "Khách gọi hotline hoặc nhắn Zalo OA."}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or evidence)

        def respond(prompt, callback):
            payload = json.loads(prompt)
            assert payload["verified_policy_search"] == evidence
            return "Hãy gọi hotline hoặc nhắn Zalo OA. Nguồn: DT-07.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "xin chào tui muốn hỏi về cách hoàn hàng"
        result = agent.act({"safe_text": question, "prompt": "{}", "confirm_order": False})
        self.assertEqual(seen, [("policy_search", {"query": question})])
        self.assertEqual(result["calls"][0]["result"], evidence)

    def test_warranty_policy_is_prefetched(self):
        seen = []
        evidence = {"decision": "answerable", "chunks": [{"id": "BH-01",
                     "source": "policy/chinh-sach-bao-hanh.md",
                     "text": "Máy lọc không khí AirPure, Samsung: 24 tháng."}]}
        agent = LiveSystemAgent.__new__(LiveSystemAgent)
        agent.tools = SimpleNamespace(execute=lambda name, args: seen.append((name, args)) or evidence)

        def respond(prompt, callback):
            payload = json.loads(prompt)
            assert payload["verified_policy_search"] == evidence
            return "AirPure được bảo hành 24 tháng theo BH-01.", []

        agent.llm = SimpleNamespace(run=respond)
        question = "tui muốn hỏi về thời hạn bảo hành của Máy lọc không khí AirPure"
        result = agent.act({"safe_text": question, "prompt": "{}", "confirm_order": False})
        self.assertEqual(seen, [("policy_search", {"query": question})])
        self.assertEqual(result["calls"][0]["result"], evidence)

    def test_normalize_query_accepts_provider_json(self):
        model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "test-key"))
        model._post = lambda url, headers, body: {
            "candidates": [{"content": {"parts": [
                {"text": '{"query":"Thời hạn bảo hành của máy lọc không khí AirPure là bao lâu?"}'}
            ]}}]
        }
        assert model.normalize_query("tui mún hỏi bao hanh may loc AirPure bao lau") == (
            "Thời hạn bảo hành của máy lọc không khí AirPure là bao lâu?"
        )

    def test_openai_tool_loop(self):
        model = NativeToolModel(ModelConfig("openai", "gpt-6-luna", "test-key"))
        replies = iter([
            {"id": "r1", "output": [{"type": "function_call", "call_id": "c1",
                                      "name": "catalog_search", "arguments": '{"query":"A"}'}]},
            {"id": "r2", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "Đã kiểm tra."}]}]},
        ])
        sent = []

        def fake_post(url, headers, body):
            sent.append(deepcopy(body))
            return next(replies)

        model._post = fake_post
        answer, trace = model.run("hi", lambda name, args: {"items": [args]})
        self.assertEqual(answer, "Đã kiểm tra.")
        self.assertEqual(trace[0]["name"], "catalog_search")
        self.assertFalse(sent[1]["store"])
        self.assertEqual(sent[1]["input"][1]["call_id"], "c1")
        self.assertEqual(sent[1]["input"][2]["call_id"], "c1")

    def test_gemini_tool_loop(self):
        self.assertTrue(all("additionalProperties" not in tool["parameters"]
                            for tool in _gemini_tools()))
        model = NativeToolModel(ModelConfig("gemini", "gemini-2.5-flash", "test-key"))
        replies = iter([
            {"candidates": [{"content": {"role": "model", "parts": [
                {"functionCall": {"name": "policy_search", "args": {"query": "đổi trả"}}}]}}]},
            {"candidates": [{"content": {"role": "model", "parts": [{"text": "Có nguồn."}]}}]},
        ])
        sent = []

        def fake_post(url, headers, body):
            sent.append(deepcopy(body))
            return next(replies)

        model._post = fake_post
        answer, trace = model.run("hi", lambda name, args: {"chunks": []})
        self.assertEqual(answer, "Có nguồn.")
        self.assertEqual(trace[0]["name"], "policy_search")
        self.assertEqual(sent[1]["contents"][-1]["parts"][0]["functionResponse"]["name"],
                         "policy_search")

    def test_redaction_and_chunking(self):
        safe = _safe_external_text("SĐT 0984726714, địa chỉ: 123 Main St.")
        self.assertNotIn("0984726714", safe)
        self.assertNotIn("123 Main", safe)
        self.assertEqual(_chunks("A\n\nB"), ["A\n\nB"])


if __name__ == "__main__":
    unittest.main()
