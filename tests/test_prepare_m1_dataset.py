"""Deterministic data and evaluation safety gates."""

from __future__ import annotations

import copy
import json

import pytest

from eval.build_scenarios import build
from eval.freeze_scenarios import validate as validate_freeze
from eval.run_eval import _load_scenarios, _trace, _utterance
from eval.seed_identity import load as load_eval_identities
from scripts.ingest_eval_catalog import prepare as prepare_catalog
from scripts.ingest_history import prepare as prepare_history
from scripts.prepare_dataset import audit, clean, near_pairs, split
from scripts.validate_post_split import validate as validate_post_split


def row(cid: str, session: int, dialogue_id: str, text: str,
        phone: str | None = None) -> dict:
    return {"id": dialogue_id, "customer_id": cid, "customer_phone":
            phone or f"09{int(cid[1:]):08d}", "session_num": session,
            "call_date": f"2026-10-{14 + session:02d}", "modality": "chat",
            "channel": "zalo_chat", "turns": [
                {"idx": 1, "speaker": "C", "text": text, "entities": {}}]}


def test_exact_duplicate_keeps_one_and_conflicting_key_quarantines():
    first = row("C901", 1, "D1", "Xin chào")
    duplicate = {**copy.deepcopy(first), "id": "D2"}
    conflict = row("C902", 1, "D3", "Mẫu A")
    conflict2 = row("C902", 1, "D4", "Mẫu B")
    rows = [first, duplicate, conflict, conflict2]
    cleaned, removed, quarantined = clean(rows, audit(rows, source_hash="test"))
    assert [x["id"] for x in cleaned] == ["D1"]
    assert removed == [{"id": "D2", "kept_id": "D1",
                        "reason": "exact_record_duplicate"}]
    assert {x["id"] for x in quarantined} == {"D3", "D4"}


def test_customer_and_shared_phone_split_is_reproducible():
    rows = [row(f"C{i:03d}", session, f"D{i}-{session}",
                f"Khách {i} hỏi sản phẩm {session}")
            for i in range(1, 9) for session in (1, 2)]
    rows[2]["customer_phone"] = rows[0]["customer_phone"]
    rows[3]["customer_phone"] = rows[0]["customer_phone"]
    a, b, manifest = split(rows, seed=42, dev_ratio=0.6, near=[])
    a2, b2, manifest2 = split(rows, seed=42, dev_ratio=0.6, near=[])
    assert a == a2 and b == b2 and manifest["dev_customer_ids"] == manifest2[
        "dev_customer_ids"]
    assert {x["customer_id"] for x in a}.isdisjoint(x["customer_id"] for x in b)
    assert {x["customer_phone"] for x in a}.isdisjoint(x["customer_phone"] for x in b)


def test_near_duplicate_customers_stay_in_one_arm():
    sentence = "Tôi hỏi máy lọc không khí cho phòng ngủ rộng hai mươi lăm mét vuông"
    rows = [row(f"C{i:03d}", 1, f"D{i}", f"Khách khác số {i} hỏi giày")
            for i in range(901, 909)]
    rows[0]["turns"][0]["text"] = sentence + " màu trắng"
    rows[1]["turns"][0]["text"] = sentence + " màu đen"
    near = near_pairs(rows, threshold=0.5)
    assert any(set(pair["customers"]) == {"C901", "C902"} for pair in near)
    dev, test, _ = split(rows, seed=42, dev_ratio=0.6, near=near)
    assert not ({"C901", "C902"} & {x["customer_id"] for x in dev}
                and {"C901", "C902"} & {x["customer_id"] for x in test})


def test_scenario_drafts_do_not_invent_gold():
    rows = [row(f"C{i:03d}", session, f"D{i}-{session}",
                f"Tôi cần sản phẩm {session}") for i in range(1, 4)
            for session in (1, 2)]
    drafts = build(rows)
    assert len(drafts) == 3
    assert all(d["review_status"].startswith("needs_") for d in drafts)
    assert all("success_if" not in call for d in drafts
               for call in d["calls"].values())


