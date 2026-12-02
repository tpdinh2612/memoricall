"""MCP adapter over the live, identity-bound PostgreSQL Memory service."""

from __future__ import annotations

import os
import re
from pathlib import Path
from uuid import UUID

import psycopg


def _project_facts(raw: dict) -> dict[str, str]:
    """Expose only the same narrow, non-PII slots used by the live agent."""
    safe: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(value, str):
            continue
        if key == "room_area_m2" and value.isascii() and value.isdigit() and 1 <= int(value) <= 999:
            safe[key] = value
        elif key == "budget_vnd" and re.fullmatch(r"[0-9]{1,12}", value):
            safe[key] = value
        elif key == "size" and re.fullmatch(r"[A-Za-z0-9]{1,4}", value):
            safe[key] = value
        elif key == "sku" and re.fullmatch(r"SKU-[A-Za-z0-9-]{2,40}", value):
            safe[key] = value
        elif key == "color" and value in {"trắng", "đen", "đỏ", "xanh", "hồng", "vàng"}:
            safe[key] = value
    return safe


def _bound_call(dsn: str, call_id: str, expected_phone: str,
                expected_customer_id: str | None, *, allow_ended: bool = False) -> tuple[str | None, str | None]:
    try:
        call_id = str(UUID(call_id))
    except ValueError:
        return None, "invalid_call_id"
    with psycopg.connect(dsn) as conn:
        row = conn.execute(
            "SELECT phone,customer_id,ended_at FROM live_calls WHERE call_id=%s", (call_id,)
        ).fetchone()
    if not row:
        return None, "call_not_found"
    if row[0] != expected_phone or row[1] != expected_customer_id:
        return None, "identity_mismatch"
    if row[2] is not None and not allow_ended:
        return None, "call_ended"
    return row[0], None


def _call_context(dsn: str, call_id: str) -> tuple[object, str]:
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT call_date,channel FROM live_calls WHERE call_id=%s",
                           (call_id,)).fetchone()
    if not row:
        raise ValueError("call_not_found")
    return row[0], row[1]


