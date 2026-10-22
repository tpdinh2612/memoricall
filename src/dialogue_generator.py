import json
from pathlib import Path
from typing import List, Optional, Dict, Any
import numpy as np
from tqdm import tqdm

from .config import (
    CASES_FILE,
    RESULTS_DIR,
    SAMPLE_RATE,
    INTER_TURN_PAUSE_MS,
    PAUSE_MIN_MS,
    PAUSE_MAX_MS,
    DEFAULT_SNR_DB,
    ASR_WER_THRESHOLD,
    DEFAULT_RANDOM_SEED
)
from .voice_registry import VoiceRegistry
from .tts_engine import TTSEngine
from .audio_effects import AudioEffectsEngine
from .asr_evaluator import ASREvaluator
from .accent_converter import MHuBERTAccentModule
from .text_normalizer import (
    normalize_code_mixing,
    count_words,
    calculate_wpm,
    calibrate_speed_for_target_wpm
)
from .audio_utils import (
    save_audio_to_mp3,
    concatenate_turns_with_variable_silence,
    get_audio_duration_seconds
)


class DialogueGenerator:
    """
    End-to-End Orchestrator for In-the-Wild Synthetic Vietnamese Dialogue Generation:
    1. Regional Speaker & Persona Consistency (VieNeu-TTS & Zero-shot Cloning)
    2. Prosody & Code-Mixing normalization with Vietnamese tempo calibration (200 - 260 WPM)
    3. Acoustic Simulation: Background noise injection (15-25 dB SNR), Telephony channel filtering, and Reverb
    4. Quality Control & Hallucination Filtering via local Parakeet CTC 0.6B ASR (WER <= 50%)
    5. Conversational Pacing with variable inter-turn silences (300 - 650 ms)
    """

    def __init__(
        self,
        cases_file: Optional[Path] = None,
        tts_engine: Optional[TTSEngine] = None,
        registry: Optional[VoiceRegistry] = None,
        effects_engine: Optional[AudioEffectsEngine] = None,
        asr_evaluator: Optional[ASREvaluator] = None,
        accent_module: Optional[MHuBERTAccentModule] = None,
        seed: int = DEFAULT_RANDOM_SEED
    ):
        self.seed = seed
        self.cases_file = Path(cases_file) if cases_file else CASES_FILE
        self.registry = registry or VoiceRegistry(seed=seed)
        self.tts = tts_engine or TTSEngine(registry=self.registry)
        self.effects = effects_engine or AudioEffectsEngine(seed=seed)
        self.asr = asr_evaluator  # Lazily instantiated when verify_asr=True
        self.accent_module = accent_module  # Lazily instantiated when enable_mhubert=True
        self.cases_data = self._load_cases()

    def _load_cases(self) -> Any:
        """Loads dialogue cases from JSON."""
        if not self.cases_file.exists():
            return {"dialogues": []}
        with open(self.cases_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def get_all_dialogues(self) -> List[dict]:
        """Returns the list of all dialogues in the dataset, supporting both list and dict formats."""
        if isinstance(self.cases_data, list):
            return self.cases_data
        return self.cases_data.get("dialogues", [])

    def generate_dialogue(
        self,
        dialogue: dict,
        dry_run: bool = False,
        # Acoustic Simulation Options
        noise_type: Optional[str] = "random",  # 'coffee_shop', 'fan', 'in_bus', 'outdoor', 'random', 'none'
        snr_db: float = DEFAULT_SNR_DB,
        telephony_filter: bool = True,
        reverb: bool = True,
        # Quality Control & Acoustic Assessment Options
        verify_asr: bool = True,
        wer_threshold: float = ASR_WER_THRESHOLD,
        enable_utmos: bool = True,
        # Accent & Representation Options
        enable_mhubert: bool = True,
        # Pacing Options
        variable_pauses: bool = True,
        pause_min_ms: int = PAUSE_MIN_MS,
        pause_max_ms: int = PAUSE_MAX_MS,
        # Voice & Speed Overrides
        agent_voice_override: Optional[str] = None,
        customer_voice_override: Optional[str] = None,
        agent_speed_override: Optional[float] = None,
        customer_speed_override: Optional[float] = None
    ) -> dict:
        """
        Executes full generation pipeline for a single dialogue.
        """
        diag_id = dialogue["id"]
        scenario_ref = dialogue.get("scenario_ref", "")
        diag_dir = RESULTS_DIR / diag_id
        diag_dir.mkdir(parents=True, exist_ok=True)

        # 1. Allocate voices and scenario-consistent speech tempo (TARGET_WPM: 200-260)
        agent_voice, customer_voice, agent_wpm, customer_wpm = self.registry.allocate_dialogue_voices(
            dialogue,
            override_agent_voice=agent_voice_override,
            override_customer_voice=customer_voice_override,
            override_agent_wpm=agent_speed_override,
            override_customer_wpm=customer_speed_override
        )

        meta = {
            "dialogue_id": diag_id,
            "scenario_ref": scenario_ref,
            "note": dialogue.get("note", ""),
            "acoustic_environment": {
                "noise_type": noise_type,
                "target_snr_db": snr_db if noise_type != "none" else None,
                "telephony_channel_simulated": telephony_filter,
                "reverb_simulated": reverb,
                "variable_pauses": variable_pauses
            },
            "agent": {
                "region": self.registry.extract_speaker_meta(dialogue, "agent", "bac", "f")[0],
                "gender": self.registry.extract_speaker_meta(dialogue, "agent", "bac", "f")[1],
                "assigned_voice": agent_voice,
                "target_wpm": agent_wpm
            },
            "customer": {
                "region": self.registry.extract_speaker_meta(dialogue, "customer", "nam", "f")[0],
                "gender": self.registry.extract_speaker_meta(dialogue, "customer", "nam", "f")[1],
                "assigned_voice": customer_voice,
                "target_wpm": customer_wpm
            },
            "turns": [],
            "total_audio_file": f"{diag_id}_total.mp3"
        }

        turn_files: List[Path] = []
        turns = dialogue.get("turns", [])

        if not dry_run:
            self.tts.load_model()
            if verify_asr and self.asr is None:
                self.asr = ASREvaluator(wer_threshold=wer_threshold)
                self.asr.load_model()
            if enable_mhubert and self.accent_module is None:
                self.accent_module = MHuBERTAccentModule()
                self.accent_module.load_model()

        total_wer = 0.0
        total_wpm = 0.0
        measured_snrs = []
        measured_utmos = []

        for turn in turns:
            idx = turn["idx"]
            speaker = turn["speaker"]
            original_text = turn["text"]
            voice_used = agent_voice if speaker == "A" else customer_voice
            target_wpm_used = agent_wpm if speaker == "A" else customer_wpm

            # 2. Text Normalization & Code-Mixing optimization
            normalized_text = normalize_code_mixing(original_text)
            word_count = count_words(original_text)

            turn_filename = f"{diag_id}_{idx}.mp3"
            turn_path = diag_dir / turn_filename

            turn_meta = {
                "idx": idx,
                "speaker": speaker,
                "voice": voice_used,
                "text": original_text,
                "normalized_text": normalized_text,
                "word_count": word_count,
                "audio_file": turn_filename
            }

            if not dry_run:
                # 3. VieNeu-TTS Synthesis (with retry on hallucination)
                max_attempts = 2
                best_audio = None
                asr_result = None
                calibrated_speed = 1.0

                for attempt in range(1, max_attempts + 1):
                    raw_audio = self.tts.synthesize(normalized_text, voice_used)
                    raw_duration = len(raw_audio) / SAMPLE_RATE

                    # Calibrate speed for natural tempo (TARGET_WPM: 200-260 WPM)
                    calibrated_speed, est_wpm = calibrate_speed_for_target_wpm(
                        original_text,
                        raw_duration,
                        target_wpm=target_wpm_used
                    )

                    # 4. ASR Hallucination Verification
                    if verify_asr and self.asr is not None:
                        asr_result = self.asr.evaluate_turn(raw_audio, original_text, threshold=wer_threshold)
                        if asr_result["passed"] or attempt == max_attempts:
                            best_audio = raw_audio
                            break
                        else:
                            print(f"    [Turn {idx} Retry] WER {asr_result['wer']:.2f} > {wer_threshold}. Re-synthesizing (attempt {attempt+1})...", flush=True)
                    else:
                        best_audio = raw_audio
                        break

                turn_audio = best_audio

                # 5. Acoustic Simulation & Noise Injection (In-the-wild)
                measured_snr = 999.0
                actual_noise = "none"

                # Apply subtle room / bus reverb first
                if reverb:
                    turn_audio = self.effects.apply_reverb(turn_audio, SAMPLE_RATE)

                # Apply telephony bandpass & resampling
                if telephony_filter:
                    turn_audio = self.effects.apply_telephony_channel(turn_audio, SAMPLE_RATE)

                # Inject realistic background noise
                if noise_type and noise_type != "none":
                    turn_audio, measured_snr, actual_noise = self.effects.add_background_noise(
                        turn_audio,
                        noise_name=noise_type,
                        target_snr_db=snr_db
                    )
                    measured_snrs.append(measured_snr)

                # 6. Save final MP3 with calibrated speed to achieve target WPM
                save_audio_to_mp3(turn_audio, SAMPLE_RATE, turn_path, speed=calibrated_speed)
                duration_sec = get_audio_duration_seconds(turn_path)
                turn_wpm = calculate_wpm(word_count, duration_sec)

                turn_meta["target_wpm"] = target_wpm_used
                turn_meta["speed_factor"] = calibrated_speed
                turn_meta["duration_sec"] = duration_sec
                turn_meta["speech_wpm"] = turn_wpm
                turn_meta["noise_injected"] = actual_noise
                turn_meta["measured_snr_db"] = round(measured_snr, 2) if actual_noise != "none" else None

                if asr_result:
                    turn_meta["asr_hypothesis"] = asr_result["hypothesis"]
                    turn_meta["wer"] = asr_result["wer"]
                    turn_meta["utmos_score"] = asr_result.get("utmos")
                    turn_meta["passed_qc"] = asr_result["passed"]
                    total_wer += asr_result["wer"]
                    if "utmos" in asr_result:
                        measured_utmos.append(asr_result["utmos"])

                # Extract discrete speech tokens with mHuBERT-147
                if enable_mhubert and self.accent_module is not None:
                    try:
                        accent_analysis = self.accent_module.analyze_accent_fidelity(best_audio)
                        turn_meta["mhubert_token_count"] = accent_analysis["mhubert_token_count"]
                        turn_meta["mhubert_sample_tokens"] = accent_analysis["mhubert_sample_tokens"]
                    except Exception as e:
                        print(f"    [mHuBERT Warning] Token extraction error: {e}", flush=True)

                total_wpm += turn_wpm
                print(
                    f"  [Turn {idx}/{len(turns)}] [{speaker}] Voice: {voice_used} (Target: {target_wpm_used} WPM, Measured: {turn_wpm} WPM, Factor: {calibrated_speed}x) "
                    f"| Noise: {actual_noise} (SNR: {turn_meta['measured_snr_db']}dB) "
                    f"| WER: {turn_meta.get('wer', 'N/A')} | UTMOS: {turn_meta.get('utmos_score', 'N/A')} "
                    f"| mHuBERT: {turn_meta.get('mhubert_token_count', 'N/A')} tokens -> {turn_filename} ({duration_sec:.2f}s)",
                    flush=True
                )

            turn_files.append(turn_path)
            meta["turns"].append(turn_meta)

        # 7. Concatenate all turns with variable inter-turn silences
        total_mp3_path = diag_dir / f"{diag_id}_total.mp3"
        if not dry_run and turn_files:
            _, pauses_used = concatenate_turns_with_variable_silence(
                turn_files,
                total_mp3_path,
                variable_pauses=variable_pauses,
                pause_min_ms=pause_min_ms,
                pause_max_ms=pause_max_ms
            )
            meta["inter_turn_pauses_ms"] = pauses_used
            meta["total_duration_sec"] = get_audio_duration_seconds(total_mp3_path)
            if turns:
                meta["avg_wpm"] = round(total_wpm / len(turns), 1)
                if verify_asr:
                    meta["avg_wer"] = round(total_wer / len(turns), 4)
                if measured_snrs:
                    meta["avg_snr_db"] = round(float(np.mean(measured_snrs)), 2)
                if measured_utmos:
                    meta["avg_utmos"] = round(float(np.mean(measured_utmos)), 2)

            print(
                f"  [Total] Generated {total_mp3_path.name} "
                f"(Length: {meta['total_duration_sec']:.2f}s, Avg WPM: {meta.get('avg_wpm', 'N/A')}, "
                f"Avg WER: {meta.get('avg_wer', 'N/A')}, Avg UTMOS: {meta.get('avg_utmos', 'N/A')}, "
                f"Avg SNR: {meta.get('avg_snr_db', 'N/A')}dB)",
                flush=True
            )

        # Save individual dialogue manifest
        with open(diag_dir / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        return meta

    def generate_batch(
        self,
        target_ids: Optional[List[str]] = None,
        dry_run: bool = False,
        noise_type: Optional[str] = "random",
        snr_db: float = DEFAULT_SNR_DB,
        telephony_filter: bool = True,
        reverb: bool = True,
        verify_asr: bool = True,
        wer_threshold: float = ASR_WER_THRESHOLD,
        enable_utmos: bool = True,
        enable_mhubert: bool = True,
        variable_pauses: bool = True,
        pause_min_ms: int = PAUSE_MIN_MS,
        pause_max_ms: int = PAUSE_MAX_MS,
        agent_voice_override: Optional[str] = None,
        customer_voice_override: Optional[str] = None,
        agent_speed_override: Optional[float] = None,
        customer_speed_override: Optional[float] = None
    ) -> List[dict]:
        """
        Executes generation across specified dialogue IDs or all 40 dialogues.
        """
        dialogues = self.get_all_dialogues()
        if target_ids:
            target_set = set(target_ids)
            dialogues = [d for d in dialogues if d["id"] in target_set]

        print(
            f"[*] Starting in-the-wild generation for {len(dialogues)} dialogues "
            f"(Noise: {noise_type}, SNR: {snr_db}dB, Telephony: {telephony_filter}, "
            f"Reverb: {reverb}, ASR QC: {verify_asr}, UTMOS: {enable_utmos}, "
            f"mHuBERT-147: {enable_mhubert}, dry_run={dry_run})...",
            flush=True
        )

        results = []
        for d in tqdm(dialogues, desc="Generating In-the-Wild Dialogues"):
            meta = self.generate_dialogue(
                d,
                dry_run=dry_run,
                noise_type=noise_type,
                snr_db=snr_db,
                telephony_filter=telephony_filter,
                reverb=reverb,
                verify_asr=verify_asr,
                wer_threshold=wer_threshold,
                enable_utmos=enable_utmos,
                enable_mhubert=enable_mhubert,
                variable_pauses=variable_pauses,
                pause_min_ms=pause_min_ms,
                pause_max_ms=pause_max_ms,
                agent_voice_override=agent_voice_override,
                customer_voice_override=customer_voice_override,
                agent_speed_override=agent_speed_override,
                customer_speed_override=customer_speed_override
            )
            results.append(meta)

        # Write or update overall manifest
        manifest_path = RESULTS_DIR / "generation_manifest.json"
        manifest_dict = {}
        if manifest_path.exists():
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    old_data = json.load(f)
                    for item in old_data:
                        manifest_dict[item["dialogue_id"]] = item
            except Exception:
                pass

        for item in results:
            manifest_dict[item["dialogue_id"]] = item

        # Sort by dialogue ID
        all_manifest_list = sorted(manifest_dict.values(), key=lambda x: x["dialogue_id"])
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(all_manifest_list, f, ensure_ascii=False, indent=2)

        print(f"[✓] Generation complete. Manifest saved to {manifest_path}", flush=True)
        return results
