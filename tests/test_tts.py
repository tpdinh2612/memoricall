import wave

import numpy as np

from src.agent.tts import _wav_bytes, available_voices


def test_api_measures_first_playable_audio_only_when_tts_enabled(monkeypatch):
    from src.agent import api, tts

    class Agent:
        def run_turn(self, *args, **kwargs):
            return {"agent_text": "Xin chào.", "metrics": {"voice_ttfa_ms": None}}

    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/db")
    monkeypatch.setenv("TTS_ENABLED", "true")
    monkeypatch.setattr(api.ModelConfig, "from_env", lambda provider: object())
    monkeypatch.setattr(api, "LiveSystemAgent", lambda *args, **kwargs: Agent())
    monkeypatch.setattr(api, "_gateway", lambda: object())
    monkeypatch.setattr(tts, "synthesize", lambda *args, **kwargs: b"RIFF-WAV")
    result = api._run("0000000000", "chào", "gemini", None, "text", tts_enabled=True)
    assert result["tts_wav_base64"]
    assert isinstance(result["metrics"]["voice_ttfa_ms"], int)


def test_available_vietnamese_voice_pools():
    voices = available_voices()
    assert {"bac_f", "bac_m", "trung_f", "trung_m", "nam_f", "nam_m"} <= voices.keys()


def test_wav_bytes_is_mono_48khz_pcm():
    data = _wav_bytes(np.zeros(480, dtype=np.float32))
    with wave.open(__import__("io").BytesIO(data), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 48_000
        assert wav.getsampwidth() == 2