def create_server():
    from mcp.server import MCPServer

    from src.contracts.events import MemoryEvent
    from src.agent.live_memory import LIVE_NAMESPACE, LiveMemory
    from src.memory.database import SeedStore
    from src.memory.models import IdentityRequest
    from src.memory.privacy import redact_text, require_safe
    from src.memory.repository import MemoryRepository

    server = MCPServer("btc-memory")

    @server.tool()
    def memory_ping() -> dict:
        """Report MCP server availability without a database read."""
        return {"server": "btc-memory", "status": "ready"}

    @server.tool()
    def memory_preview(phone: str, exclude_session_id: str | None = None) -> dict:
        """Resolve one phone and return a redacted prior-session preview for the API UI."""
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            return {"error": "database_unconfigured"}
        identity = IdentityRequest(namespace=LIVE_NAMESPACE, phone=phone)
        resolved = SeedStore(dsn).resolve(identity)
        if resolved.status != "resolved" or not resolved.customer_id:
            return {"status": resolved.status, "customer_id": None,
                    "honorific": None, "previous": None,
                    "profile_facts": {}, "timeline": []}
        with psycopg.connect(dsn) as conn:
            profile = conn.execute("""
                SELECT honorific FROM memory.customers
                WHERE namespace_id=%s AND customer_id=%s
            """, (LIVE_NAMESPACE.namespace_id, resolved.customer_id)).fetchone()
            row = conn.execute("""
                SELECT session_id,call_date,summary,outcome FROM memory.sessions
                WHERE namespace_id=%s AND customer_id=%s AND summary IS NOT NULL
                  AND session_id<>coalesce(%s,'')
                ORDER BY call_date DESC,ended_at DESC NULLS LAST,
                         started_at DESC NULLS LAST LIMIT 1
            """, (LIVE_NAMESPACE.namespace_id, resolved.customer_id,
                  exclude_session_id)).fetchone()
            owners = conn.execute("""
                SELECT count(DISTINCT import_customer_id) FROM live_calls
                WHERE phone=%s AND import_customer_id IS NOT NULL
            """, (phone,)).fetchone()[0]
            unique_identity = owners <= 1
            facts = _project_facts(dict(conn.execute(
                "SELECT fact_key,fact_value FROM live_customer_facts WHERE phone=%s",
                (phone,),
            ).fetchall())) if unique_identity else {}
            turns = conn.execute("""
                SELECT c.call_id::text,c.channel,t.created_at,t.customer_text,t.agent_text
                FROM live_turns t JOIN live_calls c ON c.call_id=t.call_id
                WHERE c.phone=%s AND c.customer_id=%s AND %s::boolean
                ORDER BY t.created_at DESC LIMIT 12
            """, (phone, resolved.customer_id, unique_identity)).fetchall()
            fallback = None
            if row is None and unique_identity:
                fallback = conn.execute("""
                    SELECT c.started_at::date,t.customer_text FROM live_calls c
                    JOIN LATERAL (
                        SELECT customer_text FROM live_turns
                        WHERE call_id=c.call_id ORDER BY turn_no DESC LIMIT 1
                    ) t ON true
                    WHERE c.phone=%s AND c.customer_id=%s
                      AND (%s::uuid IS NULL OR c.call_id<>%s::uuid)
                    ORDER BY c.started_at DESC LIMIT 1
                """, (phone, resolved.customer_id, exclude_session_id,
                      exclude_session_id)).fetchone()
        previous = ({"session_id": row[0], "date": row[1].isoformat(),
                     "summary": redact_text(row[2])[:800], "outcome": row[3]}
                    if row else None)
        if previous is None and fallback:
            previous = {"date": fallback[0].isoformat(),
                        "summary": "Khách hỏi: " + redact_text(fallback[1])[:700],
                        "outcome": None}
        return {"status": "resolved", "customer_id": resolved.customer_id,
                "honorific": profile[0] if profile else None,
                "previous": previous, "profile_facts": facts,
                "timeline": [{"call_id": turn[0], "channel": turn[1],
                              "at": turn[2].isoformat(),
                              "customer": redact_text(turn[3])[:600],
                              "agent": redact_text(turn[4])[:600]}
                             for turn in turns]}

    @server.tool()
    def memory_call_brief(
        call_id: str,
        expected_phone: str,
        expected_customer_id: str | None = None,
    ) -> dict:
        """Read Memory for an existing live call; phone and namespace come from the server."""
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            return {"error": "database_unconfigured"}
        phone, error = _bound_call(dsn, call_id, expected_phone, expected_customer_id)
        if error:
            return {"error": error}
        if expected_customer_id is None:
            return {"working_state": {}, "recent_episodes": [], "is_returning": False,
                    "history": [], "profile_facts": {},
                    "memory_skipped": "customer_unresolved"}
        call_date, channel = _call_context(dsn, str(UUID(call_id)))
        working, episodes = LiveMemory(dsn, phone, str(UUID(call_id)),
                                       call_date, channel).read()
        with psycopg.connect(dsn) as conn:
            owners = conn.execute("""
                SELECT count(DISTINCT import_customer_id) FROM live_calls
                WHERE phone=%s AND import_customer_id IS NOT NULL
            """, (phone,)).fetchone()[0]
            allow_history = owners <= 1
            rows = conn.execute("""
                SELECT t.customer_text,t.agent_text,t.created_at FROM live_turns t
                JOIN live_calls c ON c.call_id=t.call_id
                WHERE c.call_id=%s OR (c.phone=%s AND c.customer_id=%s AND %s::boolean)
                ORDER BY t.created_at DESC LIMIT 8
            """, (call_id, phone, expected_customer_id, allow_history)).fetchall()
            facts = _project_facts(dict(conn.execute(
                "SELECT fact_key,fact_value FROM live_customer_facts WHERE phone=%s",
                (phone,),
            ).fetchall())) if allow_history else {}
        history = [{"customer": redact_text(row[0])[:600],
                    "agent": redact_text(row[1])[:600],
                    "at": row[2].isoformat()} for row in reversed(rows)]
        latest = episodes[0] if episodes else None
        brief = {
            "last_contact": latest["date"] if latest else None,
            "summary": latest["summary"] if latest else None,
            "next_action": (
                "Xác nhận nhu cầu hiện tại và tiếp nối nội dung đã trao đổi."
                if latest else "Xác nhận nhu cầu của khách để bắt đầu tư vấn."
            ),
        }
        return {"working_state": working, "recent_episodes": episodes[:3],
                "history": history, "profile_facts": facts,
                "is_returning": bool(episodes), "call_brief": brief}

    @server.tool()
    def memory_observe_turn(call_id: str, expected_phone: str,
                            expected_customer_id: str | None, turn: int,
                            text: str, intent: str, input_mode: str,
                            facts: dict[str, str] | None = None) -> dict:
        """Write one redacted observation for a bound, open live call."""
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            return {"error": "database_unconfigured"}
        phone, error = _bound_call(dsn, call_id, expected_phone, expected_customer_id)
        if error:
            return {"error": error}
        if expected_customer_id is None:
            return {"working_state": {}, "memory_skipped": "customer_unresolved"}
        if turn < 1 or len(text) > 4000 or input_mode not in {
            "text", "audio_file", "audio_stream", "microphone"
        }:
            return {"error": "invalid_observation"}
        try:
            require_safe(text)
        except ValueError:
            return {"error": "unsafe_observation"}
        if facts and _project_facts(facts) != facts:
            return {"error": "invalid_facts"}
        call_date, channel = _call_context(dsn, str(UUID(call_id)))
        state = LiveMemory(dsn, phone, str(UUID(call_id)), call_date, channel).observe(
            turn, text, intent, "audio" if input_mode.startswith("audio") or
            input_mode == "microphone" else "text"
        )
        memory_writes = []
        with psycopg.connect(dsn) as conn:
            for key, value in (facts or {}).items():
                prior = conn.execute("""
                    SELECT fact_value FROM live_customer_facts
                    WHERE phone=%s AND fact_key=%s
                """, (phone, key)).fetchone()
                conn.execute("""
                    INSERT INTO live_customer_facts
                        (phone,fact_key,fact_value,source_call_id,source_turn_no)
                    VALUES(%s,%s,%s,%s,%s)
                    ON CONFLICT(phone,fact_key) DO UPDATE SET
                        fact_value=excluded.fact_value,
                        source_call_id=excluded.source_call_id,
                        source_turn_no=excluded.source_turn_no,
                        updated_at=now()
                """, (phone, key, value, str(UUID(call_id)), turn))
                memory_writes.append({
                    "key": key, "value": value,
                    "op": "supersede" if prior and prior[0] != value else "set",
                    "source": f"{call_id}#turn{turn}",
                    "customer_id": expected_customer_id,
                })
        return {"working_state": state, "memory_writes": memory_writes}

    @server.tool()
    def memory_close_call(call_id: str, expected_phone: str,
                          expected_customer_id: str | None = None) -> dict:
        """Finalize a bound call through the same live Memory policy."""
        from dotenv import load_dotenv

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            return {"error": "database_unconfigured"}
        phone, error = _bound_call(dsn, call_id, expected_phone, expected_customer_id,
                                   allow_ended=True)
        if error:
            return {"error": error}
        if expected_customer_id is None:
            return {"working_state": None, "memory_skipped": "customer_unresolved"}
        call_date, channel = _call_context(dsn, str(UUID(call_id)))
        return {"working_state": LiveMemory(dsn, phone, str(UUID(call_id)),
                                            call_date, channel).close()}

    @server.tool()
    def memory_write_event(event: dict, identity: dict | None = None) -> dict:
        """Write one validated session/observation/advice/tool/end event.

        A session_open event requires the identity request. Raw FactCommand is
        deliberately unavailable: fact promotion belongs to MemoryPolicy.
        """
        from dotenv import load_dotenv
        from pydantic import ValidationError

        from src.memory.repository import RepositoryError

        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        try:
            parsed = MemoryEvent.model_validate(event)
            binding = IdentityRequest.model_validate(identity) if identity is not None else None
            if parsed.namespace.namespace_id != LIVE_NAMESPACE.namespace_id:
                return {"status": "rejected", "code": "NAMESPACE_NOT_ALLOWED"}
            try:
                live_call_id = str(UUID(parsed.session_id))
            except ValueError:
                return {"status": "rejected", "code": "INVALID_SESSION_ID"}
            dsn = os.getenv("DATABASE_URL")
            if not dsn:
                return {"status": "rejected", "code": "DATABASE_UNCONFIGURED"}
            with psycopg.connect(dsn) as conn:
                row = conn.execute("SELECT phone,customer_id FROM live_calls WHERE call_id=%s",
                                   (live_call_id,)).fetchone()
            if (not row or row[1] is None or binding is None or binding.phone != row[0]
                    or SeedStore(dsn).resolve(binding).customer_id != row[1]):
                return {"status": "rejected", "code": "SESSION_IDENTITY_MISMATCH"}
            service = MemoryRepository(dsn)
            ack = service.write_events([parsed], identity=binding)[0]
            return ack.model_dump(mode="json")
        except (ValidationError, RepositoryError) as exc:
            return {"status": "rejected", "code": (
                str(exc) if isinstance(exc, RepositoryError) else "INVALID_CONTRACT"
            )}

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
