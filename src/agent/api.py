"""Local HTTP and WebSocket interface for text, uploaded audio and PCM audio chunks."""

from __future__ import annotations

import os
import tempfile
import asyncio
from threading import Lock
from hmac import compare_digest
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, WebSocket
from pydantic import BaseModel

from src.agent.asr import ParakeetTranscriber
from src.agent.live_system import LiveSystemAgent, ModelConfig

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
app = FastAPI(title="Live Telesales Agent")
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


@lru_cache(maxsize=1)
def _asr() -> ParakeetTranscriber:
    path = Path(os.getenv("PARAKEET_MODEL_PATH", str(
        ROOT / "models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo"
    )))
    return ParakeetTranscriber(path)


def _transcribe(path: Path) -> str:
    with _ASR_LOCK:
        return _asr().transcribe(path)


def _run(phone: str, text: str, provider: str | None, call_id: str | None,
         mode: str, confirmed: bool = False, address: str | None = None):
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "DATABASE_URL missing")
    try:
        agent = LiveSystemAgent(dsn, ModelConfig.from_env(provider), phone, call_id=call_id)
        return agent.run_turn(text, input_mode=mode, confirm_order=confirmed,
                              delivery_address=address)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from None


@app.post("/turn/text")
def text_turn(request: TextTurn, x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    return _run(request.phone, request.text, request.provider, request.call_id,
                "text", request.confirm_order, request.delivery_address)


@app.post("/turn/audio")
async def audio_turn(phone: str = Form(...), audio: UploadFile = File(...),
                     provider: str | None = Form(None), call_id: str | None = Form(None),
                     x_agent_token: str | None = Header(None)):
    _authorize(x_agent_token)
    if audio.content_type not in {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"}:
        raise HTTPException(415, "Upload a WAV file")
    data = await audio.read(30 * 1024 * 1024 + 1)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(413, "Audio exceeds 30 MB")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp:
        temp.write(data)
        path = Path(temp.name)
    try:
        transcript = await asyncio.to_thread(_transcribe, path)
        return await asyncio.to_thread(_run, phone, transcript, provider, call_id, "audio_file")
    finally:
        path.unlink(missing_ok=True)


@app.websocket("/turn/stream")
async def stream_turn(socket: WebSocket):
    """Receive 16 kHz mono signed PCM16 chunks; text 'end' finalizes one utterance."""
    await socket.accept()
    try:
        meta = await socket.receive_json()
        _authorize(meta.get("token"))
        phone, provider, call_id = meta["phone"], meta.get("provider"), meta.get("call_id")
        chunks = bytearray()
        while True:
            message = await socket.receive()
            if message.get("bytes") is not None:
                chunks.extend(message["bytes"])
                if len(chunks) > 30 * 1024 * 1024:
                    raise ValueError("Audio exceeds 30 MB")
            elif message.get("text") == "end":
                break
        import numpy as np
        import soundfile as sf

        samples = np.frombuffer(chunks, dtype="<i2").astype("float32") / 32768.0
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp:
            path = Path(temp.name)
        try:
            sf.write(path, samples, 16000)
            transcript = await asyncio.to_thread(_transcribe, path)
            result = await asyncio.to_thread(_run, phone, transcript, provider, call_id, "audio_stream")
            await socket.send_json(result)
        finally:
            path.unlink(missing_ok=True)
    except Exception as exc:
        await socket.send_json({"error": type(exc).__name__})
    finally:
        await socket.close()
