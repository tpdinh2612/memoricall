"""Verify the live LangGraph path and selective fact persistence without an API key."""

import unittest
from datetime import date
from uuid import uuid4
from unittest.mock import patch

from src.agent.live_system import LiveSystemAgent, ModelConfig, _live_facts
from src.tools.live_backend import LiveTools


class FakeConnection:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        if "SELECT phone,customer_id,ended_at FROM live_calls" in sql:
            self.row = ("0984726714", None, None)
        elif "coalesce(max(turn_no)" in sql:
            self.row = (1,)
        elif "count(DISTINCT import_customer_id)" in sql:
            self.row = (0,)
        elif "to_regclass('memory.customer_identities')" in sql:
            self.row = (False,)
        elif "SELECT customer_text,agent_text,created_at FROM live_turns" in sql:
            self.row = []
        else:
            self.row = None
        return self

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.row


class LiveGraphTests(unittest.TestCase):
    def test_graph_persists_explicit_fact_after_answer(self):
        db = FakeConnection()
        mcp_calls = []

        class FakeGateway:
            def call(self, server, tool, args):
                mcp_calls.append((server, tool, args))
                if tool == "memory_call_brief":
                    return {"working_state": {}, "recent_episodes": []}
                if tool == "memory_observe_turn":
                    return {"working_state": {"revision": 2,
                                              "current_intent": "catalog"}}
                raise AssertionError(tool)

        with patch("src.agent.live_system.init_live_db"), patch(
            "src.agent.live_system.psycopg.connect", return_value=db
        ):
            agent = LiveSystemAgent("fake-dsn", ModelConfig("openai", "gpt-6-luna", "fake"),
                                    "0984726714", mcp_gateway=FakeGateway())
            prompts = []

            def answer(prompt, call_tool):
                prompts.append(prompt)
                return "Dạ, em đã ghi nhận phòng 25 m² ạ.", []

            agent.llm.run = answer
            agent.llm.process_query = lambda context: {
                "normalized_query": context["query"],
                "rewritten_query": context["query"],
                "intent": "catalog", "path": "complex", "entities": {},
            }
            result = agent.run_turn("Phòng tôi 25 m2, số 0984726714")
        self.assertEqual(result["config"], "full")
        self.assertEqual(result["agent_text"], "Dạ, em đã ghi nhận phòng 25 m² ạ.")
        self.assertIsInstance(result["metrics"]["call_brief_loading_ms"], int)
        self.assertNotIn("0984726714", prompts[0])
        assert not any("live_customer_facts" in sql for sql, _ in db.statements)
        assert mcp_calls[-1][2]["facts"] == {"room_area_m2": "25"}
        assert [item["name"] for item in result["tool_calls"] if item.get("transport") == "mcp"] == [
            "memory_call_brief", "memory_observe_turn",
        ]
        assert any("UPDATE live_turns SET tool_trace" in sql for sql, _ in db.statements)
        self.assertEqual(_live_facts("Thôi lấy màu trắng, size L"),
                         {"size": "L", "color": "trắng"})

    def test_verified_rag_exposes_only_projected_evidence(self):
        class Result:
            warnings = []

            def model_view(self):
                return {"decision": "answerable", "reason": "verified",
                        "safe_evidence": [{"chunk_id": "DT-01#c001",
                                           "source_path": "policy/chinh-sach-doi-tra.md",
                                           "text": "Đổi trả trong thời hạn công bố."}]}

        class Service:
            def search(self, request):
                self.request = request
                return Result()

        service = Service()
        with patch.dict("os.environ", {"RAG_BACKEND": "verified"}), patch(
            "src.tools.live_backend._knowledge_service", return_value=service
        ):
            output = LiveTools("fake-dsn", "0984726714", str(uuid4())).execute(
                "policy_search", {"query": "Chính sách đổi trả?"}
            )
        self.assertEqual(output["chunks"][0]["id"], "DT-01#c001")
        self.assertEqual(service.request.call_date, date.today())

    def test_verified_rag_offers_projected_evidence_when_clarification_required(self):
        class Result:
            warnings = []

            def model_view(self):
                return {"decision": "needs_clarification", "reason": "Need product",
                        "required_tools": ["catalog.search"],
                        "safe_evidence": [{"chunk_id": "DT-01#c001",
                                           "source_path": "policy/chinh-sach-doi-tra.md",
                                           "text": "A conditional policy."}]}

        class Service:
            def search(self, request):
                return Result()

        with patch.dict("os.environ", {"RAG_BACKEND": "verified"}), patch(
            "src.tools.live_backend._knowledge_service", return_value=Service()
        ):
            output = LiveTools("fake-dsn", "0984726714", str(uuid4())).execute(
                "policy_search", {"query": "Đổi trả?"}
            )
        self.assertEqual(output["chunks"][0]["id"], "DT-01#c001")
        self.assertEqual(output["required_tools"], ["catalog.search"])


if __name__ == "__main__":
    unittest.main()
