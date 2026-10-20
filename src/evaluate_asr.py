import sys
import io
import time
import json
import argparse
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
import soundfile as sf
import torch
import jiwer

# Fix Windows console UTF-8 output
sys.stdout.reconfigure(encoding="utf-8")
sys.path.append(str(Path(__file__).resolve().parent))

from transformers import (
    AutoProcessor,
    WhisperForConditionalGeneration,
    AutoModel,
    PreTrainedTokenizerFast,
)
import nemo.collections.asr as nemo_asr
from generate_report import generate_report

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DATA_FILE = BASE_DIR / "data" / "test" / "test_asr_performance.parquet"
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

SUMMARY_CSV_PATH = RESULTS_DIR / "asr_model_comparison_metrics.csv"
DETAILED_CSV_PATH = RESULTS_DIR / "asr_predictions_detailed.csv"
REPORT_MD_PATH = RESULTS_DIR / "REPORT_ASR_BENCHMARK.md"

# Vietnamese Text Normalization
import re
PUNCTUATION_REGEX = re.compile(r"[.,?!:;\"'()\[\]{}–—\-\/…“”‘’`~@#$%^&*+=<>|\\]")

def normalize_vietnamese_text(text: str) -> str:
    if not text or not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.lower()
    text = PUNCTUATION_REGEX.sub(" ", text)
    text = " ".join(text.split())
    return text.strip()

# BamiBERT Semantic Evaluator
class BamiBERTEvaluator:
    def __init__(self, device: str = "cuda"):
        self.device = device
        print("\n[INIT] Initializing Qualcomm-AI-Research/BamiBERT Semantic Evaluator...")
        bamibert_cache = Path.home() / ".cache" / "huggingface" / "hub" / "models--Qualcomm-AI-Research--BamiBERT" / "snapshots"
        snapshot_dirs = list(bamibert_cache.glob("*"))
        if not snapshot_dirs:
            raise FileNotFoundError("BamiBERT snapshots not found in huggingface cache.")
        tok_file = str(snapshot_dirs[0] / "tokenizer.json")
        self.tokenizer = PreTrainedTokenizerFast(tokenizer_file=tok_file)
        if not self.tokenizer.pad_token:
            self.tokenizer.pad_token = "<pad>"
            self.tokenizer.pad_token_id = 1
        
        self.model = AutoModel.from_pretrained("Qualcomm-AI-Research/BamiBERT").to(self.device).eval()
        print("[INIT] BamiBERT loaded successfully on", self.device)

    def encode(self, texts: list[str], batch_size: int = 64) -> torch.Tensor:
        all_embeddings = []
        for i in range(0, len(texts), batch_size):
            batch_texts = [t if t.strip() else "<unk>" for t in texts[i:i+batch_size]]
            inputs = self.tokenizer(
                batch_texts,
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt"
            ).to(self.device)

            with torch.no_grad():
                out = self.model(**inputs)
                mask = inputs["attention_mask"].unsqueeze(-1)
                emb = (out.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-9)
                emb = torch.nn.functional.normalize(emb, p=2, dim=1)
                all_embeddings.append(emb.cpu())
        return torch.cat(all_embeddings, dim=0)

    def compute_cosine_similarity(self, refs: list[str], hyps: list[str]) -> list[float]:
        emb_refs = self.encode(refs)
        emb_hyps = self.encode(hyps)
        cos_sims = (emb_refs * emb_hyps).sum(dim=-1).tolist()
        return [float(np.clip(s, -1.0, 1.0)) for s in cos_sims]

