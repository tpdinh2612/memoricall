import sys
import io
import time
import torch
import soundfile as sf
import pandas as pd
import numpy as np
from pathlib import Path
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, AutoModel, PreTrainedTokenizerFast
import nemo.collections.asr as nemo_asr

sys.stdout.reconfigure(encoding="utf-8")

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "test" / "test_asr_performance.parquet"

device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"=== Using Device: {device} ({torch.cuda.get_device_name(0) if device=='cuda' else 'CPU'}) ===")

# 1. Load 1 sample from parquet
df = pd.read_parquet(DATA_FILE)
raw_bytes = df.iloc[0]["audio"]["bytes"]
audio_arr, sr = sf.read(io.BytesIO(raw_bytes))
ref_text = df.iloc[0]["transcription"]
print(f"Sample 0 ref: \"{ref_text}\" (Duration: {len(audio_arr)/sr:.2f}s)")

# 2. Test BamiBERT
print("\n--- Testing BamiBERT ---")
bamibert_cache = Path.home() / ".cache" / "huggingface" / "hub" / "models--Qualcomm-AI-Research--BamiBERT" / "snapshots"
snapshot_dirs = list(bamibert_cache.glob("*"))
tok_path = str(snapshot_dirs[0] / "tokenizer.json")
bami_tok = PreTrainedTokenizerFast(tokenizer_file=tok_path)
bami_model = AutoModel.from_pretrained("Qualcomm-AI-Research/BamiBERT").to(device).eval()

def get_bamibert_embedding(text):
    inputs = bami_tok(text, return_tensors="pt", truncation=True, max_length=512).to(device)
    with torch.no_grad():
        out = bami_model(**inputs)
        # Mean pooling
        mask = inputs["attention_mask"].unsqueeze(-1)
        emb = (out.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1)
        emb = torch.nn.functional.normalize(emb, p=2, dim=1)
    return emb

emb1 = get_bamibert_embedding(ref_text)
emb2 = get_bamibert_embedding("tôi nghĩ là tất cả")
sim = torch.cosine_similarity(emb1, emb2).item()
print(f"BamiBERT similarity test: {sim:.4f}")

# 3. Test Whisper-large-v3-turbo
print("\n--- Testing Whisper-large-v3-turbo ---")
whisper_path = str(MODELS_DIR / "whisper-large-v3-turbo")
proc_w = AutoProcessor.from_pretrained(whisper_path)
model_w = AutoModelForSpeechSeq2Seq.from_pretrained(
    whisper_path,
    torch_dtype=torch.float16 if device=="cuda" else torch.float32,
    low_cpu_mem_usage=True
).to(device).eval()

inputs_w = proc_w(audio_arr, sampling_rate=sr, return_tensors="pt")
input_features = inputs_w.input_features.to(device, dtype=torch.float16 if device=="cuda" else torch.float32)

t0 = time.time()
with torch.no_grad():
    gen_ids = model_w.generate(input_features, language="vi", task="transcribe")
pred_w = proc_w.batch_decode(gen_ids, skip_special_tokens=True)[0]
latency_w = time.time() - t0
print(f"Whisper-turbo pred: \"{pred_w}\" (Latency: {latency_w*1000:.1f}ms)")

# Free whisper memory
del model_w, proc_w
torch.cuda.empty_cache()

# 4. Test PhoWhisper-large
print("\n--- Testing PhoWhisper-large ---")
pho_path = str(MODELS_DIR / "PhoWhisper-large")
proc_p = AutoProcessor.from_pretrained(pho_path)
model_p = AutoModelForSpeechSeq2Seq.from_pretrained(
    pho_path,
    torch_dtype=torch.float16 if device=="cuda" else torch.float32,
    low_cpu_mem_usage=True
).to(device).eval()

inputs_p = proc_p(audio_arr, sampling_rate=sr, return_tensors="pt")
input_features_p = inputs_p.input_features.to(device, dtype=torch.float16 if device=="cuda" else torch.float32)

t0 = time.time()
with torch.no_grad():
    gen_ids_p = model_p.generate(input_features_p, language="vi", task="transcribe")
pred_p = proc_p.batch_decode(gen_ids_p, skip_special_tokens=True)[0]
latency_p = time.time() - t0
print(f"PhoWhisper-large pred: \"{pred_p}\" (Latency: {latency_p*1000:.1f}ms)")

# Free phowhisper memory
del model_p, proc_p
torch.cuda.empty_cache()

# 5. Test Parakeet-CTC-0.6b
print("\n--- Testing Parakeet-CTC-0.6b-Vietnamese ---")
nemo_file = str(MODELS_DIR / "parakeet-ctc-0.6b-Vietnamese" / "parakeet-ctc-0.6b-vi.nemo")
model_n = nemo_asr.models.EncDecCTCModelBPE.restore_from(nemo_file, map_location=device).eval()

# Parakeet transcribe expects audio files or numpy arrays/tensors
t0 = time.time()
pred_n_list = model_n.transcribe(audio=[audio_arr], batch_size=1)
if isinstance(pred_n_list, list) and len(pred_n_list) > 0:
    pred_n = pred_n_list[0]
    if hasattr(pred_n, "text"):
        pred_n = pred_n.text
else:
    pred_n = str(pred_n_list)
latency_n = time.time() - t0
print(f"Parakeet-CTC pred: \"{pred_n}\" (Latency: {latency_n*1000:.1f}ms)")

print("\n=== All 3 Models & BamiBERT Verified Successfully! ===")
