import argparse
import sys
from pathlib import Path
from tabulate import tabulate

# Ensure UTF-8 output on Windows
sys.stdout.reconfigure(encoding="utf-8")

from src.config import (
    INTER_TURN_PAUSE_MS,
    RESULTS_DIR,
    DEFAULT_SNR_DB,
    ASR_WER_THRESHOLD,
    PAUSE_MIN_MS,
    PAUSE_MAX_MS,
    DEFAULT_RANDOM_SEED
)
from src.dialogue_generator import DialogueGenerator
from src.audio_effects import AudioEffectsEngine


def format_voice_table(
    generator: DialogueGenerator,
    target_ids: list[str] = None,
    agent_override: str = None,
    customer_override: str = None,
    agent_speed_override: float = None,
    customer_speed_override: float = None,
    noise_type: str = "random",
    snr_db: float = DEFAULT_SNR_DB
):
    dialogues = generator.get_all_dialogues()
    if target_ids:
        target_set = set(target_ids)
        dialogues = [d for d in dialogues if d["id"] in target_set]

    rows = []
    for d in dialogues:
        a_voice, c_voice, a_wpm, c_wpm = generator.registry.allocate_dialogue_voices(
            d,
            override_agent_voice=agent_override,
            override_customer_voice=customer_override,
            override_agent_wpm=agent_speed_override,
            override_customer_wpm=customer_speed_override
        )
        a_reg, a_gen = generator.registry.extract_speaker_meta(d, "agent", "bac", "f")
        c_reg, c_gen = generator.registry.extract_speaker_meta(d, "customer", "nam", "f")
        rows.append([
            d.get("id", "N/A"),
            d.get("scenario_ref", ""),
            f"{a_reg}-{a_gen}",
            f"{a_voice} ({a_wpm} WPM)",
            f"{c_reg}-{c_gen}",
            f"{c_voice} ({c_wpm} WPM)",
            len(d.get("turns", [])),
            f"{noise_type} ({snr_db}dB)" if noise_type != "none" else "Clean"
        ])

    headers = [
        "ID", "Scenario", "Agent (R-G)", "Agent Voice (WPM)",
        "Cust (R-G)", "Customer Voice (WPM)", "Turns", "Acoustic Noise"
    ]
    return tabulate(rows, headers=headers, tablefmt="github")


