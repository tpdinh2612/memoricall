"""Validate package integrity, notebook syntax/count and source ZIP exclusions."""

from __future__ import annotations

import ast
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path


def validate(folder: Path) -> dict:
    expected = {"01_prepare_offline_assets.ipynb", "02_m1_baseline_eval.ipynb",
                "03_m1_full_eval.ipynb"}
    notebooks = {path.name for path in folder.glob("*.ipynb")}
    if notebooks != expected:
        raise ValueError(f"Expected exactly three notebooks, got {sorted(notebooks)}")
    for name in expected:
        notebook = json.loads((folder / name).read_text(encoding="utf-8"))
        if notebook.get("nbformat") != 4:
            raise ValueError(f"Unsupported notebook format: {name}")
        for idx, cell in enumerate(notebook.get("cells", [])):
            if cell.get("cell_type") == "code":
                ast.parse("".join(cell.get("source", [])), filename=f"{name}:cell-{idx}")
    archive = folder / "memoricall_kaggle_eval_source.zip"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = json.loads((folder / "source_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("archive_sha256") != digest:
        raise ValueError("Source ZIP hash differs from source manifest")
    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        forbidden = [name for name in names if name == ".env" or name.startswith((
            ".git/", ".venv/", "test_set/", "data/splits/")) or name.endswith("crm_seed.json")]
        if forbidden:
            raise ValueError(f"Forbidden files in source ZIP: {forbidden[:5]}")
        with tempfile.TemporaryDirectory(prefix="m1-kaggle-zip-") as temp:
            zf.extractall(temp)
            if not (Path(temp) / "eval/run_eval.py").is_file():
                raise ValueError("Source ZIP extraction is missing eval/run_eval.py")
    return {"notebook_count": len(notebooks), "notebook_code_cells_syntax": "pass",
            "archive_sha256": digest, "archive_entries": len(names),
            "zip_extract": "pass", "forbidden_files": 0}


if __name__ == "__main__":
    print(json.dumps(validate(Path(__file__).resolve().parents[1] / "kaggle_m1_eval"),
                     ensure_ascii=False, indent=2))
