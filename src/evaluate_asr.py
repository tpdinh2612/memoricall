import sys
import io
import time
import re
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

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DATA_FILE = BASE_DIR / "data" / "test" / "test_asr_performance.parquet"
RESULTS_DIR = BASE_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Vietnamese Text Normalization
PUNCTUATION_REGEX = re.compile(r"[.,?!:;\"'()\[\]{}–—\-\/…“”‘’`~@#$%^&*+=<>|\\]")

def normalize_vietnamese_text(text: str) -> str:
    if not text or not isinstance(text, str):
        return ""
    # 1. Unicode NFC
    text = unicodedata.normalize("NFC", text)
    # 2. Lowercase
    text = text.lower()
    # 3. Strip punctuation
    text = PUNCTUATION_REGEX.sub(" ", text)
    # 4. Collapse consecutive whitespace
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
                # Mean pooling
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
        # Raw WER / CER
        w_raw = jiwer.wer(r_raw if r_raw else " ", h_raw if h_raw else " ")
        c_raw = jiwer.cer(r_raw if r_raw else " ", h_raw if h_raw else " ")
        wer_raw_list.append(min(w_raw, 2.0))
        cer_raw_list.append(min(c_raw, 2.0))

        # Normalized WER / CER
        w_norm = jiwer.wer(r_norm if r_norm else " ", h_norm if h_norm else " ")
        c_norm = jiwer.cer(r_norm if r_norm else " ", h_norm if h_norm else " ")
        wer_norm_list.append(min(w_norm, 2.0))
        cer_norm_list.append(min(c_norm, 2.0))

        # Exact Match
        exact_matches.append(1.0 if r_norm == h_norm else 0.0)

    # Compute BamiBERT semantic cosine similarity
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
    print(f"\n[INFERENCE] Running Parakeet-CTC-0.6B on {len(audios_np)} samples...")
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

def run_whisper_family_inference(model_path, audios_np, srs, batch_size=8, device="cuda", model_name="Whisper"):
    print(f"\n[INFERENCE] Running {model_name} on {len(audios_np)} samples...")
    t_start_load = time.time()
    processor = AutoProcessor.from_pretrained(str(model_path))
    model = WhisperForConditionalGeneration.from_pretrained(
        str(model_path),
        dtype=None,
        low_cpu_mem_usage=False
    ).to(device, dtype=torch.float16).eval()
    print(f"  Model loaded in {time.time() - t_start_load:.2f}s")

    preds_text = []
    t0 = time.time()
    for i in range(0, len(audios_np), batch_size):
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

    elapsed = time.time() - t0
    del model, processor
    torch.cuda.empty_cache()
    return preds_text, elapsed