def main():
    parser = argparse.ArgumentParser(
        description="In-the-Wild Synthetic Vietnamese Dialogue ASR System (VieNeu-TTS + Parakeet ASR QC)"
    )
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument("--all", action="store_true", help="Generate all 40 dialogues (D05 to D44)")
    group.add_argument("--dialogue", "-d", type=str, help="Generate a specific dialogue by ID (e.g. D26)")
    group.add_argument("--dialogues", type=str, help="Comma-separated list of IDs (e.g. D13,D26)")
    group.add_argument("--random", "-r", type=int, metavar="N", help="Randomly select N dialogues from cases (e.g. --random 20)")
    group.add_argument("--list-voices", action="store_true", help="List all available preset and cloned voices")

    parser.add_argument("--seed", type=int, default=DEFAULT_RANDOM_SEED, help=f"Random seed for dialogue selection and acoustic effects (default: {DEFAULT_RANDOM_SEED})")
    parser.add_argument("--dry-run", action="store_true", help="Verify voice allocations, tempo, and acoustic setup without generating audio")

    # Speaker & Voice Overrides
    parser.add_argument(
        "--agent-voice",
        type=str,
        default=None,
        help="Explicitly override Agent voice (e.g. f_bac_ha_noi)"
    )
    parser.add_argument(
        "--customer-voice",
        type=str,
        default=None,
        help="Explicitly override Customer voice (e.g. f_nam_mien_tay)"
    )
    parser.add_argument(
        "--agent-wpm",
        "--agent-speed",
        type=float,
        default=None,
        dest="agent_speed",
        help="Explicitly set Agent speech tempo (200.0 to 260.0 WPM, or up to 300.0 for fast pace)"
    )
    parser.add_argument(
        "--customer-wpm",
        "--customer-speed",
        type=float,
        default=None,
        dest="customer_speed",
        help="Explicitly set Customer speech tempo (200.0 to 260.0 WPM, or up to 300.0 for fast pace)"
    )

    # Acoustic Simulation & Noise Injection (Section 1)
    parser.add_argument(
        "--noise",
        type=str,
        default="random",
        choices=["coffee_shop", "fan", "in_bus", "outdoor", "random", "none"],
        help="Background noise type to inject from data/background_noise (default: random)"
    )
    parser.add_argument(
        "--snr",
        type=float,
        default=DEFAULT_SNR_DB,
        help=f"Target Signal-to-Noise Ratio (SNR) in dB (default: {DEFAULT_SNR_DB}dB, realistic range 15-25dB)"
    )
    parser.add_argument(
        "--no-telephony",
        action="store_true",
        help="Disable 8kHz downsampling/16kHz upsampling telephony bandpass filter"
    )
    parser.add_argument(
        "--no-reverb",
        action="store_true",
        help="Disable subtle room/vehicle acoustic reflection reverb"
    )

    # Quality Control & Hallucination Filtering (Section 4)
    parser.add_argument(
        "--no-asr-qc",
        action="store_true",
        help="Disable local Parakeet ASR hallucination verification"
    )
    parser.add_argument(
        "--wer-threshold",
        type=float,
        default=ASR_WER_THRESHOLD,
        help=f"WER rejection/retry threshold for ASR hallucination filter (default: {ASR_WER_THRESHOLD})"
    )
    parser.add_argument(
        "--no-utmos",
        action="store_true",
        help="Disable UTMOS speech quality naturalness MOS evaluation (Section 4)"
    )

    # Accent Representation & Discrete Units (Section 2)
    parser.add_argument(
        "--no-mhubert",
        action="store_true",
        help="Disable utter-project/mHuBERT-147 discrete speech unit extraction and accent representation (Section 2)"
    )

    # Conversational Pacing & Inter-Turn Pauses (Section 3)
    parser.add_argument(
        "--fixed-pause",
        action="store_true",
        help="Use fixed pause duration instead of randomized variable silence intervals (300-650ms)"
    )
    parser.add_argument(
        "--pause-ms",
        type=int,
        default=INTER_TURN_PAUSE_MS,
        help=f"Fixed pause duration (ms) if --fixed-pause is enabled (default: {INTER_TURN_PAUSE_MS}ms)"
    )

    args = parser.parse_args()
    generator = DialogueGenerator(seed=args.seed)

    if args.list_voices:
        print("\n=== CLONED VOICES (<gender>_<region>_<province>.mp3) ===")
        for vid, meta in generator.registry.cloned_voices.items():
            print(f"- {vid}: {meta['description']} (File: {meta['file']}, Region: {meta['region']}, Gender: {meta['gender']})")

        print("\n=== VOICE POOLS BY REGION & GENDER ===")
        for (reg, gen), pool in generator.registry.voice_pools.items():
            print(f"- {reg.upper()} ({'Nữ' if gen == 'f' else 'Nam'}): {', '.join(pool)}")

        print("\n=== IN-THE-WILD BACKGROUND NOISES ===")
        for noise in AudioEffectsEngine.AVAILABLE_NOISES:
            print(f"- {noise} (from data/background_noise/{noise}.m4a)")
        return

    if not (args.all or args.dialogue or args.dialogues or args.random or args.list_voices or args.dry_run):
        parser.print_help()
        return

    target_ids = None
    if args.dialogue:
        target_ids = [args.dialogue.strip()]
    elif args.dialogues:
        target_ids = [d.strip() for d in args.dialogues.split(",") if d.strip()]
    elif args.random:
        import random
        all_dialogues = generator.get_all_dialogues()
        all_ids = [d["id"] for d in all_dialogues]
        sample_k = min(max(1, args.random), len(all_ids))
        rng = random.Random(args.seed)
        target_ids = sorted(rng.sample(all_ids, sample_k))
        print(f"[*] Randomly selected {len(target_ids)} dialogues (Seed: {args.seed}): {', '.join(target_ids)}")

    if args.dry_run:
        print("\n[Dry Run] Configuration & Voice Allocation Matrix:")
        print(format_voice_table(
            generator,
            target_ids=target_ids,
            agent_override=args.agent_voice,
            customer_override=args.customer_voice,
            agent_speed_override=args.agent_speed,
            customer_speed_override=args.customer_speed,
            noise_type=args.noise,
            snr_db=args.snr
        ))
        print(f"\n[Acoustic Simulation] Telephony: {not args.no_telephony}, Reverb: {not args.no_reverb}")
        print(f"[Quality Control] Parakeet ASR QC: {not args.no_asr_qc} (WER threshold: {args.wer_threshold}) | UTMOS Naturalness MOS: {not args.no_utmos}")
        print(f"[Accent Representation] utter-project/mHuBERT-147 Discrete Units: {not args.no_mhubert}")
        print(f"[Pacing] Variable Silences: {not args.fixed_pause} (Range: {PAUSE_MIN_MS}-{PAUSE_MAX_MS}ms)\n")
        return

    print(f"\n[Info] Target Dialogues: {target_ids if target_ids else 'ALL 40 DIALOGUES'}")
    print(format_voice_table(
        generator,
        target_ids=target_ids,
        agent_override=args.agent_voice,
        customer_override=args.customer_voice,
        agent_speed_override=args.agent_speed,
        customer_speed_override=args.customer_speed,
        noise_type=args.noise,
        snr_db=args.snr
    ))
    print(f"\n[Acoustic Simulation] Noise: {args.noise} (SNR: {args.snr}dB) | Telephony: {not args.no_telephony} | Reverb: {not args.no_reverb}")
    print(f"[Quality Control] Parakeet ASR QC: {not args.no_asr_qc} (WER <= {args.wer_threshold}) | UTMOS MOS: {not args.no_utmos}")
    print(f"[Accent Representation] utter-project/mHuBERT-147: {not args.no_mhubert}")
    print(f"[Pacing] Variable Pauses: {not args.fixed_pause} ({PAUSE_MIN_MS}-{PAUSE_MAX_MS}ms)")
    print("\nStarting generation pipeline...\n", flush=True)

    results = generator.generate_batch(
        target_ids=target_ids,
        dry_run=False,
        noise_type=args.noise,
        snr_db=args.snr,
        telephony_filter=not args.no_telephony,
        reverb=not args.no_reverb,
        verify_asr=not args.no_asr_qc,
        wer_threshold=args.wer_threshold,
        enable_utmos=not args.no_utmos,
        enable_mhubert=not args.no_mhubert,
        variable_pauses=not args.fixed_pause,
        pause_min_ms=PAUSE_MIN_MS,
        pause_max_ms=PAUSE_MAX_MS,
        agent_voice_override=args.agent_voice,
        customer_voice_override=args.customer_voice,
        agent_speed_override=args.agent_speed,
        customer_speed_override=args.customer_speed
    )
    print(f"\n[Success] Processed {len(results)} dialogues successfully into '{RESULTS_DIR}'.", flush=True)


if __name__ == "__main__":
    main()
