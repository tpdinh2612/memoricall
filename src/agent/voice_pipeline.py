"""Pipecat frame pipeline for one PCM utterance and one LangGraph agent turn."""

from __future__ import annotations

import asyncio
import tempfile
import wave
from collections.abc import AsyncIterable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipecat.frames.frames import (
    ControlFrame,
    DataFrame,
    EndWorkerFrame,
    InputAudioRawFrame,
    TranscriptionFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineWorker
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.workers.runner import WorkerRunner

SAMPLE_RATE = 16_000
MAX_PCM_BYTES = SAMPLE_RATE * 2 * 120


@dataclass
class UtteranceEndFrame(ControlFrame):
    """The client has finished one utterance; Parakeet may now decode it."""


@dataclass
class AgentResultFrame(DataFrame):
    result: dict[str, Any]


@dataclass
class VoiceErrorFrame(ControlFrame):
    code: str


def _transcribe_pcm(pcm: bytes, transcribe: Callable[[Path], str]) -> str:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as stream:
        path = Path(stream.name)
    try:
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(pcm)
        return transcribe(path)
    finally:
        path.unlink(missing_ok=True)


class ParakeetFrameProcessor(FrameProcessor):
    def __init__(self, transcribe: Callable[[Path], str]) -> None:
        super().__init__()
        self.transcribe = transcribe
        self.pcm = bytearray()

    async def process_frame(self, frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, InputAudioRawFrame):
            if frame.sample_rate != SAMPLE_RATE or frame.num_channels != 1:
                await self.push_frame(VoiceErrorFrame("invalid_audio_format"))
                return
            self.pcm.extend(frame.audio)
            return
        if isinstance(frame, UtteranceEndFrame):
            pcm = bytes(self.pcm)
            self.pcm.clear()
            self.create_task(self._decode(pcm), name="parakeet-utterance")
            return
        await self.push_frame(frame, direction)

    async def _decode(self, pcm: bytes) -> None:
        try:
            text = await asyncio.to_thread(_transcribe_pcm, pcm, self.transcribe)
            if not text.strip():
                raise ValueError("empty_transcript")
            await self.push_frame(TranscriptionFrame(
                text=text, user_id="customer", timestamp=datetime.now(UTC).isoformat(),
                finalized=True,
            ))
        except Exception as exc:
            await self.push_frame(VoiceErrorFrame(type(exc).__name__))


class GraphAgentFrameProcessor(FrameProcessor):
    def __init__(self, respond: Callable[[str], dict[str, Any]]) -> None:
        super().__init__()
        self.respond = respond

    async def process_frame(self, frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame):
            self.create_task(self._answer(frame.text), name="langgraph-turn")
            return
        await self.push_frame(frame, direction)

    async def _answer(self, transcript: str) -> None:
        try:
            result = await asyncio.to_thread(self.respond, transcript)
            await self.push_frame(AgentResultFrame(result))
        except Exception as exc:
            await self.push_frame(VoiceErrorFrame(type(exc).__name__))


class ResultFrameProcessor(FrameProcessor):
    def __init__(self, result: asyncio.Future[dict[str, Any]]) -> None:
        super().__init__()
        self.result = result

    async def process_frame(self, frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, AgentResultFrame) and not self.result.done():
            self.result.set_result(frame.result)
        elif isinstance(frame, VoiceErrorFrame) and not self.result.done():
            self.result.set_exception(RuntimeError(frame.code))
        await self.push_frame(frame, direction)


async def run_pcm_stream(
    chunks: AsyncIterable[bytes],
    transcribe: Callable[[Path], str],
    respond: Callable[[str], dict[str, Any]],
) -> dict[str, Any]:
    """Queue incoming chunks immediately; decode and answer after the utterance ends."""
    future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
    worker = PipelineWorker(Pipeline([
        ParakeetFrameProcessor(transcribe), GraphAgentFrameProcessor(respond),
        ResultFrameProcessor(future),
    ]), enable_turn_tracking=False, idle_timeout_secs=None)
    runner = WorkerRunner(handle_sigint=False, handle_sigterm=False)
    await runner.add_workers(worker)
    running = asyncio.create_task(runner.run(), name="pipecat-voice-turn")
    try:
        total = 0
        async for chunk in chunks:
            if not isinstance(chunk, bytes) or not chunk or len(chunk) % 2:
                raise ValueError("PCM chunks must contain nonempty 16-bit samples")
            total += len(chunk)
            if total > MAX_PCM_BYTES:
                raise ValueError("Audio exceeds 120 seconds")
            await worker.queue_frame(InputAudioRawFrame(chunk, SAMPLE_RATE, 1))
        if total < SAMPLE_RATE // 10 * 2:
            raise ValueError("Audio shorter than 100 ms")
        await worker.queue_frame(UtteranceEndFrame())
        result = await asyncio.wait_for(future, timeout=180)
        await worker.queue_frame(EndWorkerFrame())
        await asyncio.wait_for(running, timeout=20)
        return result
    finally:
        if not running.done():
            await runner.cancel()
            try:
                await asyncio.wait_for(running, timeout=5)
            except TimeoutError:
                running.cancel()
                try:
                    await running
                except asyncio.CancelledError:
                    pass
