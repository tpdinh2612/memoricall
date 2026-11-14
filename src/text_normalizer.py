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
    r"\bcod\b": "cê ô đê",
    r"\bbtc\b": "bê tê xê",
    r"\btp\.hcm\b": "thành phố hồ chí minh",
    r"\btphcm\b": "thành phố hồ chí minh",
    r"\bhn\b": "hà nội",
    r"\bfree\b": "phờ ri",
    r"\bcall\b": "con",
    r"\bdeal\b": "điu",
    r"\bshop\b": "sóp",
    r"\bairpure\b": "e pia",
    r"\bair\s*purifier\b": "e pia",
    r"\bkarofi\b": "ka rô phi",
    r"\bkangaroo\b": "can ga ru",
    r"\brunlite\b": "run lai",
    r"\bpro\b": "pờ rô",
}

DIGIT_WORDS = {
    "0": "không", "1": "một", "2": "hai", "3": "ba", "4": "bốn",
    "5": "năm", "6": "sáu", "7": "bảy", "8": "tám", "9": "chín"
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


def number_to_vietnamese_words(n: int) -> str:
    """Converts an integer (up to billions) into spoken Vietnamese words."""
    if n == 0:
        return "không"

    units = ["", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]

    def read_three_digits(num: int, has_higher: bool = False) -> str:
        h = num // 100
        t = (num % 100) // 10
        u = num % 10
        words = []

        if h > 0 or has_higher:
            words.append(f"{units[h]} trăm")

        if t == 0:
            if u > 0 and (h > 0 or has_higher):
                words.append(f"linh {units[u] if u != 4 else 'tư'}")
            elif u > 0:
                words.append(units[u])
        elif t == 1:
            words.append("mười")
            if u == 1:
                words.append("một")
            elif u == 5:
                words.append("lăm")
            elif u > 0:
                words.append(units[u])
        else:
            words.append(f"{units[t]} mươi")
            if u == 1:
                words.append("mốt")
            elif u == 4:
                words.append("tư")
            elif u == 5:
                words.append("lăm")
            elif u > 0:
                words.append(units[u])

        return " ".join(words)

    scales = ["", "nghìn", "triệu", "tỷ"]
    parts = []
    scale_idx = 0

    temp = n
    while temp > 0:
        chunk = temp % 1000
        if chunk > 0:
            part_str = read_three_digits(chunk, has_higher=(temp // 1000 > 0))
            scale_name = scales[scale_idx]
            if scale_name:
                parts.append(f"{part_str} {scale_name}")
            else:
                parts.append(part_str)
        temp //= 1000
        scale_idx += 1

    parts.reverse()
    res = " ".join(parts).strip()
    # Normalize common phonetic shortcuts in speech
    res = re.sub(r"\bnghìn không trăm\b", "nghìn", res)
    return res


def phone_to_words(phone: str) -> str:
    """Converts phone number digits into spoken words (e.g. 0917223456)."""
    clean_digits = re.sub(r"\D", "", phone)
    return " ".join(DIGIT_WORDS.get(d, d) for d in clean_digits)


def clean_spoken_asr_text(text: str) -> str:
    """
    Normalizes transcript to match ground_truth.json format:
    - Lowercase
    - NFC unicode normalization
    - Strip punctuation marks (keep only words and spaces)
    - Apply loanwords phonetic lexicon
    """
    text = unicodedata.normalize("NFC", text).lower()
    text = normalize_code_mixing(text)
    # Remove punctuation
    text = re.sub(r"[^\w\s]", " ", text)
    # Collapse whitespace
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

    if target_wpm is None:
        target_wpm = (min_wpm + max_wpm) / 2.0
    else:
        target_wpm = np_clip(float(target_wpm), min_wpm, max_wpm)

    ideal_speed_factor = target_wpm / (raw_wpm + 1e-9)
    safe_speed_factor = float(np_clip(ideal_speed_factor, 0.5, 2.0))
    final_wpm = round(raw_wpm * safe_speed_factor, 1)

    return round(safe_speed_factor, 2), final_wpm


def np_clip(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))
