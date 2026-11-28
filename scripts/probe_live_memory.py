"""Exercise a live working state in a temporary database owned by this probe."""

import json
import os
from uuid import uuid4
from unittest.mock import patch

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import make_conninfo

from src.agent.live_memory import LiveMemory
from src.agent.live_memory import LIVE_NAMESPACE
from src.agent.api import EndCall, end_call
from src.agent.live_system import LiveSystemAgent, ModelConfig, NativeToolModel
from src.memory.database import SeedStore, migrate
from scripts.ingest_btc_all import apply, prepare
from src.tools.live_backend import LiveTools


def main():
    load_dotenv()
    admin_dsn = os.environ["DATABASE_URL"]
    dbname = "btc_memory_probe_" + uuid4().hex
    admin = psycopg.connect(admin_dsn, autocommit=True)
    created = False
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        created = True
        dsn = make_conninfo(admin_dsn, dbname=dbname)
        migrate(dsn)
        call_id = str(uuid4())
        memory = LiveMemory(dsn, "0990000000", call_id)
        before, episodes = memory.read()
        after = memory.observe(1, "Xin chào", "greeting", "text")
        reread, _ = memory.read()
        assert before["revision"] == 1 and episodes == []
        assert after["revision"] == 2 and reread["current_intent"] == "greeting"
        data, bundle, _ = prepare()
        SeedStore(dsn).import_seed(LIVE_NAMESPACE, bundle)
        apply(dsn, data, bundle)
        returning = LiveMemory(dsn, "0952059972", str(uuid4()))
        working, episodes = returning.read()
        assert working["customer_id"] == "C004"
        assert len(episodes) == 4
        assert all(e["summary"] for e in episodes)
        def classify(_model, context):
            assert context["active_intent"] is None
            assert len(context["recent_turns"]) > 0
            return {"normalized_query": "Xin chào", "rewritten_query": "Xin chào",
                    "intent": "greeting", "path": "fast", "entities": {}}

        with patch.object(NativeToolModel, "process_query", classify), patch.object(
            NativeToolModel, "run", side_effect=AssertionError("fast path used answer LLM")
        ):
            agent = LiveSystemAgent(dsn, ModelConfig("gemini", "gemini-2.5-flash", "fake"),
                                    "0952059972")
            result = agent.run_turn("Xin chào")
        assert result["path"] == "simple"
        assert result["working_state"]["revision"] == 2
        assert result["working_state"]["current_intent"] == "greeting"
        assert result["memory_episodes"] == 4
        with patch.dict(os.environ, {"DATABASE_URL": dsn, "AGENT_API_TOKEN": "probe-token"}):
            closed = end_call(EndCall(phone="0952059972", call_id=result["call_id"]),
                              x_agent_token="probe-token")
        assert closed["working_state"]["status"] == "closed"
        next_call = LiveMemory(dsn, "0952059972", str(uuid4()))
        _, new_episodes = next_call.read()
        assert len(new_episodes) == 5
        shared_phone = next(phone for phone, count in data["count_by_phone"].items()
                            if count > 1)
        shared = LiveSystemAgent(dsn, ModelConfig("gemini", "gemini-2.5-flash", "fake"),
                                 shared_phone)
        assert shared._retrieve()[1] == []
        _, shared_episodes = LiveMemory(dsn, shared_phone, shared.call_id).read()
        assert shared_episodes == []
        with psycopg.connect(dsn) as conn:
            assert LiveTools(dsn, shared_phone, shared.call_id).customer_id(conn) is None
        print(json.dumps({"status": "passed", "working_revision": after["revision"],
                          "current_intent": reread["current_intent"],
                          "C004_prior_episodes": len(episodes),
                          "C004_after_close_episodes": len(new_episodes),
                          "live_agent_path": result["path"],
                          "shared_phone_prior_episodes": len(shared_episodes)}))
    finally:
        if created:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(dbname)))
        admin.close()


if __name__ == "__main__":
    main()
