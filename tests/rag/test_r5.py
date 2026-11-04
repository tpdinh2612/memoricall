"""Synthetic metric fixtures only; live ablation evidence is stored separately."""

import pytest

from scripts.rag_r5_development import metrics, rrf_rankings, unique_parents


def test_ranking_deduplicates_children_before_top_k():
    assert unique_parents(
        [
            {"parent_chunk_id": "SP-AIR-01"},
            {"parent_chunk_id": "SP-AIR-01"},
            {"parent_chunk_id": "DT-03"},
        ]
    ) == ["SP-AIR-01", "DT-03"]


def test_weighted_rrf_uses_ranks_and_unique_parents():
    assert rrf_rankings(["A", "B"], ["B", "A"], k=30, lexical_weight=0.5) == ["A", "B"]
    assert rrf_rankings(["A", "A", "B"], ["B", "A"], k=30, lexical_weight=0.5) == ["A", "B"]


def test_recall_measures_fraction_not_any_hit():
    rows = [
        {"relevant": ["A", "B"], "type": "multi_hop", "ranked": ["A", "X", "Y", "B"]},
        {"relevant": ["C"], "type": "single", "ranked": []},
        {"relevant": [], "type": "unanswerable", "ranked": []},
    ]
    result = metrics(rows, "ranked")
    assert result["denominator"] == 2
    assert result["recall_at_3"] == pytest.approx(0.25)
    assert result["btc_any_hit_at_3"] == pytest.approx(0.5)
    assert result["recall_at_5"] == pytest.approx(0.5)
    assert result["multi_hop_full_at_5"] == 1


def test_operational_missing_evidence_is_not_removed_from_denominator():
    rows = [{"relevant": ["A"], "type": "multi_hop", "evidence": [], "operational_error": True}]
    result = metrics(rows, "evidence")
    assert result["denominator"] == 1 and result["recall_at_5"] == 0
