"""NVIDIA Parakeet-CTC 0.6B audio input for the agent and ASR benchmark."""

from __future__ import annotations

from math import gcd
from pathlib import Path


class ParakeetTranscriber:
    model_id = "nvidia/parakeet-ctc-0.6b-Vietnamese"

    def __init__(self, model_path: Path, *, device: str = "auto") -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"Parakeet checkpoint missing: {model_path}")
        import nemo.collections.asr as nemo_asr
        import torch

        chosen = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        if chosen == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but unavailable")
        self.device = chosen
        self.model = nemo_asr.models.ASRModel.restore_from(
            str(model_path), map_location=chosen,
        ).eval()
        self.model.to(chosen)

    @staticmethod
    def read_audio(path: Path):
        import numpy as np
        import soundfile as sf
        from scipy.signal import resample_poly

        samples, rate = sf.read(path, dtype="float32")
        if samples.ndim > 1:
            samples = samples.mean(axis=1)
        if rate != 16000:
            divisor = gcd(rate, 16000)
            samples = resample_poly(samples, 16000 // divisor, rate // divisor)
        return np.asarray(samples, dtype=np.float32)

    def transcribe_batch(self, paths: list[Path], *, batch_size: int = 4) -> list[str]:
        import torch

        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        out = []
        for start in range(0, len(paths), batch_size):
            audio = [self.read_audio(path) for path in paths[start:start + batch_size]]
            with torch.inference_mode():
                predictions = self.model.transcribe(audio=audio, batch_size=len(audio))
            out.extend(
                item.text if hasattr(item, "text") else str(item) for item in predictions
            )
        return out

    def transcribe(self, path: Path) -> str:
        return self.transcribe_batch([path], batch_size=1)[0]
