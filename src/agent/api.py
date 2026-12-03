"""Local HTTP and WebSocket interface for text, uploaded audio and PCM audio chunks."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import tempfile
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from hmac import compare_digest
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import UUID, uuid4

import psycopg
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, WebSocket
from pydantic import BaseModel
from typing import Literal

from src.agent.asr import ParakeetTranscriber
from src.agent.errors import AgentError
from src.agent.live_system import LiveSystemAgent, ModelConfig, _safe_external_text
from src.agent.mcp_gateway import MCPCallError, MCPMemoryAdapter, LiveMCPGateway
from src.agent.remote_asr import RemoteASRError, transcribe_nemo_speech_cpp
from src.tools.live_backend import LiveTools, init_live_db

ROOT = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger(__name__)
load_dotenv(ROOT / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Prepare schema and keep both MCP stdio sessions alive for this API process."""
    if dsn := os.getenv("DATABASE_URL"):
        await asyncio.to_thread(init_live_db, dsn)
        gateway = LiveMCPGateway(dsn)
        await asyncio.to_thread(gateway.start)
        _app.state.mcp_gateway = gateway
        try:
            yield
        finally:
            await asyncio.to_thread(gateway.close)
    else:
        yield


app = FastAPI(title="Live Telesales Agent", lifespan=lifespan)
_ASR_LOCK = Lock()


def _gateway() -> LiveMCPGateway:
    gateway = getattr(app.state, "mcp_gateway", None)
    if gateway is None:
        raise MCPCallError("MCP_NOT_STARTED")
    return gateway


def _authorize(token: str | None) -> None:
    expected = os.getenv("AGENT_API_TOKEN", "")
    if not expected or not token or not compare_digest(token, expected):
        raise HTTPException(401, "Invalid API token")


def _authorize_staff(token: str | None) -> None:
    expected = os.getenv("STAFF_API_TOKEN", "")
    if (not expected or expected == os.getenv("AGENT_API_TOKEN", "") or
            not token or not compare_digest(token, expected)):
        raise HTTPException(401, "Invalid staff token")


def _validate_profile_config(config: str) -> None:
    expected = os.getenv("APP_MEMORY_CONFIG")
    if expected and config != expected:
        raise HTTPException(400, "Configuration does not match this API profile")


@app.get("/eval/environment")
def evaluation_environment(x_agent_token: str | None = Header(None)):
    """Expose non-secret fingerprints so a paired runner can reject shared DBs."""
    _authorize(x_agent_token)
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        identity = conn.execute(
            "SELECT current_database(), inet_server_addr()::text, inet_server_port()"
        ).fetchone()
        products = conn.execute(
            "SELECT sku,name,price_vnd,stock_qty,price_as_of,stock_as_of "
            "FROM live_products ORDER BY sku"
        ).fetchall()
        live_calls = conn.execute("SELECT count(*) FROM live_calls").fetchone()[0]
        live_turns = conn.execute("SELECT count(*) FROM live_turns").fetchone()[0]
        imported_customers = conn.execute(
            "SELECT count(*) FROM live_import_customers").fetchone()[0]
        memory_sessions = conn.execute(
            "SELECT count(*) FROM memory.sessions").fetchone()[0]
        active_rag = conn.execute(
            "SELECT a.corpus_version, c.manifest->>'space_id', "
            "EXISTS(SELECT 1 FROM rag.dense_corpora d "
            "WHERE d.corpus_version=a.corpus_version "
            "AND d.space_id=c.manifest->>'space_id') "
            "FROM rag.active_corpus a JOIN rag.corpora c "
            "ON c.corpus_version=a.corpus_version").fetchone()
    def digest(value):
        return hashlib.sha256(
            json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
        ).hexdigest()
    provider = os.getenv("LLM_PROVIDER", "openai").lower()
    model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite") if provider == "gemini" else (
        os.getenv("OPENAI_MODEL", "gpt-6-luna"))
    policy_files = sorted((ROOT / "policy").glob("*.md"))
    return {"database_name": identity[0],
            "runtime_profile": os.getenv("APP_PROFILE"),
            "m1_eval_mode": os.getenv("M1_EVAL_MODE") == "1",
            "database_fingerprint": digest(identity),
            "catalog_fingerprint": digest(products), "catalog_count": len(products),
            "live_call_count": live_calls, "live_turn_count": live_turns,
            "imported_customer_count": imported_customers,
            "memory_session_count": memory_sessions,
            "rag_corpus_version": active_rag[0] if active_rag else None,
            "rag_space_id": active_rag[1] if active_rag else None,
            "rag_dense_ready": bool(active_rag[2]) if active_rag else False,
            "model_provider": provider, "model_id": model,
            "business_date_mode": "scenario" if os.getenv("M1_EVAL_MODE") == "1"
            else "wall_clock",
            "policy_source_fingerprint": digest([
                (path.name, hashlib.sha256(path.read_bytes()).hexdigest())
                for path in policy_files])}


