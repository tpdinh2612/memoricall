import sys
import io
import pandas as pd
import numpy as np
import soundfile as sf
from pathlib import Path

# Fix Windows console UTF-8 output
sys.stdout.reconfigure(encoding="utf-8")

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "test" / "test_asr_performance.parquet"

def explore():
    print(f"=== Reading Dataset: {DATA_FILE} ===")
    if not DATA_FILE.exists():
        print(f"[ERROR] File not found: {DATA_FILE}", file=sys.stderr)
        return

    df = pd.read_parquet(DATA_FILE)
    print(f"Total Rows: {len(df)}")
    print(f"Columns: {list(df.columns)}")
    print("\nDataFrame Info:")
    print(df.dtypes)

    first_row = df.iloc[0].to_dict()
    print("\n--- First Row Sample ---")
    audio_obj = first_row.get("audio", {})
    if isinstance(audio_obj, dict):
        raw_bytes = audio_obj.get("bytes")
        if raw_bytes:
            arr, sr = sf.read(io.BytesIO(raw_bytes))
            dur = len(arr) / sr
            print(f"  audio (decoded): sampling_rate={sr}, num_samples={len(arr)}, duration={dur:.2f}s, dtype={arr.dtype}")
        elif "array" in audio_obj:
            arr = audio_obj["array"]
            sr = audio_obj.get("sampling_rate", 16000)
            dur = len(arr) / sr
            print(f"  audio (pre-decoded): sampling_rate={sr}, num_samples={len(arr)}, duration={dur:.2f}s")
    print(f"  transcription: \"{first_row.get('transcription')}\"")

    # Sample statistics across 200 samples to be fast
    sample_size = min(300, len(df))
    sampled_df = df.sample(n=sample_size, random_state=42)
    durations = []
    sample_rates = set()
    for _, r in sampled_df.iterrows():
        b = r["audio"].get("bytes")
        if b:
            data, sr = sf.read(io.BytesIO(b))
            durations.append(len(data) / sr)
            sample_rates.add(sr)

    all_texts = df["transcription"].dropna().astype(str).tolist()
    word_counts = [len(t.split()) for t in all_texts]
    char_lengths = [len(t) for t in all_texts]

    if durations:
        print(f"\n--- Audio Duration Statistics (Estimated from {sample_size} samples) ---")
        print(f"  Sampling rates:  {sample_rates}")
        print(f"  Min duration:    {np.min(durations):.2f}s")
        print(f"  Max duration:    {np.max(durations):.2f}s")
        print(f"  Mean duration:   {np.mean(durations):.2f}s")
        print(f"  Median duration: {np.median(durations):.2f}s")
        est_total_hours = (np.mean(durations) * len(df)) / 3600
        print(f"  Estimated total dataset duration: {est_total_hours:.2f} hours")

    print("\n--- Transcription Statistics (Full 3,750 samples) ---")
    print(f"  Total valid text samples: {len(all_texts)}")
    print(f"  Avg word count:           {np.mean(word_counts):.1f} words (median: {np.median(word_counts):.1f})")
    print(f"  Min / Max word count:     {np.min(word_counts)} / {np.max(word_counts)}")
    print(f"  Avg character length:     {np.mean(char_lengths):.1f} chars")

    print("\n--- 5 Sample Transcriptions ---")
    indices = [0, 100, 500, 1000, 2000]
    for i in indices:
        if i < len(df):
            print(f"  Sample #{i:4d}: \"{df.iloc[i]['transcription']}\"")

if __name__ == "__main__":
    explore()
