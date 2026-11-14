"""Exercise real Pipecat frame flow with fake ASR and agent boundaries."""

import asyncio
import wave

from src.agent.voice_pipeline import run_pcm_stream


def test_pcm_chunks_reach_one_asr_and_one_agent_turn():
    calls = []
    pcm = b"\x00\x01" * 2000

    async def chunks():
        yield pcm[:1800]
        yield pcm[1800:]

    def transcribe(path):
        with wave.open(str(path), "rb") as audio:
            assert audio.getframerate() == 16000
            assert audio.getnchannels() == 1
            assert audio.readframes(audio.getnframes()) == pcm
        calls.append("asr")
        return "Tôi muốn hỏi đổi trả"

    def respond(text):
        calls.append("agent")
        return {"agent_text": text, "input_mode": "audio_stream"}

    result = asyncio.run(run_pcm_stream(chunks(), transcribe, respond))
    assert result == {"agent_text": "Tôi muốn hỏi đổi trả", "input_mode": "audio_stream"}
    assert calls == ["asr", "agent"]
