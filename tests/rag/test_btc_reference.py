"""Synthetic reference-evaluator compatibility, never live RAG/agent quality."""

from scripts.rag_btc_review import probe


def test_new_btc_evaluator_semantics():
    report = probe()
    assert report["rag_eval_ast_unchanged"]
    assert report["validation_executed"] == 0
    assert report["probes"] == {
        "one_of_two_relevant_is_btc_any_hit": 100.0,
        "one_of_two_is_not_full_multihop": 0.0,
        "explicit_empty_retains_failure": 50.0,
        "created_order_alias": True,
        "wrong_order_not_alias": False,
    }
