"""Check real provider function-call envelopes without network or database access."""

import unittest
from copy import deepcopy

from src.agent.live_system import ModelConfig, NativeToolModel, _gemini_tools, _safe_external_text
from scripts.ingest_live_data import _chunks


class ProtocolTests(unittest.TestCase):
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