class TextTurn(BaseModel):
    phone: str
    text: str
    provider: str | None = None
    model_id: str | None = None
    call_id: str | None = None
    request_id: UUID | None = None
    input_mode: Literal["text", "asr_transcript", "chat_teencode"] = "text"
    confirm_order: bool = False
    delivery_address: str | None = None
    config: str = "full"
    tts_enabled: bool = False
    tts_region: str = "bac"
    tts_gender: str = "f"


class StaffFeedback(BaseModel):
    phone: str
    call_id: str
    turn: int
    rating: int
    note: str = ""


class EndCall(BaseModel):
    phone: str
    call_id: str
    config: str = "full"


class StartSession(BaseModel):
    phone: str
    config: str = "full"
    channel: str = "chat"
    call_id: str | None = None
    call_date: date | None = None


@app.get("/handoffs")
def list_handoffs(status: str = "pending", x_staff_token: str | None = Header(None)):
    _authorize_staff(x_staff_token)
    if status not in {"pending", "accepted", "resolved"}:
        raise HTTPException(400, "Invalid handoff status")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        rows = conn.execute("""
            SELECT h.handoff_id::text,h.call_id::text,h.reason,h.status,h.created_at,
                   c.customer_id,c.phone,customer.name,c.channel
            FROM live_handoffs h JOIN live_calls c ON c.call_id=h.call_id
            LEFT JOIN live_customers customer ON customer.customer_id=c.customer_id
            WHERE h.status=%s ORDER BY h.created_at DESC LIMIT 30
        """, (status,)).fetchall()
        tickets = []
        for row in rows:
            recent = conn.execute("""
                SELECT customer_text,agent_text FROM live_turns
                WHERE call_id=%s ORDER BY turn_no DESC LIMIT 1
            """, (row[1],)).fetchone()
            summary = ("Khách: " + _safe_external_text(recent[0])[:300] +
                       " | Agent: " + _safe_external_text(recent[1])[:300]) if recent else \
                      "Chưa có lượt hội thoại được lưu."
            next_action = "Nhân viên xem yêu cầu và xác minh bước xử lý tiếp theo."
            brief = {
                "customer_phone": row[6],
                "customer_name": row[7],
                "customer_id": row[5],
                "channel": "web_chat" if row[8] == "chat" else "other",
                "escalation_reason": (
                    "khach_yeu_cau_gap_nguoi"
                    if "yêu cầu gặp nhân viên" in row[2].casefold() else "khac"
                ),
                "escalation_reason_detail": _safe_external_text(row[2])[:500],
                "conversation_summary": summary[:800],
                "product_advised": None,
                "price_quoted_vnd": None,
                "facts_confirmed": {},
                "open_questions": [],
                "next_action": next_action,
                "history_refs": [],
                "generated_at": row[4].isoformat(),
            }
            tickets.append({"ticket_id": row[0], "session_id": row[1],
                            "reason": _safe_external_text(row[2])[:500],
                            "status": row[3], "created_at": row[4].isoformat(),
                            "customer_id": row[5], "customer_name": row[7],
                            "conversation_summary": summary,
                            "next_action": next_action, "handoff_brief": brief})
    return {"tickets": tickets}


