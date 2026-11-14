from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CASES_FILE = (
    DATA_DIR / "telesale_cases.json"
    if (DATA_DIR / "telesale_cases.json").exists()
    else DATA_DIR / "memory_retrieval_sanity_cases.json"
)
DESCRIPTIONS_FILE = (
    DATA_DIR / "telesale_description.json"
    if (DATA_DIR / "telesale_description.json").exists()
    else DATA_DIR / "sanity_description.json"
)
SAMPLE_CLONING_DIR = DATA_DIR / "sample_cloning"
BACKGROUND_NOISE_DIR = DATA_DIR / "background_noise"
MODELS_DIR = BASE_DIR / "models"
RESULTS_DIR = BASE_DIR / "results"
CACHE_DIR = BASE_DIR / ".cache"

# Local Model Paths
PARAKEET_MODEL_PATH = MODELS_DIR / "parakeet-ctc-0.6b-Vietnamese" / "parakeet-ctc-0.6b-vi.nemo"
MHUBERT_MODEL_PATH = MODELS_DIR / "mHuBERT-147"
UTMOS_MODEL_PATH = MODELS_DIR / "UTMOS" / "utmos22_strong.pt"

# Audio Synthesis Settings
SAMPLE_RATE = 48000
ASR_SAMPLE_RATE = 16000
MP3_BITRATE = "192k"

# Prosody & Speech Tempo (Vietnamese monosyllabic conversation: 200 - 260 words/min, fast speech up to 300 WPM)
TARGET_WPM_MIN = 200.0
TARGET_WPM_MAX = 260.0
TARGET_WPM_FAST = 300.0

# Pacing & Pause Settings (variable inter-turn pauses)
PAUSE_MIN_MS = 300
PAUSE_MAX_MS = 650
INTER_TURN_PAUSE_MS = 400

# Acoustic Simulation & Noise Settings (In-the-wild simulation)
DEFAULT_SNR_DB = 20.0
NOISE_SNR_RANGE = (15.0, 25.0)
TELEPHONY_HPF_HZ = 200.0
TELEPHONY_LPF_HZ = 3400.0

# Quality Control Settings (Hallucination filtering)
ASR_WER_THRESHOLD = 0.50  # 50% Word Error Rate limit

# Randomization Settings
DEFAULT_RANDOM_SEED = 42

# Optional custom dialogue overrides (isolated override map, empty by default to prevent hardcoding)
# Format: {"Dxx": {"agent_voice": "...", "customer_voice": "...", "agent_wpm": ..., "customer_wpm": ...}}
CUSTOM_DIALOGUE_PAIRINGS: dict = {}

# Ensure directories exist
RESULTS_DIR.mkdir(parents=True, exist_ok=True)
CACHE_DIR.mkdir(parents=True, exist_ok=True)