def evaluate_predictions(refs_raw, hyps_raw, refs_norm, hyps_norm, bami_evaluator):
    """Compute all evaluation metrics between reference and hypothesis texts."""
    wer_raw_list = []
    cer_raw_list = []
    wer_norm_list = []
    cer_norm_list = []
    exact_matches = []

    for r_raw, h_raw, r_norm, h_norm in zip(refs_raw, hyps_raw, refs_norm, hyps_norm):
        if not r_norm.strip():
            wer_norm_list.append(0.0 if not h_norm.strip() else 1.0)
            cer_norm_list.append(0.0 if not h_norm.strip() else 1.0)
        else:
            wer_norm_list.append(float(jiwer.wer(r_norm, h_norm)))
            cer_norm_list.append(float(jiwer.cer(r_norm, h_norm)))

        if not r_raw.strip():
            wer_raw_list.append(0.0 if not h_raw.strip() else 1.0)
            cer_raw_list.append(0.0 if not h_raw.strip() else 1.0)
        else:
            wer_raw_list.append(float(jiwer.wer(r_raw, h_raw)))
            cer_raw_list.append(float(jiwer.cer(r_raw, h_raw)))

        exact_matches.append(1 if r_norm == h_norm else 0)

    print("  Computing BamiBERT Cosine Similarities...")
    cosine_sims = bami_evaluator.compute_cosine_similarity(refs_raw, hyps_raw)

    return {
        "wer_raw": wer_raw_list,
        "cer_raw": cer_raw_list,
        "wer_norm": wer_norm_list,
        "cer_norm": cer_norm_list,
        "cosine_sim": cosine_sims,
        "exact_match": exact_matches,
    }

def run_parakeet_inference(model_path, audios_np, batch_size=16, device="cuda"):
    print(f"\n[INFERENCE] Running Parakeet-CTC-0.6B on {len(audios_np)} samples (Batch: {batch_size})...")
    t_start_load = time.time()
    nemo_model = nemo_asr.models.EncDecCTCModelBPE.restore_from(str(model_path), map_location=device).eval()
    print(f"  Model loaded in {time.time() - t_start_load:.2f}s")

    t0 = time.time()
    raw_preds = nemo_model.transcribe(audio=audios_np, batch_size=batch_size)
    elapsed = time.time() - t0

    preds_text = []
    for r in raw_preds:
        if hasattr(r, "text"):
            preds_text.append(r.text)
        elif isinstance(r, str):
            preds_text.append(r)
        else:
            preds_text.append(str(r))

    del nemo_model
    torch.cuda.empty_cache()
    return preds_text, elapsed

