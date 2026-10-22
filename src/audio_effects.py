import random
from pathlib import Path
from typing import Optional, Tuple
import numpy as np
import scipy.signal as signal
from pydub import AudioSegment

from .config import (
    BACKGROUND_NOISE_DIR,
    SAMPLE_RATE,
    DEFAULT_SNR_DB,
    TELEPHONY_HPF_HZ,
    TELEPHONY_LPF_HZ
)


class AudioEffectsEngine:
    """
    Simulates in-the-wild acoustic environments, channel characteristics, and noise injection:
    1. Realistic background noise mixing (coffee shop, fan, bus, outdoor) at controlled SNR (15-25 dB).
    2. Telephony bandpass filtering (200Hz - 3400Hz) & 8kHz downsampling / 16kHz upsampling bottleneck.
    3. Room / vehicle acoustic reflection & subtle reverb.
    4. Quantitative SNR calculation.
    """

    AVAILABLE_NOISES = ["coffee_shop", "fan", "in_bus", "outdoor"]

    def __init__(self, noise_dir: Path = BACKGROUND_NOISE_DIR, seed: Optional[int] = 42):
        self.noise_dir = noise_dir
        self.rng = random.Random(seed)
        self._noise_cache: dict[str, np.ndarray] = {}

    def _load_noise(self, noise_name: str) -> Optional[np.ndarray]:
        """Loads and caches background noise as float32 numpy array normalized to [-1, 1]."""
        if noise_name in self._noise_cache:
            return self._noise_cache[noise_name]

        file_path = self.noise_dir / f"{noise_name}.m4a"
        if not file_path.exists():
            # Try mp3 or wav if m4a is absent
            for ext in [".mp3", ".wav"]:
                alt_path = self.noise_dir / f"{noise_name}{ext}"
                if alt_path.exists():
                    file_path = alt_path
                    break

        if not file_path.exists():
            return None

        try:
            seg = AudioSegment.from_file(str(file_path))
            if seg.frame_rate != SAMPLE_RATE:
                seg = seg.set_frame_rate(SAMPLE_RATE)
            if seg.channels > 1:
                seg = seg.set_channels(1)

            samples = np.array(seg.get_array_of_samples(), dtype=np.float32)
            max_val = float(1 << (seg.sample_width * 8 - 1))
            samples = samples / max_val
            self._noise_cache[noise_name] = samples
            return samples
        except Exception as e:
            print(f"[Effects Warning] Failed to load noise '{noise_name}': {e}", flush=True)
            return None

    def add_background_noise(
        self,
        speech_audio: np.ndarray,
        noise_name: Optional[str] = None,
        target_snr_db: float = DEFAULT_SNR_DB
    ) -> Tuple[np.ndarray, float, str]:
        """
        Mixes speech audio with a randomly chosen or specified background noise at target SNR.
        Returns: (mixed_audio, measured_snr_db, used_noise_name)
        """
        if not noise_name or noise_name == "none":
            return speech_audio, 999.0, "none"

        if noise_name == "random":
            noise_name = self.rng.choice(self.AVAILABLE_NOISES)

        noise_samples = self._load_noise(noise_name)
        if noise_samples is None or len(noise_samples) == 0:
            return speech_audio, 999.0, "none"

        speech_len = len(speech_audio)
        noise_len = len(noise_samples)

        # Slice or loop noise to match speech length
        if noise_len >= speech_len:
            max_start = noise_len - speech_len
            start_idx = self.rng.randint(0, max_start)
            noise_segment = noise_samples[start_idx : start_idx + speech_len].copy()
        else:
            repeats = (speech_len // noise_len) + 1
            tiled = np.tile(noise_samples, repeats)
            noise_segment = tiled[:speech_len].copy()

        # Compute power & scale for target SNR
        p_speech = np.mean(speech_audio ** 2)
        p_noise = np.mean(noise_segment ** 2)

        if p_noise < 1e-9 or p_speech < 1e-9:
            return speech_audio, 999.0, noise_name

        scale = np.sqrt(p_speech / (p_noise * (10.0 ** (target_snr_db / 10.0))))
        scaled_noise = noise_segment * scale

        mixed = speech_audio + scaled_noise

        # Prevent hard clipping while maintaining dynamic range
        max_amp = np.max(np.abs(mixed))
        if max_amp > 1.0:
            mixed = mixed / max_amp

        measured_snr = 10.0 * np.log10(p_speech / (np.mean(scaled_noise ** 2) + 1e-12))
        return mixed.astype(np.float32), float(measured_snr), noise_name

    def apply_telephony_channel(
        self,
        audio: np.ndarray,
        sr: int = SAMPLE_RATE,
        high_pass_hz: float = TELEPHONY_HPF_HZ,
        low_pass_hz: float = TELEPHONY_LPF_HZ
    ) -> np.ndarray:
        """
        Simulates telephony / radio frequency response:
        1. Downsample to 8kHz (standard narrow-band G.711 telephone codec)
        2. Upsample to 16kHz
        3. High-pass filter at 200 Hz & low-pass filter at 3400 Hz
        4. Resample back to target sr for format consistency
        """
        if len(audio) == 0:
            return audio

        # Bandpass filter (200Hz - 3400Hz) at native sr
        nyquist = sr / 2.0
        low = high_pass_hz / nyquist
        high = min(low_pass_hz / nyquist, 0.95)
        sos = signal.butter(4, [low, high], btype="bandpass", output="sos")
        filtered = signal.sosfiltfilt(sos, audio)

        # Telephony codec bottleneck: 48kHz -> 8kHz -> 16kHz -> 48kHz
        if sr == 48000:
            down_8k = signal.resample_poly(filtered, up=1, down=6)
            up_16k = signal.resample_poly(down_8k, up=2, down=1)
            back_sr = signal.resample_poly(up_16k, up=3, down=1)
        elif sr == 16000:
            down_8k = signal.resample_poly(filtered, up=1, down=2)
            back_sr = signal.resample_poly(down_8k, up=2, down=1)
        else:
            back_sr = filtered

        # Ensure exact original length
        if len(back_sr) > len(audio):
            back_sr = back_sr[:len(audio)]
        elif len(back_sr) < len(audio):
            back_sr = np.pad(back_sr, (0, len(audio) - len(back_sr)))

        return back_sr.astype(np.float32)

    def apply_reverb(
        self,
        audio: np.ndarray,
        sr: int = SAMPLE_RATE,
        room_scale: float = 0.25,
        reverb_duration: float = 0.09
    ) -> np.ndarray:
        """
        Applies subtle room / in-bus acoustic reflections using an impulse response.
        Adds spatial realism without degrading intelligibility.
        """
        if len(audio) == 0 or room_scale <= 0:
            return audio

        ir_len = int(sr * reverb_duration)
        t = np.linspace(0, reverb_duration, ir_len)
        decay = np.exp(-t * 30.0)

        # Early reflections + diffuse decay
        ir = np.zeros(ir_len, dtype=np.float32)
        ir[0] = 1.0  # Direct sound
        t1 = int(sr * 0.012)
        t2 = int(sr * 0.024)
        if t1 < ir_len:
            ir[t1] = 0.22 * room_scale
        if t2 < ir_len:
            ir[t2] = 0.14 * room_scale

        noise = (self.rng.random() * 2 - 1) * decay * (0.08 * room_scale)
        ir += noise.astype(np.float32)
        ir /= np.sum(np.abs(ir))

        convolved = signal.fftconvolve(audio, ir, mode="full")[:len(audio)]
        return convolved.astype(np.float32)