def _change_handoff_status(ticket_id: str, expected: str, target: str,
                           token: str | None) -> dict:
    _authorize_staff(token)
    try:
        ticket_id = str(UUID(ticket_id))
    except ValueError:
        raise HTTPException(400, "Invalid ticket_id") from None
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        row = conn.execute("""
            UPDATE live_handoffs SET status=%s
            WHERE handoff_id=%s AND status=%s RETURNING handoff_id::text,call_id::text
        """, (target, ticket_id, expected)).fetchone()
        if not row:
            raise HTTPException(409, "Handoff status changed or ticket not found")
    return {"ticket_id": row[0], "session_id": row[1], "status": target}


@app.post("/handoffs/{ticket_id}/accept")
def accept_handoff(ticket_id: str, x_staff_token: str | None = Header(None)):
    return _change_handoff_status(ticket_id, "pending", "accepted", x_staff_token)


@app.post("/handoffs/{ticket_id}/resolve")
def resolve_handoff(ticket_id: str, x_staff_token: str | None = Header(None)):
    return _change_handoff_status(ticket_id, "accepted", "resolved", x_staff_token)


def _opening_message(profile: dict | None, brief: dict) -> tuple[str, str]:
    who = "bạn"
    if profile:
        title = profile.get("honorific") or ""
        name = profile.get("name") or ""
        who = " ".join(part for part in (title, name) if part) or "bạn"
    if brief.get("summary"):
        return ("continue_consultation",
                f"Chào {who}, tôi là trợ lý AI MemoriCall. "
                "Mình tiếp tục nội dung đã trao đổi lần trước chứ ạ?")
    return ("new_customer", f"Chào {who}, tôi là trợ lý AI MemoriCall. "
            "Bạn cần hỗ trợ thông tin gì ạ?")


