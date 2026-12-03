"""Build the source-only Kaggle bundle and exactly three notebook shells."""

from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "kaggle_m1_eval"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect() -> tuple[list[Path], list[str]]:
    included: set[Path] = set()
    for base in ("src", "eval", "scripts", "config", "schemas", "migrations", "prompts"):
        folder = ROOT / base
        if folder.exists():
            included.update(p for p in folder.rglob("*") if p.is_file())
    included.update((ROOT / "pyproject.toml", ROOT / "requirements.txt", ROOT / "uv.lock"))
    included.update((ROOT / "catalog" / name for name in (
        "products.csv", "products.json", "inventory_timeline.json", "promotions.json")))
    included.update((ROOT / "policy").glob("*.md"))
    include_tests = {
        "tests/test_m1_eval_routing.py", "tests/test_m1_eval_business_adapter.py",
        "tests/test_live_mcp.py", "tests/test_m1_scoring_privacy.py",
        "tests/test_prepare_m1_dataset.py",
    }
    included.update(ROOT / path for path in include_tests if (ROOT / path).exists())
    excluded: list[str] = []
    safe: list[Path] = []
    for path in included:
        rel = path.relative_to(ROOT).as_posix()
        if (not path.is_file() or path.name == ".env" or path.suffix in {".pyc", ".pyo"}
                or any(part in {"__pycache__", ".cache", ".venv", ".git"} for part in path.parts)
                or (rel.startswith("src/") and path.suffix != ".py")
                or rel.startswith("eval/reports/") or rel.startswith("eval/artifacts/")):
            excluded.append(rel)
        else:
            safe.append(path)
    # Scenario transcripts, gold, CRM history and any generated evaluation results are
    # intentionally separate private inputs and never enter the source archive.
    excluded.extend(["test_set/m1_frozen/** (scoring data kept separate)",
                     "test_set/public_sample/** (scenario data kept separate)",
                     "data/splits/** (source transcripts and split kept separate)",
                     "catalog/crm_seed.json (identity/history data excluded)",
                     ".env, .git, .venv, local caches, reports/eval/**"])
    return sorted(set(safe)), sorted(set(excluded))


def _cell(source: str, cell_type: str = "code") -> dict:
    common = {"metadata": {}}
    lines = source.splitlines(keepends=True)
    if cell_type == "markdown":
        return {"cell_type": "markdown", "source": lines, **common}
    return {"cell_type": "code", "execution_count": None, "outputs": [],
            "source": lines, **common}


def _notebook(title: str, cells: list[dict]) -> dict:
    return {"cells": [_cell(title, "markdown"), *cells],
            "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                           "name": "python3"},
                         "language_info": {"name": "python", "version": "3.12"}},
            "nbformat": 4, "nbformat_minor": 5}


