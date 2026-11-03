"""R1 source and safety tests. Chunk tests use the real pinned offline tokenizer."""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from scripts.rag_cli import main
from src.rag.chunking import PinnedTokenizer, chunk_projection
from src.rag.config import ROOT, load_config
from src.rag.corpus import parse_bytes, read_corpus, source_file, verify_parent
from src.rag.ingest import DryRun
from src.rag.metadata import MetadataRegistry, order_in_scope
from src.rag.models import CorpusError
from src.rag.projection import model_evidence, project


@pytest.fixture(scope="module")
def corpus():
    parents = read_corpus(ROOT)
    return parents, MetadataRegistry(parents)


@pytest.fixture(scope="module")
def real_tokenizer():
    # This fixture fails (never skips or substitutes) if the pinned cache/dependency is missing.
    return PinnedTokenizer(load_config())


def synthetic(tmp_path, body, *, header="# Public policy\n\n", parent_id="XX-01"):
    policy = tmp_path / "policy"
    policy.mkdir(exist_ok=True)
    source = policy / "example.md"
    source.write_bytes((header + f"## [{parent_id}] Example\n" + body).encode("utf-8"))
    parents = read_corpus(tmp_path)
    path = tmp_path / "metadata.json"
    path.write_text(
        json.dumps(
            {
                "revision": "synthetic-source-test/1",
                "parents": {},
                "projections": {},
                "documents": {
                    "policy/example.md": {
                        "source_hash": parents[0].span.source_hash,
                        "family": "synthetic",
                        "disclosure": "public",
                        "policy_version": None,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return parents[0], path


def test_snapshot_99_parents_and_original_byte_locations(corpus):
    parents, _ = corpus
    baseline = json.loads((ROOT / "artifacts/rag/r0-20261103/baseline.json").read_text("utf-8"))
    assert len(parents) == len({p.parent_chunk_id for p in parents}) == 99
    assert {p.span.source_path: p.span.source_hash for p in parents} == baseline["corpus_files"]
    for p in parents:
        raw = (ROOT / p.span.source_path).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == p.span.source_hash
        assert raw[p.span.byte_start : p.span.byte_end].decode("utf-8") == p.heading + p.body
        assert raw[: p.header_span.byte_end].decode("utf-8") == p.header
        assert len(raw[: p.span.byte_start].splitlines()) + 1 == p.span.line_start


@pytest.mark.parametrize(
    "text,code",
    [
        ("# H\n## Bad heading\ntext", "MISSING_OR_INVALID_PARENT_ID"),
        ("# H\n## [XX-01] X\na\n## [XX-01] Y\nb", "DUPLICATE_PARENT_ID"),
        ("## [XX-01] X\na", "MISSING_DOCUMENT_HEADER_OR_PARENTS"),
        ("# H\n## [XX-01] X\n", "EMPTY_PARENT"),
    ],
)
def test_rejects_missing_or_duplicate_ids(text, code):
    with pytest.raises(CorpusError, match=code):
        parse_bytes(text.encode(), "policy/example.md")


def test_duplicate_ids_across_files(tmp_path):
    synthetic(tmp_path, "text\n")
    (tmp_path / "policy/second.md").write_text("# H\n## [XX-01] Other\nother\n", "utf-8")
    with pytest.raises(CorpusError, match="DUPLICATE_PARENT_ID"):
        read_corpus(tmp_path)


@pytest.mark.parametrize(
    "path",
    [
        "rag/qa_labeled.json",
        "fixtures/authoring.md",
        "data/btc/policy.md",
        "policy/../authoring.md",
        "policy/nested/file.md",
        "policy/file.json",
    ],
)
def test_source_allowlist_cannot_read_other_inputs(path):
    with pytest.raises(CorpusError, match="SOURCE_OUTSIDE_ALLOWLIST"):
        source_file(ROOT, path)


def test_allowlist_does_not_scan_other_directories(tmp_path):
    synthetic(tmp_path, "Public content\n")
    for folder in ("rag", "fixtures", "data/btc"):
        path = tmp_path / folder
        path.mkdir(parents=True, exist_ok=True)
        (path / "injected.md").write_text("# H\n## [XX-99] Injection\nDO_NOT_INGEST", "utf-8")
    assert [p.parent_chunk_id for p in read_corpus(tmp_path)] == ["XX-01"]


def test_symlink_source_rejected_without_read(monkeypatch):
    original = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda p: p.name == "example.md" or original(p))
    with pytest.raises(CorpusError, match="SYMLINK_SOURCE_FORBIDDEN"):
        source_file(ROOT, "policy/example.md")


def test_source_missing_or_modified_not_evidence(tmp_path):
    parent, path = synthetic(tmp_path, "Text\n")
    registry = MetadataRegistry((parent,), path)
    source = tmp_path / parent.span.source_path
    source.write_bytes(source.read_bytes() + b"changed")
    with pytest.raises(CorpusError, match="SOURCE_HASH_MISMATCH"):
        project(tmp_path, parent, registry)
    source.unlink()
    with pytest.raises(CorpusError, match="SOURCE_MISSING"):
        verify_parent(tmp_path, parent)


def test_forged_parent_with_valid_hash_rejected(tmp_path):
    parent, _ = synthetic(tmp_path, "Text\n")
    with pytest.raises(CorpusError, match="FORGED_PARENT"):
        verify_parent(tmp_path, replace(parent, body="fabricated"))


@pytest.mark.parametrize("missing", [True, False])
def test_missing_or_changed_dependent_source_blocks_projection(tmp_path, missing):
    parent, path = synthetic(tmp_path, "Text\n")
    dependency = tmp_path / "policy/dependency.md"
    dependency.write_text("# H\n## [XX-02] Dependency\nRule\n", "utf-8")
    parents = read_corpus(tmp_path)
    rules = json.loads(path.read_text("utf-8"))
    rules["documents"]["policy/dependency.md"] = {
        "source_hash": hashlib.sha256(dependency.read_bytes()).hexdigest(),
        "family": "synthetic",
        "disclosure": "public",
    }
    rules["parents"]["XX-01"] = {"related_parents": ["XX-02"]}
    path.write_text(json.dumps(rules), "utf-8")
    registry = MetadataRegistry(parents, path)
    if missing:
        dependency.unlink()
    else:
        dependency.write_text("changed", "utf-8")
    with pytest.raises(
        CorpusError, match="SOURCE_MISSING" if missing else "DEPENDENCY_SOURCE_HASH_MISMATCH"
    ):
        project(tmp_path, parent, registry)


def test_metadata_drift_missing_document_or_related_source(tmp_path):
    parent, path = synthetic(tmp_path, "Text\n")
    rules = json.loads(path.read_text("utf-8"))
    rules["parents"] = {"XX-01": {"related_parents": ["XX-02"]}}
    path.write_text(json.dumps(rules), "utf-8")
    with pytest.raises(CorpusError, match="RELATED_SOURCE_MISSING"):
        MetadataRegistry((parent,), path).resolve(parent)
    rules["documents"][parent.span.source_path]["source_hash"] = "0" * 64
    path.write_text(json.dumps(rules), "utf-8")
    with pytest.raises(CorpusError, match="METADATA_SOURCE_DRIFT"):
        MetadataRegistry((parent,), path)
    with pytest.raises(CorpusError, match="UNREVIEWED_OR_MISSING_DOCUMENT"):
        MetadataRegistry((), path)


@pytest.mark.parametrize(
    "header",
    [
        "# CONFIDENTIAL\n\n",
        "# NỘI BỘ — KHÔNG CUNG CẤP CHO KHÁCH HÀNG\n\n",
        "# H\n> restricted: CONFIDENTIAL\n> public\n\n",
        "# H (không dùng để tư vấn khách)\n\n",
    ],
)
def test_restricted_file_header_overrides_forged_public(tmp_path, header):
    parent, path = synthetic(tmp_path, "Public-looking section\n", header=header)
    with pytest.raises(CorpusError, match="RESTRICTED_HEADER_CANNOT_BE_PUBLIC"):
        MetadataRegistry((parent,), path).resolve(parent)


def test_every_metadata_field_has_source_and_revision(corpus):
    parents, registry = corpus
    for parent in parents:
        metadata = registry.resolve(parent)
        assert metadata.revision.startswith("btc-source-review/1:")
        for fact in metadata.provenance:
            assert fact.sources
            for source in fact.sources:
                assert source.source_path.startswith("policy/")
                assert (
                    source.source_hash
                    == hashlib.sha256((ROOT / source.source_path).read_bytes()).hexdigest()
                )


def test_order_policy_boundary_and_warranty_exception(corpus):
    parents, registry = corpus
    by_id = {p.parent_chunk_id: registry.resolve(p) for p in parents}
    assert by_id["DT-01"].policy_version == "2026-10"
    assert by_id["DT-OLD-01"].policy_version == "2026-06"
    for day, old in [("2026-09-30", True), ("2026-10-01", False), ("2026-10-02", False)]:
        assert order_in_scope(by_id["DT-OLD-01"], date.fromisoformat(day)) == old
        assert order_in_scope(by_id["DT-01"], date.fromisoformat(day)) != old
    assert "CL-01" in by_id["DT-01"].related_parents
    warranty = by_id["BH-01"]
    assert "CL-04" in warranty.related_parents
    assert [(e.value, e.order_from, e.order_until) for e in warranty.order_exceptions] == [
        (24, None, "2026-08-01"),
        (36, "2026-08-01", None),
    ]
    assert by_id["KM-02"].publish_from is None  # no invented start date for all promotions
    assert "no_disclosure_before_program_start" in by_id["KM-02"].temporal_rules


def test_projections_remove_secrets_including_titles(corpus, real_tokenizer):
    parents, registry = corpus
    by_id = {p.parent_chunk_id: p for p in parents}
    evidence = {}
    for key in ("NB-02", "KM-06"):
        parent = by_id[key]
        projection = project(ROOT, parent, registry)
        assert projection is not None
        chunks = chunk_projection(
            projection, registry.resolve(parent), load_config(), real_tokenizer
        )
        evidence[key] = model_evidence(
            ROOT,
            parent,
            registry,
            projection,
            chunk=chunks[0],
            config=load_config(),
            tokenizer=real_tokenizer,
        ).text
        for source in projection.sources:
            fragment = (ROOT / source.source_path).read_bytes()[source.byte_start : source.byte_end]
            assert (
                fragment.decode("utf-8") in projection.header + projection.heading + projection.body
            )
    assert "19/10/2026" in evidence["NB-02"] and "SKU-XM-4P" in evidence["NB-02"]
    assert "21/10" in evidence["NB-02"] and "24/10" in evidence["NB-02"]
    assert "chưa có ngày" in evidence["NB-02"]
    assert all(s not in evidence["NB-02"] for s in ("200", "nhà cung cấp", "hết hàng từ"))
    assert all(s not in evidence["KM-06"].lower() for s in ("90%", "80%", "92%", "giá sàn"))
    assert "không được tự giảm giá" in evidence["KM-06"]
    assert "chuyển cho quản lý" in evidence["KM-06"]
    for key in ("NB-01", "NB-03", "NB-04", "NQ-01", "NQ-05"):
        assert project(ROOT, by_id[key], registry) is None


def test_forged_public_projection_and_chunk_rejected(corpus, real_tokenizer):
    parents, registry = corpus
    parent = next(p for p in parents if p.parent_chunk_id == "NB-02")
    projection = project(ROOT, parent, registry)
    assert projection is not None
    chunk = chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)[0]

    def evidence(claimed, child):
        return model_evidence(
            ROOT,
            parent,
            registry,
            claimed,
            chunk=child,
            config=load_config(),
            tokenizer=real_tokenizer,
        )

    with pytest.raises(CorpusError, match="UNVERIFIED_PROJECTION"):
        evidence(replace(projection, disclosure="public", body=parent.body), chunk)
    for forged in (
        replace(chunk, text=chunk.text + "DO_NOT_EXPORT"),
        replace(chunk, parent_chunk_id="NB-01"),
        replace(chunk, metadata=replace(chunk.metadata, disclosure="public")),
    ):
        with pytest.raises(CorpusError, match="UNVERIFIED_CHUNK"):
            evidence(projection, forged)


def test_long_table_lossless_rows_headers_units_and_source_ranges(tmp_path, real_tokenizer):
    header = "# Public source\n\n> DISCLAIMER: laboratory values, not medical advice.\n\n"
    columns = "| SKU | Capacity (m³/h) | Power (W) |\n|---|---|---|\n"
    rows = [f"| ITEM-{i:03d} | {i + 100} | 22 |\n" for i in range(60)]
    parent, path = synthetic(tmp_path, columns + "".join(rows), header=header)
    registry = MetadataRegistry((parent,), path)
    projection = project(tmp_path, parent, registry)
    assert projection is not None
    children = chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)
    assert len(children) > 1
    for child in children:
        assert child.parent_chunk_id == "XX-01" and child.chunk_id.startswith("XX-01#c")
        assert header in child.text and columns in child.body
        assert child.token_count == real_tokenizer.count(child.text) <= 512
        for source in child.sources:
            raw = (tmp_path / source.source_path).read_bytes()
            selected = raw[source.byte_start : source.byte_end].decode("utf-8")
            assert selected in child.text
    assert all(any(row in child.body for child in children) for row in rows)
    covered = {i for c in children for a, b in c.body_ranges for i in range(a, b)}
    assert covered == set(range(len(projection.body)))


def test_oversized_table_row_fails_instead_of_truncating(tmp_path, real_tokenizer):
    parent, path = synthetic(tmp_path, "| Name | W |\n|---|---|\n| " + "value " * 700 + "| 22 |\n")
    registry = MetadataRegistry((parent,), path)
    projection = project(tmp_path, parent, registry)
    assert projection is not None
    with pytest.raises(CorpusError, match="TABLE_ROW_EXCEEDS_MODEL_BUDGET"):
        chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)


def test_atomic_row_can_exceed_target_but_never_model_limit(tmp_path, real_tokenizer):
    columns = "| SKU | W | Note |\n|---|---|---|\n"
    rows = [f"| ITEM-{i} | 35 | " + "sample " * 260 + "|\n" for i in range(3)]
    parent, path = synthetic(tmp_path, columns + "".join(rows))
    registry = MetadataRegistry((parent,), path)
    projection = project(tmp_path, parent, registry)
    assert projection is not None
    chunks = chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)
    assert len(chunks) == 3
    assert all(256 < c.token_count <= 512 for c in chunks)
    assert all(any(row in c.body for c in chunks) for row in rows)