@app.post("/sessions/start")
def start_session(item: StartSession, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    _validate_profile_config(item.config)
    if not re.fullmatch(r"0[0-9]{9}", item.phone) or item.config not in {
        "full", "baseline_no_memory"
    } or item.channel not in {"chat", "voice"}:
        raise HTTPException(400, "Invalid session request")
    if item.call_date is not None and os.getenv("M1_EVAL_MODE") != "1":
        raise HTTPException(400, "Scenario call_date is only accepted in evaluation mode")
    call_date = item.call_date or date.today()
    try:
        call_id = str(UUID(item.call_id)) if item.call_id else str(uuid4())
    except ValueError:
        raise HTTPException(400, "Invalid call_id") from None
    context = customer_context(item.phone, call_id=call_id, config=item.config,
                               x_agent_token=x_agent_token)
    dsn = os.getenv("DATABASE_URL")
    profile = context["customer_profile"]
    with psycopg.connect(dsn) as conn:
        conn.execute("""
            INSERT INTO live_calls(call_id,customer_id,phone,channel,call_date)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT(call_id) DO NOTHING
        """, (call_id, profile["customer_id"] if profile else None,
              item.phone, item.channel, call_date))
        row = conn.execute("SELECT phone,customer_id,ended_at,call_date,channel "
                           "FROM live_calls WHERE call_id=%s",
                           (call_id,)).fetchone()
        if (row[0] != item.phone or
                row[1] != (profile["customer_id"] if profile else None) or
                row[2] is not None or row[3] != call_date or row[4] != item.channel):
            raise HTTPException(409, "Session unavailable")
    strategy, opening = _opening_message(profile, context["call_brief"])
    return {"session_id": call_id, "call_id": call_id,
            "customer_id": profile["customer_id"] if profile else None,
            "customer_profile": profile, "is_returning_customer": bool(context["call_brief"]["summary"]),
            "call_brief": context["call_brief"], "opening_strategy": strategy,
            "opening_message": opening,
            "execution_trace": context["execution_trace"]}


@app.post("/call/end")
def end_call(item: EndCall, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    _validate_profile_config(item.config)
    if not re.fullmatch(r"0[0-9]{9}", item.phone) or item.config not in {
        "full", "baseline_no_memory"
    }:
        raise HTTPException(400, "Invalid call")
    try:
        call_id = str(UUID(item.call_id))
    except ValueError:
        raise HTTPException(400, "Invalid call_id") from None
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT phone,customer_id FROM live_calls WHERE call_id=%s",
                           (call_id,)).fetchone()
        if not row or row[0] != item.phone:
            raise HTTPException(404, "Call not found")
    working = None
    if item.config == "full":
        try:
            working = MCPMemoryAdapter(_gateway(), call_id, item.phone, row[1]).close()
        except MCPCallError:
            raise HTTPException(503, AgentError(
                code="MCP_UNAVAILABLE", source="mcp", retryable=True,
                message="Chưa đóng được bộ nhớ cuộc gọi. Vui lòng thử lại.",
            ).model_dump()) from None
    with psycopg.connect(dsn) as conn:
        conn.execute("UPDATE live_calls SET ended_at=coalesce(ended_at,now()) WHERE call_id=%s",
                     (call_id,))
    return {"status": "closed", "working_state": {
        "revision": working.get("revision"), "status": working.get("status")
    } if working else None}


@app.get("/context")
def customer_context(phone: str, call_id: str | None = None, config: str = "full",
                     x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    _validate_profile_config(config)
    if not re.fullmatch(r"0[0-9]{9}", phone) or config not in {
        "full", "baseline_no_memory"
    }:
        raise HTTPException(400, "Invalid context request")
    try:
        current_call = str(UUID(call_id)) if call_id else None
    except ValueError:
        raise HTTPException(400, "Invalid call_id") from None
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    memory_info: dict = {}
    if config == "full":
        try:
            memory_info = _gateway().call("memory", "memory_preview", {
                "phone": phone, "exclude_session_id": current_call,
            })
            if memory_info.get("error"):
                raise MCPCallError("MCP_MEMORY_PREVIEW_REJECTED")
        except MCPCallError:
            raise HTTPException(503, AgentError(
                code="MCP_UNAVAILABLE", source="mcp", retryable=True,
                message="Chưa tải được Call Brief. Vui lòng thử lại.",
            ).model_dump()) from None
    with psycopg.connect(dsn) as conn:
        safe_customer_id = LiveTools(dsn, phone, current_call or str(uuid4())).customer_id(conn)
        import_ids = conn.execute("""
            SELECT array_agg(DISTINCT import_customer_id) FROM live_calls
            WHERE phone=%s AND import_customer_id IS NOT NULL
        """, (phone,)).fetchone()[0] or []
        unique_identity = (safe_customer_id is not None and len(import_ids) <= 1 and
                           memory_info.get("status") != "ambiguous")
        customer = None
        if unique_identity:
            customer = conn.execute("""
                SELECT customer_id,name FROM live_customers WHERE phone=%s
            """, (phone,)).fetchone()
        if customer and (customer[0] != safe_customer_id or
                         (import_ids and customer[0] != import_ids[0]) or
                         (memory_info.get("customer_id") and
                          customer[0] != memory_info["customer_id"])):
            customer = None
        unique_identity = unique_identity and customer is not None
        if config == "baseline_no_memory":
            rows = conn.execute("""
                SELECT c.call_id::text,c.channel,t.created_at,t.customer_text,t.agent_text
                FROM live_turns t JOIN live_calls c ON c.call_id=t.call_id
                WHERE c.phone=%s AND c.call_id=%s::uuid AND %s::boolean
                ORDER BY t.created_at DESC LIMIT 12
            """, (phone, current_call, unique_identity)).fetchall()
        else:
            rows = []
    facts = (memory_info.get("profile_facts", {})
             if unique_identity and config == "full" else {})
    turns = (memory_info.get("timeline", []) if unique_identity and config == "full"
             else [{"call_id": r[0], "channel": r[1], "at": r[2].isoformat(),
                    "customer": _safe_external_text(r[3])[:600],
                    "agent": _safe_external_text(r[4])[:600]} for r in rows])
    previous = memory_info.get("previous") if customer and config == "full" else None
    summary = _safe_external_text(previous["summary"])[:800] if previous else None
    outcome = previous["outcome"] if previous else None
    next_action = {
        "hen_goi_lai": "Liên hệ lại theo lịch hẹn và xác nhận nhu cầu hiện tại.",
        "chot_don": "Kiểm tra trạng thái đơn hàng và nhu cầu hỗ trợ tiếp theo.",
    }.get(outcome, "Xác nhận nhu cầu hiện tại và tiếp nối nội dung đã trao đổi."
          if previous else "Xác nhận nhu cầu của khách để bắt đầu tư vấn.")
    return {"is_returning": bool(previous), "profile_facts": facts,
            "customer_profile": {"customer_id": customer[0], "name": customer[1],
                                 "honorific": memory_info.get("honorific")} if customer else None,
            "call_brief": {"last_contact": previous["date"] if previous else None,
                           "summary": summary, "next_action": next_action,
                           "last_customer_message": turns[0]["customer"] if turns else None},
            "timeline": turns,
            "execution_trace": ([{"name": "memory_preview", "transport": "mcp",
                                  "mcp_server": "memory", "mcp_tool": "memory_preview",
                                  "status": "ok"}]
                                if config == "full" else [])}


@app.post("/feedback")
def staff_feedback(item: StaffFeedback, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    if item.rating not in (-1, 1) or item.turn < 1 or len(item.note) > 500:
        raise HTTPException(400, "Invalid feedback")
    try:
        call_id = str(UUID(item.call_id))
    except ValueError:
        raise HTTPException(400, "Invalid call_id") from None
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        row = conn.execute("SELECT 1 FROM live_calls WHERE call_id=%s AND phone=%s",
                           (call_id, item.phone)).fetchone()
        if not row:
            raise HTTPException(404, "Call not found")
        row = conn.execute("SELECT 1 FROM live_turns WHERE call_id=%s AND turn_no=%s",
                           (call_id, item.turn)).fetchone()
        if not row:
            raise HTTPException(404, "Turn not found")
        conn.execute("""
            INSERT INTO live_feedback(call_id,turn_no,rating,note) VALUES(%s,%s,%s,%s)
            ON CONFLICT(call_id,turn_no) DO UPDATE SET rating=excluded.rating,
                note=excluded.note,created_at=now()
        """, (call_id, item.turn, item.rating, item.note))
    return {"status": "recorded", "call_id": call_id, "turn": item.turn}


@lru_cache(maxsize=1)
def _asr() -> ParakeetTranscriber:
    path = Path(os.getenv("PARAKEET_MODEL_PATH", str(
        ROOT / "models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo"
    )))
    return ParakeetTranscriber(path)


def _transcribe(path: Path) -> str:
    backend = os.getenv("ASR_BACKEND", "local_nemo").lower()
    if backend == "nemo_speech_cpp":
        return transcribe_nemo_speech_cpp(path)
    if backend != "local_nemo":
        raise RemoteASRError("ASR_BACKEND must be local_nemo or nemo_speech_cpp")
    with _ASR_LOCK:
        return _asr().transcribe(path)


def _mp3_to_wav(path: Path) -> Path:
    """Decode a bounded upload to mono PCM16 WAV for either ASR backend."""
    from math import gcd

    import soundfile as sf
    from scipy.signal import resample_poly

    info = sf.info(path)
    if not 0 < info.duration <= 300 or info.samplerate < 1:
        raise ValueError("Invalid or overlong audio")
    samples, rate = sf.read(path, dtype="float32", always_2d=True)
    mono = samples.mean(axis=1)
    if rate != 16000:
        divisor = gcd(rate, 16000)
        mono = resample_poly(mono, 16000 // divisor, rate // divisor)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as output:
        wav_path = Path(output.name)
    try:
        sf.write(wav_path, mono, 16000, subtype="PCM_16")
        return wav_path
    except Exception:
        wav_path.unlink(missing_ok=True)
        raise


def _run(phone: str, text: str, provider: str | None, call_id: str | None,
         mode: str, confirmed: bool = False, address: str | None = None,
         config: str = "full", tts_enabled: bool = False,
         tts_region: str = "bac", tts_gender: str = "f",
         request_id: str | None = None, model_id: str | None = None):
    _validate_profile_config(config)
    started_at = perf_counter()
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    try:
        channel = "chat"
        if call_id:
            with psycopg.connect(dsn) as conn:
                session = conn.execute(
                    "SELECT phone,channel,ended_at FROM live_calls WHERE call_id=%s",
                    (call_id,),
                ).fetchone()
            if session:
                if session[0] != phone or session[2] is not None:
                    raise ValueError("Session unavailable")
                channel = session[1]
        agent = LiveSystemAgent(dsn, ModelConfig.from_env(provider, model_id), phone,
                                call_id=call_id, channel=channel, config=config,
                                mcp_gateway=_gateway())
        result = agent.run_turn(text, input_mode=mode, confirm_order=confirmed,
                                delivery_address=address, started_at=started_at,
                                request_id=request_id)
        if tts_enabled and os.getenv("TTS_ENABLED", "true").lower() == "true":
            try:
                from src.agent.tts import synthesize

                result["tts_wav_base64"] = base64.b64encode(
                    synthesize(result["agent_text"], region=tts_region, gender=tts_gender)
                ).decode("ascii")
                result["tts_voice"] = {"region": tts_region, "gender": tts_gender}
                # This TTS backend returns a complete WAV, so this is when
                # the first playable audio becomes available to the client.
                result["metrics"]["voice_ttfa_ms"] = round((perf_counter() - started_at) * 1000)
            except (ImportError, RuntimeError, ValueError, OSError):
                result["tts_wav_base64"] = None
                result["tts_error"] = "TTS_UNAVAILABLE"
        else:
            result["tts_wav_base64"] = None
        return result
    except ValueError as exc:
        if str(exc) == "SESSION_HANDED_OFF":
            raise HTTPException(409, AgentError(
                code="SESSION_HANDED_OFF", source="session", retryable=False,
                message="Cuộc gọi đang được nhân viên tiếp nhận.",
            ).model_dump()) from None
        raise HTTPException(400, str(exc)) from None
    except psycopg.Error:
        raise HTTPException(503, AgentError(
            code="DATABASE_UNAVAILABLE", source="database", retryable=False,
            message="Chưa xác nhận được trạng thái xử lý lượt này. Vui lòng kiểm tra trước khi gửi lại.",
            execution_state="unknown",
        ).model_dump()) from None
    except MCPCallError:
        raise HTTPException(503, AgentError(
            code="MCP_UNAVAILABLE", source="mcp", retryable=True,
            message="Công cụ hoặc bộ nhớ đang mất kết nối. Vui lòng thử lại sau.",
            execution_state="unknown",
        ).model_dump()) from None
    except (RuntimeError, httpx.HTTPError) as exc:
        match = re.search(r"LLM API HTTP (\d{3})", str(exc))
        safe_error = ("upstream_http_" + match.group(1)) if match else type(exc).__name__
        if match:
            labels = re.findall(
                r"(?:code|type|param|category)=([A-Za-z0-9_.\[\]-]{1,80})",
                str(exc))
            if labels:
                safe_error += "_" + "_".join(labels)
        LOGGER.warning("agent_provider_failure config=%s provider=%s error=%s",
                       config, os.getenv("LLM_PROVIDER", "openai"), safe_error)
        raise HTTPException(502, AgentError(
            code="AGENT_UNAVAILABLE", source="provider", retryable=True,
            message="Chưa thể xử lý lượt này. Vui lòng thử lại hoặc chuyển nhân viên.",
        ).model_dump()) from None


@app.post("/turn/text")
def text_turn(request: TextTurn, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    return _run(request.phone, request.text, request.provider, request.call_id,
                request.input_mode, request.confirm_order, request.delivery_address, request.config,
                request.tts_enabled, request.tts_region, request.tts_gender,
                str(request.request_id) if request.request_id else None,
                model_id=request.model_id)


@app.post("/turn/audio")
async def audio_turn(phone: str = Form(...), audio: UploadFile = File(...),
                     provider: str | None = Form(None), call_id: str | None = Form(None),
                     model_id: str | None = Form(None),
                     request_id: UUID | None = Form(None),
                     config: str = Form("full"), tts_enabled: bool = Form(False),
                     tts_region: str = Form("bac"), tts_gender: str = Form("f"),
                     x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    audio_started_at = perf_counter()
    suffix = Path(audio.filename or "").suffix.lower()
    content_type = (audio.content_type or "").lower()
    if ((suffix == ".wav" and content_type not in {
            "audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"}) or
        (suffix == ".mp3" and content_type not in {
            "audio/mpeg", "audio/mp3", "application/octet-stream"}) or
            suffix not in {".wav", ".mp3"}):
        raise HTTPException(415, "Upload a WAV or MP3 file")
    data = await audio.read(30 * 1024 * 1024 + 1)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(413, "Audio exceeds 30 MB")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp:
        temp.write(data)
        path = Path(temp.name)
    asr_path = path
    try:
        if suffix == ".mp3":
            try:
                asr_path = await asyncio.to_thread(_mp3_to_wav, path)
            except ImportError:
                raise HTTPException(503, AgentError(
                    code="ASR_DECODER_UNAVAILABLE", source="asr", retryable=False,
                    message="Backend chưa có bộ giải mã MP3. Vui lòng tải WAV.",
                ).model_dump()) from None
            except (ValueError, RuntimeError, OSError):
                raise HTTPException(422, AgentError(
                    code="ASR_INVALID_AUDIO", source="asr", retryable=False,
                    message="Tệp âm thanh không hợp lệ hoặc dài quá 5 phút.",
                ).model_dump()) from None
        transcript = await asyncio.to_thread(_transcribe, asr_path)
        if not transcript.strip():
            raise HTTPException(422, AgentError(
                code="ASR_EMPTY_TRANSCRIPT", source="asr", retryable=False,
                message="Chưa nghe rõ nội dung. Vui lòng ghi âm lại.",
            ).model_dump())
        result = await asyncio.to_thread(_run, phone, transcript, provider, call_id,
                                         "audio_file", False, None, config,
                                         tts_enabled, tts_region, tts_gender,
                                         str(request_id) if request_id else None,
                                         model_id=model_id)
        if result.get("tts_wav_base64"):
            result["metrics"]["voice_ttfa_ms"] = round((perf_counter() - audio_started_at) * 1000)
        result["asr"] = {"backend": os.getenv("ASR_BACKEND", "local_nemo"),
                         "model": os.getenv("NEMO_SPEECH_CPP_MODEL", "")
                         if os.getenv("ASR_BACKEND") == "nemo_speech_cpp" else _asr().model_id,
                         "transcript": result["customer_text"]}
        return result
    except RemoteASRError:
        raise HTTPException(502, AgentError(
            code="ASR_UNAVAILABLE", source="asr", retryable=True,
            message="Chưa nhận dạng được giọng nói. Vui lòng thử lại.",
        ).model_dump()) from None
    finally:
        if asr_path != path:
            asr_path.unlink(missing_ok=True)
        path.unlink(missing_ok=True)


@app.websocket("/turn/stream")
async def stream_turn(socket: WebSocket):
    """Receive PCM16 chunks through Pipecat; 'end' finalizes one utterance."""
    from src.agent.voice_pipeline import run_pcm_stream

    await socket.accept()
    try:
        meta = await socket.receive_json()
        _authorize(meta.get("token"))
        phone, provider, call_id = meta["phone"], meta.get("provider"), meta.get("call_id")
        model_id = meta.get("model_id")
        config = meta.get("config", "full")
        request_id = str(UUID(meta["request_id"])) if meta.get("request_id") else None
        async def audio_chunks():
            while True:
                message = await socket.receive()
                if message.get("bytes") is not None:
                    yield message["bytes"]
                elif message.get("text") == "end":
                    return
                else:
                    raise ValueError("Expected PCM16 bytes or end")

        result = await run_pcm_stream(
            audio_chunks(), _transcribe,
            lambda transcript: _run(phone, transcript, provider, call_id,
                                    "audio_stream", False, None, config,
                                    request_id=request_id, model_id=model_id),
        )
        await socket.send_json(result)
    except Exception as exc:
        await socket.send_json({"error": type(exc).__name__})
    finally:
        await socket.close()