def test_official_runner_rejects_unreviewed_scenario(tmp_path):
    scenario = {"scenario_id": "DRAFT", "review_status": "needs_gold",
                "calls": {"call_1": {"customer_turns": ["Alo"]}}}
    (tmp_path / "DRAFT.json").write_text(json.dumps(scenario), encoding="utf-8")
    with pytest.raises(ValueError, match="Frozen M1"):
        _load_scenarios(tmp_path, smoke=False)


def test_raw_trace_marks_unreviewed_metrics():
    result = {"config": "full", "customer_text": "xin chào",
              "agent_text": "chào bạn", "tool_calls": [],
              "metrics": {"chat_ttft_ms": None, "chat_total_latency_ms": 70}}
    trace = _trace(result, run_id="r", scenario_id="s", call="call_1",
                   turn=1, brief_ms=10)
    assert trace["questions"] is None and trace["claims"] is None
    # BTC defines non-streaming TTFT as total response time.
    assert trace["latency"]["ttft_ms"] == 70
    assert trace["annotation_status"] == "needs_independent_review"


def test_conditional_customer_replay_fails_without_reviewed_branch():
    spec = {"if_agent_contains": "mẫu A", "text": "Đúng mẫu A",
            "else_text": "Tôi hỏi mẫu khác"}
    assert _utterance(spec, "Bên em có mẫu A") == "Đúng mẫu A"
    assert _utterance(spec, "Bên em có mẫu B") == "Tôi hỏi mẫu khác"
    with pytest.raises(ValueError, match="no reviewed"):
        _utterance({"if_agent_contains": "mẫu A", "text": "Đúng"}, "mẫu B")


def test_dev_import_scope_and_catalog_snapshot():
    from pathlib import Path

    data, bundle, summary = prepare_history(Path("data/splits/dev.json"))
    manifest = json.loads(Path("data/splits/split_manifest.json").read_text(
        encoding="utf-8"))
    assert summary["dialogues"] == len(manifest["dev_conversation_ids"])
    assert {d["id"] for d in data["dialogues"]}.isdisjoint(
        manifest["test_conversation_ids"])
    assert {s.customer_id for s in bundle.sessions}.isdisjoint(
        manifest["test_customer_ids"])
    assert summary["profile_customers"] == len(bundle.customers)
    assert all(session.started_at and session.ended_at for session in bundle.sessions)
    assert len({(session.customer_id, session.started_at) for session in bundle.sessions}) == len(
        bundle.sessions)
    catalog, _ = prepare_catalog()
    assert len(catalog) == 136


def test_freeze_rejects_unreviewed_gold():
    with pytest.raises(ValueError, match="Need at least"):
        validate_freeze([], set())


def test_actual_split_and_candidate_trajectories_are_customer_isolated():
    from pathlib import Path

    report = validate_post_split()
    assert all(report["checks"].values())
    assert report["audio"]["metadata_exact_matches"] == report["audio"][
        "conversation_files"]
    rows = json.loads(Path("data/splits/test.json").read_text(encoding="utf-8"))[
        "dialogues"]
    by_id = {row["id"]: row for row in rows}
    drafts = build(rows)
    assert len(drafts) >= 25
    assert len({d["customer_id"] for d in drafts}) == len(drafts)
    for draft in drafts:
        sources = [by_id[item] for item in draft["source_dialogue_ids"]]
        assert len({row["scenario_ref"].split(" ", 1)[0] for row in sources}) == 1
        assert [row["session_num"] for row in sources] == list(
            range(1, len(sources) + 1))
        assert [row["call_date"] for row in sources] == sorted(
            row["call_date"] for row in sources)


def test_public_sample_identity_seed_has_no_history_or_gold():
    from pathlib import Path

    bundle = load_eval_identities(Path("test_set/public_sample"))
    assert len(bundle.customers) == 7
    assert not bundle.sessions
    assert len({customer.customer_id for customer in bundle.customers}) == 7
    scenarios, _ = _load_scenarios(Path("test_set/public_sample"), smoke=True)
    assert len(scenarios) == 7


