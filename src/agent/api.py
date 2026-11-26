"""Local HTTP and WebSocket interface for text, uploaded audio and PCM audio chunks."""

from __future__ import annotations

import asyncio
import base64
import os
import re
import tempfile
from contextlib import asynccontextmanager
from functools import lru_cache
from hmac import compare_digest
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, WebSocket
from pydantic import BaseModel

from src.agent.asr import ParakeetTranscriber
from src.agent.live_system import LiveSystemAgent, ModelConfig, _safe_external_text
from src.agent.remote_asr import RemoteASRError, transcribe_nemo_speech_cpp
from src.tools.live_backend import init_live_db

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Move the one-time schema check ahead of the first customer turn."""
    if dsn := os.getenv("DATABASE_URL"):
        await asyncio.to_thread(init_live_db, dsn)
    yield


app = FastAPI(title="Live Telesales Agent", lifespan=lifespan)
_ASR_LOCK = Lock()


def _authorize(token: str | None) -> None:
    expected = os.getenv("AGENT_API_TOKEN", "")
    if not expected or not token or not compare_digest(token, expected):
        raise HTTPException(401, "Invalid API token")


class TextTurn(BaseModel):
    phone: str
    text: str
    provider: str | None = None
    call_id: str | None = None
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


@app.get("/context")
def customer_context(phone: str, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    if not re.fullmatch(r"0[0-9]{9}", phone):
        raise HTTPException(400, "Invalid phone")
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    with psycopg.connect(dsn) as conn:
        facts = dict(conn.execute(
            "SELECT fact_key,fact_value FROM live_customer_facts WHERE phone=%s", (phone,),
        ).fetchall())
        rows = conn.execute("""
            SELECT c.call_id::text,c.channel,t.created_at,t.customer_text,t.agent_text
            FROM live_turns t JOIN live_calls c ON c.call_id=t.call_id
            WHERE c.phone=%s ORDER BY t.created_at DESC LIMIT 12
        """, (phone,)).fetchall()
    turns = [{"call_id": r[0], "channel": r[1], "at": r[2].isoformat(),
              "customer": _safe_external_text(r[3])[:600],
              "agent": _safe_external_text(r[4])[:600]} for r in rows]
    return {"is_returning": bool(turns), "profile_facts": facts,
            "call_brief": {"last_contact": turns[0]["at"] if turns else None,
                           "last_customer_message": turns[0]["customer"] if turns else None},
            "timeline": turns}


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


def _run(phone: str, text: str, provider: str | None, call_id: str | None,
         mode: str, confirmed: bool = False, address: str | None = None,
         config: str = "full", tts_enabled: bool = False,
         tts_region: str = "bac", tts_gender: str = "f"):
    started_at = perf_counter()
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    try:
        agent = LiveSystemAgent(dsn, ModelConfig.from_env(provider), phone,
                                call_id=call_id, config=config)
        result = agent.run_turn(text, input_mode=mode, confirm_order=confirmed,
                                delivery_address=address, started_at=started_at)
        if tts_enabled and os.getenv("TTS_ENABLED", "true").lower() == "true":
            try:
                from src.agent.tts import synthesize

                result["tts_wav_base64"] = base64.b64encode(
                    synthesize(result["agent_text"], region=tts_region, gender=tts_gender)
                ).decode("ascii")
                result["tts_voice"] = {"region": tts_region, "gender": tts_gender}
            except (ImportError, RuntimeError, ValueError, OSError):
                result["tts_wav_base64"] = None
                result["tts_error"] = "TTS_UNAVAILABLE"
        else:
            result["tts_wav_base64"] = None
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from None


@app.post("/turn/text")
def text_turn(request: TextTurn, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    return _run(request.phone, request.text, request.provider, request.call_id,
                "text", request.confirm_order, request.delivery_address, request.config,
                request.tts_enabled, request.tts_region, request.tts_gender)


@app.post("/turn/audio")
async def audio_turn(phone: str = Form(...), audio: UploadFile = File(...),
                     provider: str | None = Form(None), call_id: str | None = Form(None),
                     config: str = Form("full"), tts_enabled: bool = Form(False),
                     tts_region: str = Form("bac"), tts_gender: str = Form("f"),
                     x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    if audio.content_type not in {
        "audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream",
    }:
        raise HTTPException(415, "Upload a WAV file")
    data = await audio.read(30 * 1024 * 1024 + 1)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(413, "Audio exceeds 30 MB")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp:
        temp.write(data)
        path = Path(temp.name)
    try:
        transcript = await asyncio.to_thread(_transcribe, path)
        result = await asyncio.to_thread(_run, phone, transcript, provider, call_id,
                                         "audio_file", False, None, config,
                                         tts_enabled, tts_region, tts_gender)
        result["asr"] = {"backend": os.getenv("ASR_BACKEND", "local_nemo"),
                         "model": os.getenv("NEMO_SPEECH_CPP_MODEL", "")
                         if os.getenv("ASR_BACKEND") == "nemo_speech_cpp" else _asr().model_id,
                         "transcript": result["customer_text"]}
        return result
    except RemoteASRError as exc:
        raise HTTPException(502, str(exc)) from None
    finally:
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
        config = meta.get("config", "full")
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
                                    "audio_stream", False, None, config),
        )
        await socket.send_json(result)
    except Exception as exc:
        await socket.send_json({"error": type(exc).__name__})
    finally:
        await socket.close()
