import unicodedata
from pathlib import Path
from typing import Dict, Any, Optional
import numpy as np

from .config import SAMPLE_CLONING_DIR, CACHE_DIR, SAMPLE_RATE
from .audio_utils import extract_clean_reference_clip
from .voice_registry import VoiceRegistry


class TTSEngine:
    """
    Wrapper for VieNeu-TTS engine with automatic enrollment of dynamically discovered
    cloned voice profiles (<gender>_<region>_<province>.mp3) and speech synthesis.
    """

    def __init__(self, registry: Optional[VoiceRegistry] = None):
        self.vieneu = None
        self._enrolled_voices = set()
        self.registry = registry or VoiceRegistry()

    def load_model(self):
        """Loads and initializes the VieNeu-TTS model engine."""
        if self.vieneu is not None:
            return

        print("[TTS] Initializing VieNeu-TTS engine...", flush=True)
        from vieneu import Vieneu
        self.vieneu = Vieneu()
        print("[TTS] VieNeu-TTS engine loaded successfully.", flush=True)

        # Register all dynamically discovered cloned voices
        self._enroll_sample_cloning_voices()

    def _enroll_sample_cloning_voices(self):
        """
        Prepares and registers all cloned voice profiles found in sample_cloning
        (<gender>_<region>_<province>.mp3) into VieNeu using add_voice.
        """
        cloned_clips_dir = CACHE_DIR / "cloned_clips"
        cloned_clips_dir.mkdir(parents=True, exist_ok=True)

        for voice_id, meta in self.registry.cloned_voices.items():
            mp3_path = SAMPLE_CLONING_DIR / meta["file"]
            if not mp3_path.exists():
                print(f"[TTS Warning] Sample file not found: {mp3_path}", flush=True)
                continue

            ref_wav_path = cloned_clips_dir / f"{voice_id}_ref.wav"
            # Extract clean 6s slice if not already cached
            if not ref_wav_path.exists():
                print(f"[TTS] Extracting clean reference slice for '{voice_id}' from {meta['file']}...", flush=True)
                extract_clean_reference_clip(mp3_path, ref_wav_path, start_sec=2.0, duration_sec=6.0)

            print(f"[TTS] Enrolling cloned voice '{voice_id}' ({meta['description']})...", flush=True)
            try:
                self.vieneu.add_voice(voice_id, str(ref_wav_path))
                self._enrolled_voices.add(voice_id)
                print(f"[TTS] Successfully enrolled '{voice_id}'.", flush=True)
            except Exception as e:
                print(f"[TTS Error] Failed to enroll '{voice_id}': {e}", flush=True)

    def synthesize(self, text: str, voice_name: str) -> np.ndarray:
        """
        Synthesizes speech audio from text using the specified voice (preset or cloned).
        Returns numpy audio array (float32 at 48kHz).
        """
        if self.vieneu is None:
            self.load_model()

        # Normalize Vietnamese Unicode to NFC
        cleaned_text = unicodedata.normalize("NFC", text).strip()
        if not cleaned_text:
            return np.zeros(int(SAMPLE_RATE * 0.2), dtype=np.float32)

        try:
            audio = self.vieneu.infer(cleaned_text, voice=voice_name)
            return audio
        except Exception as e:
            print(f"[TTS Error] Inference failed for voice '{voice_name}' on text '{cleaned_text[:30]}...': {e}", flush=True)
            raise e