def build() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    files, excluded = _collect()
    archive = OUT / "memoricall_kaggle_eval_source.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in files:
            zf.write(path, path.relative_to(ROOT).as_posix())
    commit = subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}",
                             "rev-parse", "HEAD"], cwd=ROOT, text=True,
                            capture_output=True).stdout.strip() or None
    diff = subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}",
                           "diff", "--binary"], cwd=ROOT, capture_output=True).stdout
    status = subprocess.run(["git", "-c", f"safe.directory={ROOT.as_posix()}",
                             "status", "--short"], cwd=ROOT, text=True,
                            capture_output=True).stdout.splitlines()
    manifest = {
        "created_date": date.today().isoformat(), "git_commit": commit,
        "dirty": bool(status), "dirty_paths": [line[3:] for line in status],
        "dirty_diff_sha256": hashlib.sha256(diff).hexdigest(),
        "archive": archive.name, "archive_sha256": sha(archive),
        "included_files": [{"path": p.relative_to(ROOT).as_posix(),
                            "sha256": sha(p), "size_bytes": p.stat().st_size} for p in files],
        "excluded_inventory": excluded,
        "privacy_boundary": "Scenario transcripts, frozen gold, source split and CRM identities are not in this ZIP.",
        "model": json.loads((ROOT / "eval/kaggle_model_config.json").read_text(encoding="utf-8")),
        "status": "source archive built; external scenario/database/wheel assets and Kaggle execution remain unverified",
    }
    (OUT / "source_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False,
                                                           indent=2) + "\n", encoding="utf-8")

    nb01 = _notebook("""# 01 — prepare offline M1 assets (CPU, Internet ON)

This notebook prepares pinned model snapshots and a Linux wheelhouse. It does not upload or publish outputs. It hard-fails if the source archive or pinned dependency artifacts are missing. A portable PostgreSQL/business/RAG dump must be supplied as a separate verified input; it is not synthesized from benchmark gold or customer history.""", [
        _cell("""from pathlib import Path
import hashlib, json, os, platform, shutil, subprocess, sys, zipfile
from huggingface_hub import snapshot_download

assert platform.system() == "Linux", platform.platform()
assert sys.version_info[:2] == (3, 12), sys.version
WORK = Path('/kaggle/working/memoricall_offline_assets')
WORK.mkdir(parents=True, exist_ok=True)
ASSET_INPUT = Path('/kaggle/input/memoricall-source')
SOURCE_ZIP = ASSET_INPUT / 'memoricall_kaggle_eval_source.zip'
assert SOURCE_ZIP.is_file(), 'Attach the source ZIP Kaggle Dataset as memoricall-source.'
"""),
        _cell("""manifest_path = ASSET_INPUT / 'source_manifest.json'
manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
h = hashlib.sha256(SOURCE_ZIP.read_bytes()).hexdigest()
assert h == manifest['archive_sha256'], 'Source ZIP checksum mismatch.'
source_root = WORK / 'source'
source_root.mkdir(exist_ok=True)
with zipfile.ZipFile(SOURCE_ZIP) as zf:
    zf.extractall(source_root)
sys.path.insert(0, str(source_root))
MODEL = json.loads((source_root / 'eval/kaggle_model_config.json').read_text())
"""),
        _cell("""models = WORK / 'models'
runtime_model = snapshot_download(repo_id=MODEL['runtime_model'], revision=MODEL['revision'],
                                  local_dir=models / 'runtime_llm')
rag_cfg = (source_root / 'config/rag.toml').read_text(encoding='utf-8')
import re
embed_id = re.search(r'model_id = "([^"]+)"', rag_cfg).group(1)
embed_rev = re.search(r'revision = "([0-9a-f]{40})"', rag_cfg).group(1)
snapshot_download(repo_id=embed_id, revision=embed_rev,
                  local_dir=models / 'multilingual_e5_small')
"""),
        _cell("""# Resolve Linux/Python wheels here; the GPU notebook later installs only from this wheelhouse.
wheelhouse = WORK / 'wheels'
wheelhouse.mkdir(exist_ok=True)
subprocess.run([sys.executable, '-m', 'pip', 'download', '--only-binary=:all:',
                '--dest', str(wheelhouse), 'vllm==0.10.2', 'fastapi>=0.115,<1',
                'uvicorn>=0.30,<1', 'psycopg[binary]>=3.2,<4', 'pgvector==0.4.1',
                'mcp>=2,<3', 'transformers==4.57.1', 'safetensors==0.6.2',
                'huggingface-hub<1'], check=True)
"""),
        _cell("""# Attach memoricall-eval-data as a separate private Kaggle Dataset.
# This loader verifies hashes and copies label-free runtime inputs only. It never opens
# memoricall-scoring-gold, which must remain detached until the separate scoring stage.
from eval.kaggle_dataset_loader import verify_eval_root
EVAL_INPUT = Path('/kaggle/input/memoricall-eval-data')
eval_root, eval_payload = verify_eval_root(EVAL_INPUT)
data_target = WORK / 'evaluation_data'
shutil.copytree(eval_root, data_target, dirs_exist_ok=True)
assert not (data_target / 'm1_frozen_gold').exists()
assert not (data_target / 'scoring_manifest.json').exists()
print(json.dumps({'runtime_datasets': [x['kind'] for x in
    json.loads((eval_root / 'seed_manifest.json').read_text())['runtime_datasets']],
    'database_tables': len(eval_payload['tables']), 'gold_loaded': False}, indent=2))
"""),
        _cell("""# Hash every prepared artifact for NB02/NB03. No upload is performed.
rows=[]
for p in sorted(WORK.rglob('*')):
    if p.is_file():
        rows.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(WORK).as_posix()}")
(WORK / 'checksums.sha256').write_text('\\n'.join(rows)+'\\n', encoding='utf-8')
print(json.dumps({'asset_root': str(WORK), 'files_hashed': len(rows),
                  'model_revision': MODEL['revision'], 'embedding_revision': embed_rev}, indent=2))
"""),
    ])

    def gpu_cells(arm: str) -> list[dict]:
        config = "baseline_no_memory" if arm == "baseline" else "full"
        return [
            _cell("""from pathlib import Path
import json, os, platform, shutil, subprocess, sys, time
assert platform.system() == 'Linux'
assert shutil.which('nvidia-smi'), 'Select GPU L4 x4.'
gpu_info = subprocess.check_output(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'], text=True)
assert len(gpu_info.strip().splitlines()) == 4, gpu_info
INPUT = Path('/kaggle/input/memoricall-offline-assets')
WORK = Path('/kaggle/working')
sys.path.insert(0, str(INPUT / 'source'))
"""),
            _cell("""# Fail closed on any missing or altered mounted file before installation.
from eval.kaggle_offline_assets import verify_sha256_manifest, force_local_inference
verified = verify_sha256_manifest(INPUT, INPUT / 'checksums.sha256')
"""),
            _cell("""# Internet-off: unset external providers and permit only loopback LLM/database endpoints.
os.environ.update({'HF_HUB_OFFLINE':'1', 'TRANSFORMERS_OFFLINE':'1',
                   'HF_DATASETS_OFFLINE':'1', 'PIP_NO_INDEX':'1'})
for key in ('OPENAI_API_KEY','GEMINI_API_KEY','OPENROUTER_API_KEY'):
    os.environ.pop(key, None)
"""),
            _cell("""# Install only from the mounted wheelhouse. No network fallback is permitted.
subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-index',
                '--find-links', str(INPUT / 'wheels'), '-e', str(INPUT / 'source')], check=True)
"""),
            _cell("""# Restore the verified PostgreSQL/pgvector dump into a clean local instance.
# `kaggle_bootstrap.json` is emitted by NB01 and must include pinned Debian package hashes,
# pg_dump fingerprint, schema version and an explicit clean-state proof.
bootstrap = json.loads((INPUT / 'database/kaggle_bootstrap.json').read_text())
assert bootstrap['clean_state_verified'] is True
assert bootstrap['contains_calls'] is False and bootstrap['contains_memory'] is False
assert bootstrap['contains_orders'] is False
raise RuntimeError('PostgreSQL offline restore helper is not yet verified for the Kaggle image; see readiness report.')
"""),
            _cell(f"""# Selected arm: {config}. Runtime provider, prompts and business tools are shared across arms.
ARM = {config!r}
MODEL_CONFIG = json.loads((INPUT / 'source/eval/kaggle_model_config.json').read_text())
MODEL_PATH = INPUT / 'models/runtime_llm'
force_local_inference(MODEL_PATH)
"""),
            _cell("""# Start local vLLM only after validating the model and all four L4 devices.
# No provider fallback and no public bind address.
raise RuntimeError('Notebook execution is held until the offline PostgreSQL restore helper is supplied and tested.')
"""),
            _cell("""# Smoke, sequential one-arm replay, independent annotation candidates, and scoring gate.
# Gold is opened only by the scoring process after runtime and annotation have finished.
raise RuntimeError('Do not score until annotation review, PII-safe assertions and latency evidence pass the unchanged BTC gate.')
"""),
        ]

    nb02 = _notebook("""# 02 — M1 Baseline evaluation (GPU L4 x4, Internet OFF)

This notebook is configured for `baseline_no_memory`; it retains current-call context, Query Processor, policy RAG, business tools, and guardrails. Only cross-session Memory is disabled. It refuses to continue until the offline DB restore helper is verified.""", gpu_cells("baseline"))
    nb03 = _notebook("""# 03 — M1 Full evaluation (GPU L4 x4, Internet OFF)

This notebook is configured for `full`; it uses the same Qwen3-8B model, vLLM setup, prompts, sampling and tools as NB02, with cross-session Memory enabled. It refuses to continue until the offline DB restore helper is verified.""", gpu_cells("full"))
    notebooks = {
        "01_prepare_offline_assets.ipynb": nb01,
        "02_m1_baseline_eval.ipynb": nb02,
        "03_m1_full_eval.ipynb": nb03,
    }
    for name, notebook in notebooks.items():
        (OUT / name).write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
    checksums = [f"{sha(p)}  {p.name}" for p in sorted(OUT.iterdir()) if p.is_file()
                 and p.name != "checksums.sha256"]
    (OUT / "checksums.sha256").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    build()
