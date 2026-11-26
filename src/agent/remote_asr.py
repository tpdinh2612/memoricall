"""Client for NeMo-Speech.cpp's WAV transcription HTTP endpoint."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

import httpx


class RemoteASRError(RuntimeError):
    pass


def transcribe_nemo_speech_cpp(path: Path) -> str:
    base_url = os.getenv("NEMO_SPEECH_CPP_URL", "").rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RemoteASRError("NEMO_SPEECH_CPP_URL must be an HTTP(S) server URL")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RemoteASRError("Remote NeMo-Speech.cpp URL must use HTTPS")

    token = os.getenv("NEMO_SPEECH_CPP_API_KEY", "")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    fields = {"language": "vi", "response_format": "json"}
    model = os.getenv("NEMO_SPEECH_CPP_MODEL", "").strip()
    if model:
        fields["model"] = model
    try:
        with httpx.Client(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
            with path.open("rb") as audio:
                response = client.post(
                    f"{base_url}/v1/audio/transcriptions",
                    headers=headers,
                    data=fields,
                    files={"file": (path.name, audio, "audio/wav")},
                )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise RemoteASRError("NeMo-Speech.cpp returned an invalid JSON response")
            transcript = payload.get("text", "")
    except (httpx.HTTPError, ValueError, OSError) as exc:
        raise RemoteASRError(f"NeMo-Speech.cpp transcription failed: {type(exc).__name__}") from exc
    if not isinstance(transcript, str) or not transcript.strip():
        raise RemoteASRError("NeMo-Speech.cpp returned an empty transcript")
    return transcript.strip()
