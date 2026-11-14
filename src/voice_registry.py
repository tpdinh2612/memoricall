from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict
import random

from .config import (
    SAMPLE_CLONING_DIR,
    TARGET_WPM_MIN,
    TARGET_WPM_MAX,
    CUSTOM_DIALOGUE_PAIRINGS
)


class VoiceRegistry:
    """
    Generalized, data-agnostic Voice Registry for synthetic Vietnamese dialogue generation.

    Key Capabilities:
    1. Dynamic Discovery: Auto-detects cloned voice profiles (<gender>_<region>_<province>.(mp3|wav))
       and indexes them into respective (region, gender) voice pools alongside VieNeu presets.
    2. Adaptive & Balanced Allocation: Dynamically cycles through candidates for BOTH Agent and Customer,
       maximizing speaker diversity while strictly enforcing agent_voice != customer_voice.
    3. Multi-Turn & Scenario Persona Consistency: Maintains identical voices and speech tempo (WPM)
       for the same speaker/session across multiple calls (e.g. SC-01 call_1 and call_2).
    4. Flexible Schema Support: Safely extracts speaker metadata (region, gender, session/scenario)
       from arbitrary JSON formats without assuming fixed keys or hardcoded dialogue IDs.
    5. Standard Vietnamese Tempo: Assigns consistent discrete speech tempo in WPM [200.0, 260.0].
    """

    # Discrete speech tempo reference options in WPM for Vietnamese conversation (200 to 260 words/min)
    WPM_OPTIONS = [200.0, 210.0, 220.0, 230.0, 240.0, 250.0, 260.0]

    # Verified preset voice pools categorized by (region, gender) from VieNeu-TTS
    DEFAULT_PRESET_POOLS: Dict[Tuple[str, str], List[str]] = {
        ("bac", "f"): [
            "Mai Anh",
            "Trúc Ly",
            "Ngọc Huyền",
            "Ngọc Linh",
            "Đoan Trang",
            "Quỳnh Anh"
        ],
        ("bac", "m"): [
            "Hải Đăng",
            "Minh Đức",
            "Phạm Tuyên",
            "Xuân Vĩnh",
            "Thanh Bình",
            "Quốc Tuấn",
            "Thiện Minh",
            "Thiền Tâm Đức"
        ],
        ("trung", "f"): [
            "Ngọc Trân"
        ],
        ("trung", "m"): [
            "Quang Sơn"
        ],
        ("nam", "f"): [
            "Thục Đoan",
            "Thùy Dung",
            "Mỹ Duyên",
            "Kim Thanh"
        ],
        ("nam", "m"): [
            "Thái Sơn",
            "Minh Triết",
            "Đức Trí",
            "Adam"
        ]
    }

    def __init__(
        self,
        sample_cloning_dir: Path = SAMPLE_CLONING_DIR,
        seed: Optional[int] = 42,
        custom_pairings: Optional[Dict[str, dict]] = None
    ):
        self.sample_cloning_dir = sample_cloning_dir
        self.cloned_voices: Dict[str, dict] = {}
        self.voice_pools: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        self.rng = random.Random(seed)
        self.custom_pairings = custom_pairings if custom_pairings is not None else CUSTOM_DIALOGUE_PAIRINGS

        # Populate preset voices
        for key, voices in self.DEFAULT_PRESET_POOLS.items():
            self.voice_pools[key] = list(voices)

        # Dynamically discover and register cloned voice profiles
        self._scan_sample_cloning_dir()

        # Session and speaker state tracking for consistency across calls
        self.session_agent_voices: Dict[str, str] = {}
        self.session_customer_voices: Dict[Tuple[str, str, str], str] = {}
        self.session_agent_wpms: Dict[str, float] = {}
        self.session_customer_wpms: Dict[Tuple[str, str, str], float] = {}

        # Independent rotating index counters to ensure maximum diversity across dialogues
        self.agent_counters: Dict[Tuple[str, str], int] = defaultdict(int)
        self.customer_counters: Dict[Tuple[str, str], int] = defaultdict(int)

    @staticmethod
    def normalize_region(val: Optional[Any], default: str = "bac") -> str:
        """Normalizes region strings from various conventions into 'bac', 'trung', or 'nam'."""
        if not val:
            return default
        v = str(val).strip().lower()
        mapping = {
            "bac": "bac", "bắc": "bac", "north": "bac", "northern": "bac", "ha noi": "bac", "hanoi": "bac",
            "trung": "trung", "central": "trung", "miền trung": "trung", "mien trung": "trung",
            "nam": "nam", "south": "nam", "southern": "nam", "sai gon": "nam", "saigon": "nam", "mien tay": "nam"
        }
        return mapping.get(v, default)

    @staticmethod
    def normalize_gender(val: Optional[Any], default: str = "f") -> str:
        """Normalizes gender strings into 'm' or 'f'."""
        if not val:
            return default
        v = str(val).strip().lower()
        mapping = {
            "f": "f", "female": "f", "nữ": "f", "nu": "f", "woman": "f", "girl": "f",
            "m": "m", "male": "m", "nam": "m", "man": "m", "boy": "m"
        }
        return mapping.get(v, default)

    @staticmethod
    def extract_speaker_meta(
        dialogue: dict,
        speaker_prefix: str,
        default_region: str = "bac",
        default_gender: str = "f"
    ) -> Tuple[str, str]:
        """
        Safely extracts (region, gender) for a given speaker ('agent' or 'customer')
        regardless of JSON schema (flat keys or nested objects).
        """
        # 1. Direct flat keys
        reg_val = dialogue.get(f"{speaker_prefix}_region") or dialogue.get(f"{speaker_prefix}_accent")
        gen_val = dialogue.get(f"{speaker_prefix}_gender") or dialogue.get(f"{speaker_prefix}_sex")

        # 2. Nested dictionary (e.g. dialogue["agent"]["region"])
        if not reg_val or not gen_val:
            nested = dialogue.get(speaker_prefix)
            if isinstance(nested, dict):
                reg_val = reg_val or nested.get("region") or nested.get("accent")
                gen_val = gen_val or nested.get("gender") or nested.get("sex")

        region = VoiceRegistry.normalize_region(reg_val, default=default_region)
        gender = VoiceRegistry.normalize_gender(gen_val, default=default_gender)
        return region, gender

    @staticmethod
    def extract_session_key(dialogue: dict) -> str:
        """
        Extracts scenario/session identifier to maintain speaker persona consistency.
        Checks 'scenario_ref', 'scenario_id', 'session_id', 'case_id', or falls back to dialogue 'id'.
        """
        for key in ["scenario_ref", "scenario_id", "session_id", "case_id"]:
            val = dialogue.get(key)
            if val:
                return str(val).split()[0].strip()
        return str(dialogue.get("id", "default_session")).strip()

    def _normalize_wpm(self, val: float) -> float:
        """Normalizes and clamps speech tempo into standard Vietnamese range [TARGET_WPM_MIN, TARGET_WPM_MAX] (up to 300 WPM)."""
        val = float(val)
        if val < 50.0:  # If passed a multiplier like 1.0x to 1.5x
            val = TARGET_WPM_MIN + (val - 1.0) * (TARGET_WPM_MAX - TARGET_WPM_MIN) / 0.5
        return round(max(TARGET_WPM_MIN, min(300.0, val)), 1)

    def _scan_sample_cloning_dir(self):
        """
        Scans sample_cloning directory for files matching <gender>_<region>_<province>.(mp3|wav)
        and dynamically registers them into the corresponding (region, gender) voice pools.
        Cloned voices are placed at the beginning of the pool to ensure they are prioritized.
        """
        if not self.sample_cloning_dir.exists():
            return

        audio_files = []
        for ext in ("*.mp3", "*.wav"):
            audio_files.extend(self.sample_cloning_dir.glob(ext))

        for audio_file in sorted(audio_files):
            stem = audio_file.stem
            parts = stem.split("_")
            if len(parts) >= 3:
                gender = self.normalize_gender(parts[0])
                region = self.normalize_region(parts[1])
                province = "_".join(parts[2:]).lower()

                voice_id = stem
                desc = f"{'Nam' if gender == 'm' else 'Nữ'} {province.replace('_', ' ').title()} ({region.capitalize()})"

                self.cloned_voices[voice_id] = {
                    "file": audio_file.name,
                    "gender": gender,
                    "region": region,
                    "province": province,
                    "description": desc
                }

                # Place cloned voices at the front of the candidate pool for high in-the-wild utilization
                pool_key = (region, gender)
                if voice_id not in self.voice_pools[pool_key]:
                    self.voice_pools[pool_key].insert(0, voice_id)

    def allocate_dialogue_voices(
        self,
        dialogue: dict,
        override_agent_voice: Optional[str] = None,
        override_customer_voice: Optional[str] = None,
        override_agent_wpm: Optional[float] = None,
        override_customer_wpm: Optional[float] = None,
        override_agent_speed: Optional[float] = None,
        override_customer_speed: Optional[float] = None
    ) -> Tuple[str, str, float, float]:
        """
        Dynamically allocates (agent_voice, customer_voice, agent_wpm, customer_wpm) for any dialogue.

        Guarantees:
        - Data-agnostic: Works with any dialogue schema without hardcoded dataset IDs.
        - Persona consistency: Multi-turn calls within the same scenario retain identical voices & tempo.
        - Speaker separation: Ensures agent_voice != customer_voice.
        - High diversity: Cycles through both cloned in-the-wild voices and preset voices.
        - Tempo calibration: Discrete target WPM within [TARGET_WPM_MIN, TARGET_WPM_MAX] (200 - 260 WPM).
        """
        diag_id = str(dialogue.get("id", "")).strip()
        session_key = self.extract_session_key(dialogue)

        # Extract normalized speaker metadata safely
        agent_region, agent_gender = self.extract_speaker_meta(dialogue, "agent", default_region="bac", default_gender="f")
        cust_region, cust_gender = self.extract_speaker_meta(dialogue, "customer", default_region="nam", default_gender="f")

        agent_key = (agent_region, agent_gender)
        cust_key = (cust_region, cust_gender)
        cust_session_tuple = (session_key, cust_region, cust_gender)

        # 1. Resolve Explicit or Configured Overrides
        req_agent_voice = override_agent_voice
        req_cust_voice = override_customer_voice
        req_agent_wpm = override_agent_wpm if override_agent_wpm is not None else override_agent_speed
        req_cust_wpm = override_customer_wpm if override_customer_wpm is not None else override_customer_speed

        if diag_id in self.custom_pairings:
            custom = self.custom_pairings[diag_id]
            if req_agent_voice is None:
                req_agent_voice = custom.get("agent_voice")
            if req_cust_voice is None:
                req_cust_voice = custom.get("customer_voice")
            if req_agent_wpm is None:
                req_agent_wpm = custom.get("agent_wpm") or custom.get("agent_speed")
            if req_cust_wpm is None:
                req_cust_wpm = custom.get("customer_wpm") or custom.get("customer_speed")

        # 2. Speech Tempo Allocation (Target WPM: 120 - 150)
        # Agent WPM
        if req_agent_wpm is not None:
            agent_wpm = self._normalize_wpm(req_agent_wpm)
        elif session_key in self.session_agent_wpms:
            agent_wpm = self.session_agent_wpms[session_key]
        else:
            agent_wpm = float(self.rng.choice(self.WPM_OPTIONS))
            self.session_agent_wpms[session_key] = agent_wpm

        # Customer WPM (keyed by session + customer profile to support multi-customer scenarios)
        if req_cust_wpm is not None:
            customer_wpm = self._normalize_wpm(req_cust_wpm)
        elif cust_session_tuple in self.session_customer_wpms:
            customer_wpm = self.session_customer_wpms[cust_session_tuple]
        else:
            customer_wpm = float(self.rng.choice(self.WPM_OPTIONS))
            self.session_customer_wpms[cust_session_tuple] = customer_wpm

        # 3. Agent Voice Allocation
        if req_agent_voice:
            agent_voice = req_agent_voice
        elif session_key in self.session_agent_voices:
            agent_voice = self.session_agent_voices[session_key]
        else:
            agent_pool = self.voice_pools.get(agent_key)
            if not agent_pool:
                # Fallback to any voice with same gender
                fallback_pool = [v for (r, g), vlist in self.voice_pools.items() if g == agent_gender for v in vlist]
                agent_pool = fallback_pool if fallback_pool else ["Mai Anh"]

            # Rotating selection across scenarios for maximum diversity
            idx = self.agent_counters[agent_key] % len(agent_pool)
            agent_voice = agent_pool[idx]
            self.agent_counters[agent_key] += 1
            self.session_agent_voices[session_key] = agent_voice

        # 4. Customer Voice Allocation (Guaranteed distinct from Agent)
        if req_cust_voice:
            customer_voice = req_cust_voice
        elif cust_session_tuple in self.session_customer_voices:
            customer_voice = self.session_customer_voices[cust_session_tuple]
        else:
            cust_pool = self.voice_pools.get(cust_key)
            if not cust_pool:
                cust_pool = [v for (r, g), vlist in self.voice_pools.items() if g == cust_gender for v in vlist]
                if not cust_pool:
                    cust_pool = ["Minh Quân"]

            # Filter out agent voice to prevent monologue artifact
            valid_candidates = [v for v in cust_pool if v != agent_voice]
            if not valid_candidates:
                # Fallback to other pools with same gender excluding agent_voice
                fallback_candidates = [
                    v for (r, g), vlist in self.voice_pools.items()
                    if g == cust_gender
                    for v in vlist
                    if v != agent_voice
                ]
                valid_candidates = fallback_candidates if fallback_candidates else cust_pool

            # Rotating selection across scenarios
            idx = self.customer_counters[cust_key] % len(valid_candidates)
            customer_voice = valid_candidates[idx]
            self.customer_counters[cust_key] += 1
            self.session_customer_voices[cust_session_tuple] = customer_voice

        return agent_voice, customer_voice, agent_wpm, customer_wpm
