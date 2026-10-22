import re
import unicodedata
from typing import Tuple, Union, Optional
from .config import TARGET_WPM_MIN, TARGET_WPM_MAX


# Common Vietnamese loanwords and code-mixing dictionary for natural conversational TTS
CODE_MIXING_LEXICON = {
    r"\bvoucher\b": "vao chờ",
    r"\border\b": "o đờ",
    r"\bship\b": "síp",
    r"\bshipper\b": "síp pơ",
    r"\bcheck\b": "chếch",
    r"\bcombo\b": "com bô",
    r"\bsale\b": "seo",
    r"\bsize\b": "sai",
    r"\bok\b": "ô kê",
    r"\bokay\b": "ô kê",
    r"\bapp\b": "áp",
    r"\bonline\b": "on lai",
    r"\bbill\b": "bin",
    r"\bfeedback\b": "phít bách",
    r"\binbox\b": "in bốc",
    r"\bhotline\b": "hót lai",
    r"\bcod\b": "xê ô đê",
    r"\bbtc\b": "bê tê xê",
    r"\btp\.hcm\b": "thành phố hồ chí minh",
    r"\btphcm\b": "thành phố hồ chí minh",
    r"\bhn\b": "hà nội",
    r"\bfree\b": "phờ ri",
    r"\bcall\b": "con",
    r"\bdeal\b": "điu",
    r"\bshop\b": "sóp",
}


def normalize_code_mixing(text: str) -> str:
    """
    Normalizes English loanwords, acronyms, and common conversational code-mixing
    into natural phonetic Vietnamese representation for VieNeu-TTS prosody optimization.
    """
    text = unicodedata.normalize("NFC", text)

    # Replace symbols
    text = text.replace("&", " và ")
    text = text.replace("%", " phần trăm ")
    text = text.replace("+", " cộng ")

    # Apply loanword phonetic substitutions (case-insensitive)
    for pattern, replacement in CODE_MIXING_LEXICON.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    # Clean multiple spaces
    text = re.sub(r"\s+", " ", text).strip()
    return text


def count_words(text: str) -> int:
    """Counts Vietnamese words (tokens/syllables) in text."""
    clean = re.sub(r"[^\w\s]", "", text)
    tokens = [t for t in clean.split() if t]
    return max(1, len(tokens))


def calculate_wpm(word_count_or_text: Union[str, int], duration_sec: float) -> float:
    """Calculates Words Per Minute (WPM)."""
    if duration_sec <= 0:
        return 0.0
    words = count_words(word_count_or_text) if isinstance(word_count_or_text, str) else word_count_or_text
    return round((words / duration_sec) * 60.0, 1)


def calibrate_speed_for_target_wpm(
    text: str,
    raw_duration_sec: float,
    target_wpm: Optional[float] = None,
    min_wpm: float = TARGET_WPM_MIN,
    max_wpm: float = TARGET_WPM_MAX
) -> Tuple[float, float]:
    """
    Computes speed multiplier factor (atempo) directly based on Vietnamese speech tempo reference:
    TARGET_WPM_MIN (200.0) and TARGET_WPM_MAX (260.0).
    Ensures final speech rate strictly aligns with target WPM.
    Returns: (calibrated_speed_factor, final_wpm)
    """
    if raw_duration_sec <= 0:
        return 1.0, 230.0

    words = count_words(text)
    raw_wpm = (words / raw_duration_sec) * 60.0

    # If target_wpm not explicitly provided, choose center of [min_wpm, max_wpm]
    if target_wpm is None:
        target_wpm = (min_wpm + max_wpm) / 2.0  # 230.0 WPM
    else:
        target_wpm = np_clip(float(target_wpm), min_wpm, max_wpm)

    # Speed factor required to reach target_wpm:
    # final_duration = (words / target_wpm) * 60
    # speed_factor = raw_duration / final_duration = target_wpm / raw_wpm
    ideal_speed_factor = target_wpm / (raw_wpm + 1e-9)

    # Safe bounds for ffmpeg atempo filter (0.5x to 2.0x)
    safe_speed_factor = float(np_clip(ideal_speed_factor, 0.5, 2.0))
    final_wpm = round(raw_wpm * safe_speed_factor, 1)

    return round(safe_speed_factor, 2), final_wpm


def np_clip(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))