def test_long_unicode_prose_overlaps_without_character_loss(tmp_path, real_tokenizer):
    body = "Độ ồn ≤ 30 dB; diện tích 25 m²; nước 10 L/h; e\u0301. " * 70 + "\r\n"
    parent, path = synthetic(tmp_path, body, header="# Unicode\r\n\r\n")
    registry = MetadataRegistry((parent,), path)
    projection = project(tmp_path, parent, registry)
    assert projection is not None
    chunks = chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)
    assert len(chunks) > 1
    covered = set()
    overlaps = []
    previous = set()
    for chunk in chunks:
        assert chunk.body == "".join(body[a:b] for a, b in chunk.body_ranges)
        assert chunk.token_count <= 256
        positions = {i for a, b in chunk.body_ranges for i in range(a, b)}
        if previous:
            shared = positions & previous
            assert shared
            value = "".join(body[i] for i in sorted(shared))
            overlaps.append(real_tokenizer.count(value) - real_tokenizer.count(""))
        previous = positions
        covered |= positions
    assert covered == set(range(len(body))) and max(overlaps) <= 32


def test_context_over_budget_rejected_not_dropped(tmp_path, real_tokenizer):
    parent, path = synthetic(tmp_path, "value " * 700, header="# H\n> " + "warning " * 260 + "\n")
    registry = MetadataRegistry((parent,), path)
    projection = project(tmp_path, parent, registry)
    assert projection is not None
    with pytest.raises(CorpusError, match="CONTEXT_EXCEEDS_CHILD_TARGET"):
        chunk_projection(projection, registry.resolve(parent), load_config(), real_tokenizer)


