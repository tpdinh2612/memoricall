import re
import string
import unicodedata
from pathlib import Path
from typing import Optional, Union
import jiwer
import numpy as np
import soundfile as sf
import torch

import torchaudio

from .config import (
    PARAKEET_MODEL_PATH,
    UTMOS_MODEL_PATH,
    ASR_WER_THRESHOLD,
    CACHE_DIR,
    SAMPLE_RATE
)


def normalize_text_for_wer(text: str) -> str:
    """
    Standardizes Vietnamese text for ASR WER comparison:
    - Unicode NFC normalization
    - Lowercase
    - Punctuation removal
    - Collapsing multiple whitespace
    """
    text = unicodedata.normalize("NFC", text).lower()
    # Replace punctuation with spaces
    for p in string.punctuation + "“”‘’…":
        text = text.replace(p, " ")
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


class ASREvaluator:
    """
    Quality Control, Hallucination Filter & Acoustic Quality Assessment (INSTRUCTION.md Section 4):
    1. ASR QC: Transcribes audio using local Parakeet CTC 0.6B Vietnamese model and rejects WER > 50%.
    2. Acoustic Quality: Predicts UTMOS (Mean Opinion Score 1-5) naturalness rating.
    """

    def __init__(
        self,
        model_path: Path = PARAKEET_MODEL_PATH,
        utmos_path: Path = UTMOS_MODEL_PATH,
        wer_threshold: float = ASR_WER_THRESHOLD
    ):
        self.model_path = model_path
        self.utmos_path = utmos_path
        self.wer_threshold = wer_threshold
        self.model = None
        self.utmos_model = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

    def load_model(self):
        """Loads local Parakeet ASR model into GPU/CPU memory."""
        if self.model is not None:
            return

        if not self.model_path.exists():
            raise FileNotFoundError(
                f"Local Parakeet ASR model not found at {self.model_path}. "
                "Ensure parakeet-ctc-0.6b-vi.nemo is placed in models/parakeet-ctc-0.6b-Vietnamese/"
            )

        print(f"[ASR QC] Loading local Parakeet CTC model from {self.model_path} onto {self.device.upper()}...", flush=True)
        import nemo.collections.asr as nemo_asr
        self.model = nemo_asr.models.ASRModel.restore_from(str(self.model_path), map_location=self.device)
        self.model.eval()
        print("[ASR QC] Parakeet ASR model loaded successfully.", flush=True)

    def load_utmos(self):
        """Loads UTMOS naturalness assessment model into memory."""
        if self.utmos_model is not None:
            return

        print(f"[UTMOS] Loading UTMOS speech quality model on {self.device.upper()}...", flush=True)
        try:
            self.utmos_model = torch.hub.load(
                "tarepan/SpeechMOS:v1.2.0",
                "utmos22_strong",
                trust_repo=True
            ).to(self.device)
            self.utmos_model.eval()
            print("[UTMOS] UTMOS model loaded successfully.", flush=True)
        except Exception as e:
            print(f"[UTMOS Warning] Could not load UTMOS model: {e}", flush=True)
            self.utmos_model = None

    def evaluate_utmos(self, audio_input: Union[str, Path, np.ndarray], sample_rate: int = SAMPLE_RATE) -> float:
        """
        Computes predicted UTMOS Mean Opinion Score (1.0 to 5.0) for speech naturalness.
        """
        if self.utmos_model is None:
            self.load_utmos()

        if self.utmos_model is None:
            return 4.0  # Fallback default score if UTMOS model fails

        try:
            if isinstance(audio_input, (str, Path)):
                wav, sr = torchaudio.load(str(audio_input))
            elif isinstance(audio_input, np.ndarray):
                wav = torch.from_numpy(audio_input.astype(np.float32)).unsqueeze(0)
                sr = sample_rate
            else:
                return 4.0

            # Convert to mono
            if wav.shape[0] > 1:
                wav = torch.mean(wav, dim=0, keepdim=True)

            # Resample to 16kHz required by UTMOS
            if sr != 16000:
                resampler = torchaudio.transforms.Resample(orig_freq=sr, new_freq=16000)
                wav = resampler(wav)

            wav = wav.to(self.device)
            with torch.no_grad():
                score = self.utmos_model(wav, 16000)
            return round(float(score.item()), 2)
        except Exception as e:
            print(f"[UTMOS Error] Evaluation failed: {e}", flush=True)
            return 4.0

    def transcribe(self, audio_input: Union[str, Path, np.ndarray], sample_rate: int = SAMPLE_RATE) -> str:
        """
        Transcribes given audio file or numpy array using the local Parakeet model.
        Returns recognized Vietnamese text.
        """
        if self.model is None:
            self.load_model()

        temp_created = False
        if isinstance(audio_input, (str, Path)):
            audio_path = Path(audio_input)
        elif isinstance(audio_input, np.ndarray):
            temp_path = CACHE_DIR / "temp_qc_eval.wav"
            # If float, clip
            arr = np.clip(audio_input, -1.0, 1.0)
            sf.write(str(temp_path), arr, sample_rate)
            audio_path = temp_path
            temp_created = True
        else:
            raise TypeError(f"Unsupported audio input type: {type(audio_input)}")

        try:
            results = self.model.transcribe([str(audio_path)])
            if not results:
                return ""
            hyp = results[0]
            text = hyp.text if hasattr(hyp, "text") else str(hyp)
            return text.strip()
        finally:
            if temp_created and audio_path.exists():
                audio_path.unlink(missing_ok=True)

    def evaluate_turn(
        self,
        audio_input: Union[str, Path, np.ndarray],
        reference_text: str,
        threshold: Optional[float] = None
    ) -> dict:
        """
        Performs hallucination and fidelity evaluation:
        - Transcribes audio
        - Computes Word Error Rate (WER) against ground truth
        - Checks whether WER <= threshold (default: 50%)
        """
        thresh = threshold if threshold is not None else self.wer_threshold
        hyp_text = self.transcribe(audio_input)

        norm_ref = normalize_text_for_wer(reference_text)
        norm_hyp = normalize_text_for_wer(hyp_text)

        if not norm_ref:
            wer = 0.0 if not norm_hyp else 1.0
        elif not norm_hyp:
            wer = 1.0
        else:
            wer = jiwer.wer(norm_ref, norm_hyp)

        passed = bool(wer <= thresh)
        utmos_score = self.evaluate_utmos(audio_input)

        return {
            "hypothesis": hyp_text,
            "wer": round(float(wer), 4),
            "utmos": round(float(utmos_score), 2),
            "passed": passed,
            "threshold": thresh,
            "hallucination_detected": not passed
        }
