"""R0 preparation checks; no real DB/model and no retrieval quality claims."""

import ast
import copy
import json
import tomllib
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.rag_cli import main
from scripts.rag_validation_manifest import MANIFEST, build_manifest
from src.rag.config import ROOT, RagConfig, load_config
from src.rag.preflight import database_check, dependency_check


def test_validation_manifest_covers_each_public_qa_once():
    frozen = json.loads(MANIFEST.read_text("utf-8"))
    assert frozen == build_manifest()
    dev, valid = set(frozen["development"]), set(frozen["validation"])
    assert (len(dev), len(valid), len(dev | valid)) == (40, 20, 60)
    assert not dev & valid
    for stratum in frozen["strata"].values():
        assert stratum["development"] and stratum["validation"]
    assert "expected_answer" not in json.dumps(frozen)
    assert "relevant_chunk_ids" not in json.dumps(frozen)


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision", "main"),
        ("dimension", 768),
        ("query_prefix", ""),
        ("max_input_tokens", 513),
        ("device", "cuda"),
        ("tokenizer_revision", "0" * 40),
    ],
)
def test_config_rejects_incompatible_embedding_space(field, value):
    raw = load_config().model_dump()
    raw["embedding"][field] = value
    with pytest.raises(ValidationError):
        RagConfig.model_validate(raw)


def test_space_hash_tracks_revision_but_not_cache_or_scheduling():
    cfg = load_config()
    raw = copy.deepcopy(cfg.model_dump())
    raw["embedding"].update(cache_dir="another", threads=1)
    other = RagConfig.model_validate(raw)
    assert cfg.embedding.space_id == other.embedding.space_id
    assert cfg.config_hash != other.config_hash
    raw["embedding"].update(revision="0" * 40, tokenizer_revision="0" * 40)
    assert cfg.embedding.space_id != RagConfig.model_validate(raw).embedding.space_id


def test_missing_db_does_not_connect():
    def forbidden(*args, **kwargs):
        pytest.fail("must not connect when unconfigured")

    assert database_check(load_config(), connect=forbidden, environ={})["status"] == "unconfigured"


def test_db_check_enforces_readonly_and_uses_selects_only():
    queries = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, query):
            assert query.startswith("SELECT ")
            queries.append(query)
            return self

        def fetchone(self):
            return (1.0,) if "<=>" in queries[-1] else ("on", "17.fake")

        def fetchall(self):
            return [("vector", "0.fake")] if "pg_extension" in queries[-1] else []

    def connect(dsn, **options):
        assert dsn == "secret_dsn"
        assert "default_transaction_read_only=on" in options["options"]
        assert "statement_timeout=3000" in options["options"]
        assert options["connect_timeout"] == 3
        return FakeConnection()

    result = database_check(load_config(), connect=connect, environ={"DATABASE_URL": "secret_dsn"})
    assert result["status"] == "ok" and result["read_only"]
    assert len(queries) == 4


def test_db_error_does_not_leak_credentials():
    def broken(*args, **kwargs):
        raise RuntimeError("postgresql://user:secret_password@host/db")

    result = database_check(load_config(), connect=broken, environ={"DATABASE_URL": "secret"})
    assert result["status"] == "error"
    assert "secret" not in json.dumps(result)


def test_runtime_does_not_import_evaluator_or_migration_or_load_qa():
    for path in (ROOT / "src/rag").glob("*.py"):
        tree = ast.parse(path.read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith(
                    ("eval", "scripts", "src.memory.database")
                )
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "qa_labeled" not in node.value
                assert "expected_answer" not in node.value
                assert "relevant_chunk_ids" not in node.value


def test_manifest_rejects_missing_qa(tmp_path: Path):
    source = json.loads((ROOT / "rag/qa_labeled.json").read_text("utf-8"))
    source["questions"].pop()
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(source), encoding="utf-8")
    with pytest.raises(ValueError, match="COVERAGE_CHANGED"):
        build_manifest(path)


def test_cli_reports_missing_optional_dependencies_without_loading_model(monkeypatch, capsys):
    import builtins
    import sys

    from scripts import rag_cli

    monkeypatch.setattr(rag_cli, "dependency_check", lambda: {"status": "missing"})
    monkeypatch.setattr(rag_cli, "database_check", lambda config: {"status": "unconfigured"})
    monkeypatch.setattr(rag_cli, "docker_check", lambda: {"status": "unavailable"})
    monkeypatch.setattr(rag_cli, "hardware_check", lambda: {})
    monkeypatch.setattr(rag_cli, "model_cache_check", lambda config: {"status": "missing"})
    # Other corpus tests may already have loaded torch. Check this call's import
    # boundary rather than depending on filename/test execution order.
    previous_torch = sys.modules.get("torch")
    original_import = builtins.__import__

    def no_model_import(name, *args, **kwargs):
        assert name.split(".")[0] not in {"torch", "transformers"}
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_model_import)
    assert main(["check"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["model"]["status"] == "not_run"
    assert not report["r0_live_ready"]
    assert sys.modules.get("torch") is previous_torch


def test_cli_model_error_has_no_fake_success(monkeypatch, capsys):
    from scripts import rag_cli

    monkeypatch.setattr(rag_cli, "dependency_check", lambda: {"status": "ok"})
    monkeypatch.setattr(rag_cli, "database_check", lambda config: {"status": "ok"})
    monkeypatch.setattr(rag_cli, "docker_check", lambda: {"status": "ok"})
    monkeypatch.setattr(rag_cli, "hardware_check", lambda: {})
    monkeypatch.setattr(rag_cli, "model_cache_check", lambda config: {"status": "missing"})
    monkeypatch.setattr(rag_cli, "smoke_process", lambda *args: {"status": "error"})
    assert main(["check", "--model-smoke"]) == 1
    assert not json.loads(capsys.readouterr().out)["r0_live_ready"]


def test_dependency_version_drift_is_reported(monkeypatch):
    from src.rag import preflight

    with (ROOT / "uv.lock").open("rb") as stream:
        versions = {p["name"]: p["version"] for p in tomllib.load(stream)["package"]}
    monkeypatch.setattr(
        preflight.importlib.metadata,
        "version",
        lambda name: "0.0.0" if name == "torch" else versions[name],
    )
    result = dependency_check()
    assert result["status"] == "mismatch"
    assert result["lock_mismatches"]["torch"]["locked"] == "2.9.0+cpu"


def test_missing_optional_package_is_reported(monkeypatch):
    from src.rag import preflight

    with (ROOT / "uv.lock").open("rb") as stream:
        versions = {p["name"]: p["version"] for p in tomllib.load(stream)["package"]}

    def absent(name):
        if name == "torch":
            raise preflight.importlib.metadata.PackageNotFoundError(name)
        return versions[name]

    monkeypatch.setattr(preflight.importlib.metadata, "version", absent)
    result = dependency_check()
    assert result["status"] == "missing" and result["versions"]["torch"] is None