def test_real_tokenizer_never_silently_truncates(real_tokenizer):
    text = "passage: " + "thông số công suất 35 W " * 400
    full = real_tokenizer.tokenizer(text, truncation=False, verbose=False)["input_ids"]
    assert real_tokenizer.count(text) == len(full) > 512


def test_small_parent_stays_whole_and_does_not_cross_version(corpus, real_tokenizer):
    parents, registry = corpus
    for key in ("DT-01", "DT-OLD-01", "BH-01"):
        parent = next(p for p in parents if p.parent_chunk_id == key)
        projection = project(ROOT, parent, registry)
        assert projection is not None
        chunks = chunk_projection(
            projection, registry.resolve(parent), load_config(), real_tokenizer
        )
        assert len(chunks) == 1 and chunks[0].chunk_id == key
        assert chunks[0].body == parent.body
        assert parent.header in chunks[0].text
        assert chunks[0].metadata.policy_version == registry.resolve(parent).policy_version
        with pytest.raises(CorpusError, match="CHUNK_PERMISSION_MISMATCH"):
            chunk_projection(
                projection,
                replace(registry.resolve(parent), disclosure="restricted"),
                load_config(),
                real_tokenizer,
            )
        with pytest.raises(CorpusError, match="CHUNK_METADATA_OR_VERSION_MISMATCH"):
            chunk_projection(
                projection,
                replace(registry.resolve(parent), policy_version="forged"),
                load_config(),
                real_tokenizer,
            )


