"""R0 local model feasibility probe with synthetic public text; not retrieval eval."""

from __future__ import annotations

import time

from src.rag.config import RagConfig
from src.rag.preflight import cache_root


def run_smoke(config: RagConfig, *, download: bool = False) -> dict:
    import psutil
    import torch
    import torch.nn.functional as functional
    from transformers import AutoModel, AutoTokenizer

    cfg = config.embedding
    started = time.perf_counter()
    torch.set_num_threads(cfg.threads)
    options = {
        "revision": cfg.revision,
        "cache_dir": str(cache_root(config)),
        "local_files_only": not download,
        "trust_remote_code": False,
    }
    tokenizer = AutoTokenizer.from_pretrained(cfg.tokenizer_id, **options)
    model = AutoModel.from_pretrained(cfg.model_id, use_safetensors=True, **options)
    model.to(device=cfg.device, dtype=torch.float32).eval()
    load_ms = (time.perf_counter() - started) * 1000
    texts = [
        cfg.query_prefix + "Áo chật muốn đổi cỡ khác có tốn tiền không?",
        cfg.passage_prefix + "Lần đầu đổi kích cỡ miễn phí vận chuyển hai chiều.",
        cfg.passage_prefix + "Máy lọc không khí có bộ lọc bụi mịn.",
    ]
    vectors, lengths, latency = [], [], []
    with torch.inference_mode():
        for text in texts:
            tokens = tokenizer(text, return_tensors="pt", truncation=False)
            length = tokens["input_ids"].shape[1]
            if length > cfg.max_input_tokens:
                raise ValueError("SMOKE_TOKEN_BUDGET_EXCEEDED")
            lengths.append(length)
            start = time.perf_counter()
            output = model(**tokens).last_hidden_state
            mask = tokens["attention_mask"]
            pooled = output.masked_fill(~mask[..., None].bool(), 0).sum(1) / mask.sum(1)[..., None]
            vectors.append(functional.normalize(pooled, p=2, dim=1)[0])
            latency.append((time.perf_counter() - start) * 1000)
        matrix = torch.stack(vectors)
        # Warm query timing measures tokenizer + forward + pool + normalize, no DB.
        warm = []
        for _ in range(5):
            start = time.perf_counter()
            tokens = tokenizer(texts[0], return_tensors="pt", truncation=False)
            output = model(**tokens).last_hidden_state
            mask = tokens["attention_mask"]
            pooled = output.masked_fill(~mask[..., None].bool(), 0).sum(1) / mask.sum(1)[..., None]
            functional.normalize(pooled, p=2, dim=1)
            warm.append((time.perf_counter() - start) * 1000)
    norms = matrix.norm(dim=1)
    similarities = (matrix[0] @ matrix[1:].T).tolist()
    valid = (
        tuple(matrix.shape) == (3, cfg.dimension)
        and bool(torch.isfinite(matrix).all())
        and bool(torch.allclose(norms, torch.ones(3), atol=1e-5))
        and similarities[0] > similarities[1]
    )
    memory = psutil.Process().memory_info()
    return {
        "status": "ok" if valid else "failed",
        "backend": "torch_cpu_real_model",
        "synthetic_public_text_only": True,
        "qa_count": 0,
        "db_used": False,
        "model_id": cfg.model_id,
        "revision": cfg.revision,
        "space_id": cfg.space_id,
        "shape": list(matrix.shape),
        "token_counts": lengths,
        "norms": norms.tolist(),
        "similarities": similarities,
        "load_ms": load_ms,
        "forward_ms": latency,
        "warm_query_ms": warm,
        "rss_bytes": memory.rss,
        "peak_rss_bytes": getattr(memory, "peak_wset", None),
        "parameter_count": sum(p.numel() for p in model.parameters()),
        "cuda_available": torch.cuda.is_available(),
        "threads": cfg.threads,
        "duration_ms": (time.perf_counter() - started) * 1000,
    }