def test_runner_rejects_nonfresh_evaluation_database(tmp_path, monkeypatch):
    from argparse import Namespace
    from eval import run_eval

    (tmp_path / "sample.json").write_text(json.dumps({
        "scenario_id": "sample", "customer_phone": "0900000001",
        "calls": {"call_1": {"customer_turns": ["Alo"]}},
    }), encoding="utf-8")
    common = {"catalog_fingerprint": "same", "catalog_count": 1,
              "model_provider": "fake", "model_id": "fake",
              "policy_source_fingerprint": "same", "business_date_mode": "wall_clock",
              "rag_corpus_version": "corpus", "rag_space_id": "space",
              "rag_dense_ready": True,
              "live_call_count": 0, "live_turn_count": 0,
              "imported_customer_count": 0, "memory_session_count": 0}
    monkeypatch.setattr(run_eval, "_environment", lambda url, _: {
        **common, "database_fingerprint": url,
        "live_call_count": 1 if url.endswith("full") else 0})
    monkeypatch.setenv("AGENT_API_TOKEN", "test-token")
    args = Namespace(dataset=tmp_path, smoke=True,
                     configs=["baseline_no_memory", "full"],
                     baseline_url="http://baseline", full_url="http://full",
                     resume=False, run_id="freshness-check", round=0)
    with pytest.raises(ValueError, match="not fresh"):
        run_eval.execute(args)


def test_reviewed_btc_export_requires_measured_latency_and_labels(tmp_path, monkeypatch):
    from argparse import Namespace
    from eval import run_eval

    monkeypatch.setattr(run_eval, "ROOT", tmp_path)
    monkeypatch.setattr(run_eval, "_load_scenarios", lambda *_args, **_kwargs: (
        [{"scenario_id": "s", "calls": {"call_1": {}}}], {"s.json": "digest"}))
    out = tmp_path / "reports/eval/export-check"
    (out / "annotations").mkdir(parents=True)
    (out / "manifest.json").write_text(json.dumps({
        "scenario_hashes": {"s.json": "digest"}, "status": "needs_annotation",
        "expected_turns_per_config": 1,
    }), encoding="utf-8")
    for config in ("full", "baseline_no_memory"):
        raw = _trace({"config": config, "customer_text": "Alo",
                      "agent_text": "Xin chào", "tool_calls": [],
                      "metrics": {"chat_ttft_ms": None,
                                  "chat_total_latency_ms": 50}},
                     run_id="export-check", scenario_id="s", call="call_1",
                     turn=1, brief_ms=10, customer_input_mode="chat_teencode")
        # Streaming traces need separately measured first-visible-content evidence.
        raw["latency"]["streaming_transport"] = "streaming"
        raw["latency"]["ttft_ms"] = None
        (out / f"{config}.raw.jsonl").write_text(
            json.dumps(raw, ensure_ascii=False) + "\n", encoding="utf-8")
        review = {"config": config, "scenario_id": "s", "call": "call_1", "turn": 1,
                  "annotation_reviewed_by": "reviewer", "questions": [],
                  "facts_used": [], "claims": []}
        (out / "annotations" / f"{config}.jsonl").write_text(
            json.dumps(review, ensure_ascii=False) + "\n", encoding="utf-8")
    args = Namespace(dataset=tmp_path, smoke=False, run_id="export-check")
    with pytest.raises(ValueError, match="measured evidence"):
        run_eval.export_reviewed(args)
    for config in ("full", "baseline_no_memory"):
        path = out / "annotations" / f"{config}.jsonl"
        review = json.loads(path.read_text(encoding="utf-8"))
        review.update({"ttft_ms": 20,
                       "ttft_ms_evidence": "client streaming first-content timestamp"})
        path.write_text(json.dumps(review, ensure_ascii=False) + "\n", encoding="utf-8")
    run_eval.export_reviewed(args)
    for config in ("full", "baseline_no_memory"):
        row = json.loads((out / f"{config}.jsonl").read_text(encoding="utf-8"))
        assert row["latency"]["ttft_ms"] == 20
        assert row["questions"] == [] and row["claims"] == []
        assert row["call_brief_latency_ms"] == 10