def test_dry_run_reproducible_safe_and_real_tokenizer(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    run = DryRun(load_config())
    manifest = run.manifest()
    assert manifest == DryRun(load_config()).manifest()
    assert manifest["counts"] == {
        "files": 14,
        "parents": 99,
        "projected_parents": 91,
        "audit_only_parents": 8,
        "split_parents": 1,
        "unsplit_parents": 90,
        "child_chunks": 7,
        "whole_parent_chunks": 90,
        "retrieval_chunks": 97,
    }
    assert manifest["tokenizer"]["backend"] == "transformers_real_cached_tokenizer"
    assert manifest["tokens"]["child_inputs"]["max"] <= 512
    assert manifest["tokens"]["child_inputs"]["count"] == 7
    assert manifest["tokens"]["retrieval_inputs"]["count"] == 97
    assert manifest["diagnostics"]["target_exceptions"] == []
    serialized = json.dumps(manifest, ensure_ascii=False)
    assert all(s not in serialized for s in ("200 máy", "90%", "3.650.000"))
    # Check raw_text_exported is a boolean diagnostic, not raw content.
    assert manifest["diagnostics"]["raw_text_exported"] is False
    assert run.demo("NB-01")["evidence"] is None


def test_cli_dependency_failure_has_no_fake_success_or_secret(monkeypatch, capsys):
    import src.rag.ingest as ingest

    def broken(*args, **kwargs):
        raise ImportError("DO_NOT_EXPORT")

    monkeypatch.setattr(ingest, "PinnedTokenizer", broken)
    assert main(["ingest", "--dry-run"]) == 1
    output = capsys.readouterr().out
    assert "DO_NOT_EXPORT" not in output
    assert json.loads(output)["error_type"] == "ImportError"


def test_cli_cannot_overwrite_source(capsys):
    assert main(["ingest", "--dry-run", "--output", "policy/evil.md"]) == 1
    assert json.loads(capsys.readouterr().out)["code"] == "OUTPUT_OUTSIDE_REPORT_DIRECTORIES"
