"""Transcribe BTC audio with NVIDIA Parakeet-CTC 0.6B and score against gold."""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.reference_eval import wer_cer  # noqa: E402
from src.agent.asr import ParakeetTranscriber  # noqa: E402

MODEL_ID = "nvidia/parakeet-ctc-0.6b-Vietnamese"
DEFAULT_MODEL = ROOT / "models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo"


def _plain(value: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFD", value.lower())
        if unicodedata.category(char) != "Mn"
    ).replace("đ", "d")


def _product_from_text(text: str) -> str | None:
    normalized = _plain(text)
    aliases = {
        "SKU-AP-X": ("airpure x", "air pure x"),
        "SKU-AP-Y": ("airpure y", "air pure y"),
        "SKU-XM-4P": ("xiaomi 4 pro", "xiaomi smart 4 pro", "xiao mi bon po ro", "xiao mi 4 pro"),
        "SKU-XM-4L": ("xiaomi 4 lite", "smart 4 lite"),
        "SKU-SN-CAS": ("urban classic",),
        "SKU-SN-RUN2": ("runlite 2 pro", "runlite 2"),
    }
    return next(
        (sku for sku, names in aliases.items() if any(name in normalized for name in names)),
        None,
    )


def extract_entities(text: str) -> dict:
    """Conservative text-only extraction; missing entities remain missing."""
    t = _plain(text)
    entities = {}
    sku = _product_from_text(text)
    if sku:
        entities["sku"] = sku
    room = re.search(r"\b(\d{1,3})\s*(?:m2|met vuong)", t)
    if room:
        entities["room_area_m2"] = int(room[1])
    budget = re.search(r"(?:ngan sach|tam)\s*(\d+(?:[.,]\d+)?)\s*trieu", t)
    if budget:
        entities["budget_vnd"] = int(float(budget[1].replace(",", ".")) * 1_000_000)
    if "tre nho" in t or "be nho" in t:
        entities["has_children"] = True
    if "hoi chong" in t or "hoi ong xa" in t:
        entities["blocker"] = "can hoi chong"
    if "hoi vo" in t:
        entities["blocker"] = "can hoi vo"
    phone = re.search(r"(?<!\d)0\d{9}(?!\d)", t)
    if phone:
        entities["phone"] = phone[0]
    order = re.search(r"\bOD\d{6}\b", text, re.I)
    if order:
        entities["order_id"] = order[0].upper()
    return entities


def _audio_path(audio_dir: Path, dialogue_id: str) -> Path | None:
    for ext in (".wav", ".flac"):
        path = audio_dir / (dialogue_id + ext)
        if path.is_file():
            return path
    return None


def transcribe(
    audio_dir: Path, model_path: Path, out_dir: Path,
    *, device: str = "auto", batch_size: int = 4,
) -> dict:
    if not model_path.is_file():
        raise FileNotFoundError(f"Parakeet checkpoint missing: {model_path}")
    gold = json.loads((ROOT / "asr/ground_truth.json").read_text(encoding="utf-8"))
    paths = {d["id"]: _audio_path(audio_dir, d["id"]) for d in gold["dialogues"]}
    present = {k: v for k, v in paths.items() if v is not None}
    if not present:
        raise FileNotFoundError(f"No Dxx.wav/flac files in {audio_dir}")
    model = ParakeetTranscriber(model_path, device=device)
    hypotheses = {}
    start = perf_counter()
    entries = list(present.items())
    for offset in range(0, len(entries), batch_size):
        chunk = entries[offset:offset + batch_size]
        predictions = model.transcribe_batch(
            [path for _, path in chunk], batch_size=batch_size,
        )
        for (dialogue_id, _), text in zip(chunk, predictions, strict=True):
            hypotheses[dialogue_id] = {
                "text": text, "entities": extract_entities(text),
            }
        print(f"ASR {len(hypotheses)}/{len(present)}", file=sys.stderr)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ground_truth.json").write_text(
        json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    (out_dir / "hypotheses.json").write_text(
        json.dumps(hypotheses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    report = {
        "model_id": MODEL_ID, "checkpoint": str(model_path),
        "device": model.device, "n_audio": len(hypotheses),
        "n_gold": len(gold["dialogues"]), "elapsed_s": round(perf_counter() - start, 2),
        "metrics": wer_cer(str(out_dir)),
    }
    (out_dir / "asr_benchmark.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, required=True)
    parser.add_argument("--model-path", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--out", type=Path, default=Path("artifacts/agent_eval/asr"))
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    parser.add_argument("--batch-size", type=int, default=4)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    try:
        report = transcribe(
            args.audio_dir, args.model_path, args.out,
            device=args.device, batch_size=args.batch_size,
        )
    except (FileNotFoundError, ImportError, RuntimeError) as exc:
        print(json.dumps({"status": "pending", "reason": str(exc)}, ensure_ascii=False))
        raise SystemExit(1) from None
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