def main():
    parser = argparse.ArgumentParser(description="Evaluate 3 ASR models on test_asr_performance.parquet")
    parser.add_argument("--samples", type=int, default=200, help="Number of samples to evaluate (default: 200, -1 for all)")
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

    # Decode audio bytes into numpy float32 arrays
    print("[DATA] Decoding audio signals...")
    audios_np = []
    durations_sec = []
    refs_raw = []
    refs_norm = []

    for idx, row in df_eval.iterrows():
        b = row["audio"]["bytes"]
        data, sr = sf.read(io.BytesIO(b))
        # Ensure float32 mono 16kHz
        if data.dtype != np.float32:
            data = data.astype(np.float32)
        if data.ndim > 1:
            data = data.mean(axis=1)
        audios_np.append(data)
        durations_sec.append(len(data) / sr)

        t_raw = str(row["transcription"])
        refs_raw.append(t_raw)
        refs_norm.append(normalize_vietnamese_text(t_raw))

    total_audio_duration = sum(durations_sec)
    print(f"  Processed {len(audios_np)} samples | Total Audio: {total_audio_duration:.2f}s ({total_audio_duration/60:.2f} mins)")
    print(f"  Mean duration: {np.mean(durations_sec):.2f}s | Min: {np.min(durations_sec):.2f}s | Max: {np.max(durations_sec):.2f}s")

    # 2. Init BamiBERT
    bami_evaluator = BamiBERTEvaluator(device=device)

    # Model definitions
    models_config = [
        {
            "id": "parakeet-ctc-0.6b",
            "name": "NVIDIA Parakeet-CTC 0.6B (Vietnamese)",
            "hf_repo": "nvidia/parakeet-ctc-0.6b-Vietnamese",
            "architecture": "FastConformer-CTC",
            "params_millions": 600,
            "path": MODELS_DIR / "parakeet-ctc-0.6b-Vietnamese" / "parakeet-ctc-0.6b-vi.nemo",
            "runner": "parakeet",
        },
        {
            "id": "whisper-large-v3-turbo",
            "name": "OpenAI Whisper Large v3 Turbo",
            "hf_repo": "openai/whisper-large-v3-turbo",
            "architecture": "Encoder-Decoder Transformer (Seq2Seq)",
            "params_millions": 809,
            "path": MODELS_DIR / "whisper-large-v3-turbo",
            "runner": "whisper",
        },
        {
            "id": "phowhisper-large",
            "name": "VinAI PhoWhisper Large",
            "hf_repo": "vinai/PhoWhisper-large",
            "architecture": "Encoder-Decoder Transformer (Seq2Seq)",
            "params_millions": 1550,
            "path": MODELS_DIR / "PhoWhisper-large",
            "runner": "whisper",
        },
    ]

    all_model_results = {}
    detailed_df_dict = {
        "sample_idx": list(range(len(df_eval))),
        "audio_duration_sec": [round(d, 3) for d in durations_sec],
        "reference_raw": refs_raw,
        "reference_norm": refs_norm,
    }

    # 3. Run Inference & Evaluation for each model
    for mc in models_config:
        m_id = mc["id"]
        m_name = mc["name"]
        print("\n" + "=" * 60)
        print(f" Evaluating: {m_name}")
        print("=" * 60)

        if mc["runner"] == "parakeet":
            preds_raw, elapsed = run_parakeet_inference(mc["path"], audios_np, batch_size=16, device=device)
        else:
            preds_raw, elapsed = run_whisper_family_inference(
                mc["path"], audios_np, [16000]*len(audios_np), batch_size=8, device=device, model_name=m_name
            )

        preds_norm = [normalize_vietnamese_text(p) for p in preds_raw]

        # Calculate metrics
        metrics = evaluate_predictions(refs_raw, preds_raw, refs_norm, preds_norm, bami_evaluator)

        # Latency & RTF metrics
        rtf = elapsed / total_audio_duration
        latency_per_sample_ms = (elapsed / len(audios_np)) * 1000
        throughput_x = total_audio_duration / elapsed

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

        all_model_results[m_id] = {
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

        # Store in detailed table
        col_prefix = m_id.replace("-", "_")
        detailed_df_dict[f"{col_prefix}_pred_raw"] = preds_raw
        detailed_df_dict[f"{col_prefix}_pred_norm"] = preds_norm
        detailed_df_dict[f"{col_prefix}_wer_norm"] = [round(w*100, 2) for w in metrics["wer_norm"]]
        detailed_df_dict[f"{col_prefix}_cer_norm"] = [round(c*100, 2) for c in metrics["cer_norm"]]
        detailed_df_dict[f"{col_prefix}_cosine_sim"] = [round(s, 4) for s in metrics["cosine_sim"]]

    # 4. Save CSV Results
    print("\n[EXPORT] Saving CSV outputs...")
    summary_df = pd.DataFrame(list(all_model_results.values()))
    summary_csv_path = RESULTS_DIR / "asr_model_comparison_metrics.csv"
    summary_df.to_csv(summary_csv_path, index=False, encoding="utf-8-sig")
    print(f"  -> Saved summary: {summary_csv_path}")

    detailed_df = pd.DataFrame(detailed_df_dict)
    detailed_csv_path = RESULTS_DIR / "asr_predictions_detailed.csv"
    detailed_df.to_csv(detailed_csv_path, index=False, encoding="utf-8-sig")
    print(f"  -> Saved sample-level details: {detailed_csv_path}")

    # 5. Generate Markdown Report
    print("\n[REPORT] Generating Markdown Report...")
    report_md_path = RESULTS_DIR / "REPORT_ASR_BENCHMARK.md"

    # Select best performers
    best_wer_m = min(all_model_results.values(), key=lambda x: x["wer_norm_pct"])
    best_cer_m = min(all_model_results.values(), key=lambda x: x["cer_norm_pct"])
    best_sim_m = max(all_model_results.values(), key=lambda x: x["bamibert_cosine_sim"])
    fastest_m = min(all_model_results.values(), key=lambda x: x["rtf"])

    # 6. Generate Comprehensive Report (Sections 1, 2, 3, 4)
    print("\n[REPORT] Generating comprehensive Markdown benchmark report...")
    from generate_report import generate_report
    generate_report(
        summary_csv_path=summary_csv_path,
        detailed_csv_path=detailed_csv_path,
        output_md_path=report_md_path,
        dataset_name=DATA_FILE.name,
        gpu_info=f"{torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'} / CUDA {torch.version.cuda if torch.cuda.is_available() else 'N/A'}"
    )
    print("\n[COMPLETE] Evaluation pipeline completed successfully!")

if __name__ == "__main__":
    main()
