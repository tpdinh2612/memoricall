import wave

import numpy as np

from src.agent.tts import _wav_bytes, available_voices


def test_available_vietnamese_voice_pools():
    voices = available_voices()
    assert {"bac_f", "bac_m", "trung_f", "trung_m", "nam_f", "nam_m"} <= voices.keys()


def test_wav_bytes_is_mono_48khz_pcm():
    data = _wav_bytes(np.zeros(480, dtype=np.float32))
    with wave.open(__import__("io").BytesIO(data), "rb") as wav:
        assert wav.getnchannels() == 1
        assert wav.getframerate() == 48_000
        assert wav.getsampwidth() == 2
