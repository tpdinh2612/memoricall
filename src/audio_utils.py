import random
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple, Union
import numpy as np
import soundfile as sf
from pydub import AudioSegment
from .config import (
    SAMPLE_RATE,
    PAUSE_MIN_MS,
    PAUSE_MAX_MS,
    INTER_TURN_PAUSE_MS,
    MP3_BITRATE,
    CACHE_DIR
)


def extract_clean_reference_clip(
    input_mp3_path: Path,
    output_wav_path: Path,
    start_sec: float = 2.0,
    duration_sec: float = 6.0
) -> Path:
    """
    Extracts a clean, normalized WAV slice from sample audio for speaker cloning enrollment.
    """
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start_sec),
        "-t", str(duration_sec),
        "-i", str(input_mp3_path),
        "-ac", "1",
        "-ar", "24000",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        str(output_wav_path)
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    return output_wav_path


def save_audio_to_mp3(
    audio_data: Union[np.ndarray, str, Path],
    sample_rate: int = SAMPLE_RATE,
    output_mp3_path: Path = None,
    bitrate: str = MP3_BITRATE,
    speed: float = 1.0
) -> Path:
    """
    Saves raw audio (numpy array or file) to MP3 format with high quality,
    optionally applying a speed multiplier (1.0x to 1.5x) with pitch preservation.
    """
    output_mp3_path.parent.mkdir(parents=True, exist_ok=True)
    is_temp = False
    if isinstance(audio_data, np.ndarray):
        # Clip to [-1.0, 1.0] if float
        if np.issubdtype(audio_data.dtype, np.floating):
            audio_data = np.clip(audio_data, -1.0, 1.0)
        temp_wav = CACHE_DIR / f"temp_{output_mp3_path.stem}.wav"
        sf.write(str(temp_wav), audio_data, sample_rate)
        input_audio_path = temp_wav
        is_temp = True
    elif isinstance(audio_data, (str, Path)):
        input_audio_path = Path(audio_data)
    else:
        raise TypeError(f"Unsupported audio_data type: {type(audio_data)}")

    cmd = [
        "ffmpeg", "-y",
        "-i", str(input_audio_path),
    ]

    # Apply speed adjustment if specified and not 1.0
    if speed and abs(speed - 1.0) >= 0.01:
        cmd.extend(["-filter:a", f"atempo={speed:.2f}"])

    cmd.extend([
        "-b:a", bitrate,
        str(output_mp3_path)
    ])
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    if is_temp and input_audio_path.exists():
        input_audio_path.unlink(missing_ok=True)

    return output_mp3_path


def concatenate_turns_with_variable_silence(
    turn_mp3_paths: List[Path],
    output_total_mp3_path: Path,
    variable_pauses: bool = True,
    pause_min_ms: int = PAUSE_MIN_MS,
    pause_max_ms: int = PAUSE_MAX_MS,
    fixed_pause_ms: int = INTER_TURN_PAUSE_MS,
    rng_seed: Optional[int] = 42
) -> Tuple[Path, List[int]]:
    """
    Concatenates individual turn MP3 files into a single total dialogue MP3
    with natural conversational inter-turn pauses (variable silence intervals: 300-650ms).
    Returns (output_path, list_of_pause_ms_used).
    """
    output_total_mp3_path.parent.mkdir(parents=True, exist_ok=True)
    if not turn_mp3_paths:
        raise ValueError("turn_mp3_paths list cannot be empty")

    rng = random.Random(rng_seed)
    combined = AudioSegment.empty()
    pauses_used = []

    for idx, path in enumerate(turn_mp3_paths):
        segment = AudioSegment.from_file(str(path), format="mp3")
        if idx > 0:
            if variable_pauses:
                p_ms = rng.randint(pause_min_ms, pause_max_ms)
            else:
                p_ms = fixed_pause_ms
            pauses_used.append(p_ms)
            combined += AudioSegment.silent(duration=p_ms)
        combined += segment

    combined.export(str(output_total_mp3_path), format="mp3", bitrate=MP3_BITRATE)
    return output_total_mp3_path, pauses_used


def concatenate_turns(turn_mp3_paths: list[Path], output_total_mp3_path: Path, pause_ms: int = INTER_TURN_PAUSE_MS) -> Path:
    """Backward-compatible fixed-pause turn concatenator."""
    path, _ = concatenate_turns_with_variable_silence(
        turn_mp3_paths,
        output_total_mp3_path,
        variable_pauses=False,
        fixed_pause_ms=pause_ms
    )
    return path


def get_audio_duration_seconds(file_path: Path) -> float:
    """Returns the duration of an audio file in seconds."""
    segment = AudioSegment.from_file(str(file_path))
    return round(len(segment) / 1000.0, 3)
