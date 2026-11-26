"""Optional Vietnamese TTS adapter for live agent responses."""

from __future__ import annotations

import io
import wave
from functools import lru_cache

import numpy as np

from src.voice_registry import VoiceRegistry


def available_voices() -> dict[str, dict[str, str]]:
    return {
        f"{region}_{gender}": {
            "region": region,
            "gender": gender,
            "name": voices[0],
        }
        for (region, gender), voices in VoiceRegistry.DEFAULT_PRESET_POOLS.items()
        if voices
    }


def _wav_bytes(audio: np.ndarray, sample_rate: int = 48_000) -> bytes:
    samples = np.asarray(audio, dtype=np.float32)
    samples = np.clip(samples, -1.0, 1.0)
    pcm = (samples * 32767).astype("<i2").tobytes()
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)
    return output.getvalue()


@lru_cache(maxsize=1)
def _engine():
    from src.tts_engine import TTSEngine

    engine = TTSEngine()
    engine.load_model()
    return engine


def synthesize(text: str, *, region: str = "bac", gender: str = "f") -> bytes:
    voices = available_voices()
    key = f"{VoiceRegistry.normalize_region(region)}_{VoiceRegistry.normalize_gender(gender)}"
    voice = voices.get(key)
    if voice is None:
        raise ValueError("Unsupported TTS region or gender")
    return _wav_bytes(_engine().synthesize(text, voice["name"]))