def run_whisper_family_inference(model_path, audios_np, batch_size=4, device="cuda", model_name="Whisper", ckpt_id=""):
    print(f"\n[INFERENCE] Running {model_name} on {len(audios_np)} samples (Batch: {batch_size})...")
    ckpt_path = RESULTS_DIR / f".ckpt_{ckpt_id}.json"
    preds_text = []
    start_idx = 0
    t_accum = 0.0

    if ckpt_path.exists():
        try:
            with open(ckpt_path, "r", encoding="utf-8") as f:
                ckpt = json.load(f)
            if ckpt.get("total") == len(audios_np):
                preds_text = ckpt.get("predictions", [])
                t_accum = ckpt.get("elapsed", 0.0)
                start_idx = len(preds_text)
                print(f"  [RESUME] Found checkpoint: {start_idx}/{len(audios_np)} samples already completed.")
        except Exception as e:
            print(f"  [WARN] Failed reading checkpoint: {e}")

    if start_idx < len(audios_np):
        t_start_load = time.time()
        processor = AutoProcessor.from_pretrained(str(model_path))
        model = WhisperForConditionalGeneration.from_pretrained(
            str(model_path),
            low_cpu_mem_usage=False
        ).to(device, dtype=torch.float16).eval()
        print(f"  Model loaded in {time.time() - t_start_load:.2f}s | VRAM: {torch.cuda.memory_allocated()/1e9:.2f} GB")

        t0 = time.time()
        for i in range(start_idx, len(audios_np), batch_size):
            batch_audios = audios_np[i : i + batch_size]
            inputs = processor(batch_audios, sampling_rate=16000, return_tensors="pt", padding=True)
            input_features = inputs.input_features.to(device, dtype=torch.float16)

            with torch.no_grad():
                predicted_ids = model.generate(
                    input_features,
                    language="vi",
                    task="transcribe",
                    max_new_tokens=128,
                )
            batch_decoded = processor.batch_decode(predicted_ids, skip_special_tokens=True)
            preds_text.extend(batch_decoded)

            # Prevent memory fragmentation in PyTorch c10 allocator
            if (i // batch_size) % 20 == 0:
                torch.cuda.empty_cache()

            # Save checkpoint every 100 samples
            if len(preds_text) % 100 == 0 or len(preds_text) == len(audios_np):
                t_now = time.time() - t0 + t_accum
                rate = (len(preds_text) - start_idx) / max(time.time() - t0, 0.001)
                eta_s = (len(audios_np) - len(preds_text)) / max(rate, 0.001)
                print(f"  [{len(preds_text)}/{len(audios_np)}] ({(len(preds_text)/len(audios_np))*100:.1f}%) | Speed: {rate:.1f} s/s | ETA: {eta_s/60:.1f}m")
                with open(ckpt_path, "w", encoding="utf-8") as f:
                    json.dump({"total": len(audios_np), "predictions": preds_text, "elapsed": t_now}, f, ensure_ascii=False)

        elapsed = time.time() - t0 + t_accum
        del model, processor
        torch.cuda.empty_cache()
    else:
        elapsed = t_accum

    return preds_text, elapsed

def main():
    parser = argparse.ArgumentParser(description="ASR Benchmark Evaluation Suite for Vietnamese")
    parser.add_argument("--samples", type=int, default=200, help="Number of samples (-1 for all 7500)")
    parser.add_argument("--models", type=str, default="all", help="Models to run: all, parakeet, whisper-turbo, phowhisper (comma-separated)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling")
    args = parser.parse_args()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("=" * 70)
    print("        ASR BENCHMARK EVALUATION SUITE FOR VIETNAMESE")
    print(f"Device: {device} ({torch.cuda.get_device_name(0) if device=='cuda' else 'CPU'})")
    print("=" * 70)

    # 1. Load Data
    print(f"\n[DATA] Loading test dataset: {DATA_FILE}")
    df = pd.read_parquet(DATA_FILE)
    total_in_file = len(df)
    print(f"  Total samples available: {total_in_file}")

    if 0 < args.samples < total_in_file:
        print(f"  Sampling {args.samples} rows with seed={args.seed}...")
        df_eval = df.sample(n=args.samples, random_state=args.seed).reset_index(drop=True)
    else:
        df_eval = df.reset_index(drop=True)

    print(f"[DATA] Decoding audio signals for {len(df_eval)} samples...")
    audios_np = []
    durations_sec = []
    refs_raw = []

    for i in range(len(df_eval)):
        row = df_eval.iloc[i]
        audio_entry = row["audio"]
        if isinstance(audio_entry, dict):
            if "bytes" in audio_entry and audio_entry["bytes"] is not None:
                arr, sr = sf.read(io.BytesIO(audio_entry["bytes"]))
            elif "array" in audio_entry:
                arr = np.array(audio_entry["array"], dtype=np.float32)
                sr = audio_entry.get("sampling_rate", 16000)
            else:
                arr = np.zeros(16000, dtype=np.float32)
                sr = 16000
        else:
            arr = np.zeros(16000, dtype=np.float32)
            sr = 16000

        if len(arr.shape) > 1:
            arr = arr.mean(axis=1)
        durations_sec.append(len(arr) / sr)
        audios_np.append(arr.astype(np.float32))
        refs_raw.append(str(row["transcription"]))

    total_audio_duration = sum(durations_sec)
    refs_norm = [normalize_vietnamese_text(r) for r in refs_raw]
    print(f"  Processed {len(audios_np)} samples | Total Audio: {total_audio_duration:.2f}s ({total_audio_duration/60:.2f} mins)")

    # 2. Init BamiBERT
    bami_evaluator = BamiBERTEvaluator(device=device)

    # Model definitions
    all_models_config = [
        {
            "id": "parakeet-ctc-0.6b",
            "name": "NVIDIA Parakeet-CTC 0.6B (Vietnamese)",
            "architecture": "FastConformer-CTC",
            "params_millions": 600,
            "path": MODELS_DIR / "parakeet-ctc-0.6b-Vietnamese" / "parakeet-ctc-0.6b-vi.nemo",
            "runner": "parakeet",
            "batch_size": 16,
        },
        {
            "id": "whisper-large-v3-turbo",
            "name": "OpenAI Whisper Large v3 Turbo",
            "architecture": "Encoder-Decoder Transformer (Seq2Seq)",
            "params_millions": 809,
            "path": MODELS_DIR / "whisper-large-v3-turbo",
            "runner": "whisper",
            "batch_size": 8,
        },
        {
            "id": "phowhisper-large",
            "name": "VinAI PhoWhisper Large",
            "architecture": "Encoder-Decoder Transformer (Seq2Seq)",
            "params_millions": 1550,
            "path": MODELS_DIR / "PhoWhisper-large",
            "runner": "whisper",
            "batch_size": 4,  # Safe batch size to prevent c10.dll OOM/crashes
        },
    ]

    # Filter models to run
    selected_arg = args.models.strip().lower()
    if selected_arg == "all":
        models_config = all_models_config
    else:
        chosen_ids = [s.strip() for s in selected_arg.split(",")]
        models_config = [m for m in all_models_config if any(c in m["id"] for c in chosen_ids)]
        if not models_config:
            print(f"[ERROR] No matching models found for: {args.models}")
            return

    # Load existing detailed DataFrame if exists, or initialize
    if DETAILED_CSV_PATH.exists():
        try:
            detailed_df = pd.read_csv(DETAILED_CSV_PATH)
            if len(detailed_df) != len(df_eval):
                detailed_df = pd.DataFrame({
                    "sample_idx": list(range(len(df_eval))),
                    "audio_duration_sec": [round(d, 3) for d in durations_sec],
                    "reference_raw": refs_raw,
                    "reference_norm": refs_norm,
                })
        except Exception:
            detailed_df = pd.DataFrame({
                "sample_idx": list(range(len(df_eval))),
                "audio_duration_sec": [round(d, 3) for d in durations_sec],
                "reference_raw": refs_raw,
                "reference_norm": refs_norm,
            })
    else:
        detailed_df = pd.DataFrame({
            "sample_idx": list(range(len(df_eval))),
            "audio_duration_sec": [round(d, 3) for d in durations_sec],
            "reference_raw": refs_raw,
            "reference_norm": refs_norm,
        })

    # Load existing summary metrics if exists
    if SUMMARY_CSV_PATH.exists():
        try:
            summary_df = pd.read_csv(SUMMARY_CSV_PATH)
        except Exception:
            summary_df = pd.DataFrame()
    else:
        summary_df = pd.DataFrame()

    # 3. Run Inference & Evaluation for each model INCREMENTALLY
    for mc in models_config:
        m_id = mc["id"]
        m_name = mc["name"]
        col_prefix = m_id.replace("-", "_")

        print("\n" + "=" * 60)
        print(f" Evaluating: {m_name}")
        print("=" * 60)

        if mc["runner"] == "parakeet":
            preds_raw, elapsed = run_parakeet_inference(mc["path"], audios_np, batch_size=mc["batch_size"], device=device)
        else:
            preds_raw, elapsed = run_whisper_family_inference(
                mc["path"], audios_np, batch_size=mc["batch_size"], device=device, model_name=m_name, ckpt_id=m_id
            )

        preds_norm = [normalize_vietnamese_text(p) for p in preds_raw]

        # Calculate metrics strictly from predictions
        metrics = evaluate_predictions(refs_raw, preds_raw, refs_norm, preds_norm, bami_evaluator)

        rtf = elapsed / max(total_audio_duration, 0.001)
        latency_per_sample_ms = (elapsed / max(len(audios_np), 1)) * 1000
        throughput_x = total_audio_duration / max(elapsed, 0.001)

        avg_wer_raw = np.mean(metrics["wer_raw"]) * 100
        avg_cer_raw = np.mean(metrics["cer_raw"]) * 100
        avg_wer_norm = np.mean(metrics["wer_norm"]) * 100
        avg_cer_norm = np.mean(metrics["cer_norm"]) * 100
        avg_cosine_sim = np.mean(metrics["cosine_sim"])
        exact_match_pct = np.mean(metrics["exact_match"]) * 100

        print(f"\n--- Results Summary for {m_name} ---")
        print(f"  * Normalized WER:       {avg_wer_norm:.2f}%")
        print(f"  * Normalized CER:       {avg_cer_norm:.2f}%")
        print(f"  * Raw WER:              {avg_wer_raw:.2f}%")
        print(f"  * Raw CER:              {avg_cer_raw:.2f}%")
        print(f"  * BamiBERT Cosine Sim:  {avg_cosine_sim:.4f}")
        print(f"  * Exact Match Rate:     {exact_match_pct:.2f}%")
        print(f"  * Total Time:           {elapsed:.2f}s")
        print(f"  * Real-Time Factor:     {rtf:.4f} (Speedup: {throughput_x:.1f}x real-time)")
        print(f"  * Avg Latency / Sample: {latency_per_sample_ms:.1f} ms")

        # Save into detailed_df
        detailed_df[f"{col_prefix}_pred_raw"] = preds_raw
        detailed_df[f"{col_prefix}_pred_norm"] = preds_norm
        detailed_df[f"{col_prefix}_wer_norm"] = [round(w*100, 2) for w in metrics["wer_norm"]]
        detailed_df[f"{col_prefix}_cer_norm"] = [round(c*100, 2) for c in metrics["cer_norm"]]
        detailed_df[f"{col_prefix}_cosine_sim"] = [round(s, 4) for s in metrics["cosine_sim"]]

        # Save into summary_df
        row_dict = {
            "model_id": m_id,
            "model_name": m_name,
            "architecture": mc["architecture"],
            "parameters_m": mc["params_millions"],
            "wer_norm_pct": round(avg_wer_norm, 2),
            "cer_norm_pct": round(avg_cer_norm, 2),
            "wer_raw_pct": round(avg_wer_raw, 2),
            "cer_raw_pct": round(avg_cer_raw, 2),
            "bamibert_cosine_sim": round(avg_cosine_sim, 4),
            "exact_match_pct": round(exact_match_pct, 2),
            "inference_time_sec": round(elapsed, 2),
            "rtf": round(rtf, 4),
            "speedup_factor": round(throughput_x, 1),
            "latency_ms_per_sample": round(latency_per_sample_ms, 1),
        }

        if not summary_df.empty and "model_id" in summary_df.columns and (summary_df["model_id"] == m_id).any():
            for k, v in row_dict.items():
                summary_df.loc[summary_df["model_id"] == m_id, k] = v
        else:
            summary_df = pd.concat([summary_df, pd.DataFrame([row_dict])], ignore_index=True)

        # 4. IMMEDIATELY EXPORT TO DISK AFTER THIS MODEL FINISHES!
        print(f"\n[AUTO-SAVE] Saving results for {m_name}...")
        summary_df.to_csv(SUMMARY_CSV_PATH, index=False, encoding="utf-8-sig")
        detailed_df.to_csv(DETAILED_CSV_PATH, index=False, encoding="utf-8-sig")
        print(f"  -> Saved {SUMMARY_CSV_PATH.name} and {DETAILED_CSV_PATH.name}")

        # 5. IMMEDIATELY UPDATE MARKDOWN REPORT!
        print("[AUTO-REPORT] Regenerating REPORT_ASR_BENCHMARK.md...")
        generate_report(
            summary_csv_path=SUMMARY_CSV_PATH,
            detailed_csv_path=DETAILED_CSV_PATH,
            output_md_path=REPORT_MD_PATH,
            dataset_name=DATA_FILE.name
        )

    print("\n[COMPLETE] Evaluation completed successfully!")

if __name__ == "__main__":
    main()
