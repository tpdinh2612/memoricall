"""Check the customer-specific live-history projection without modifying DB."""

from scripts.ingest_btc_history import _pairs, prepare


def test_c004_history_is_ordered_and_excludes_labels_and_pii() -> None:
    customer, dialogues, digest = prepare("C004")
    assert customer["phone"] == "0952059972"
    assert [d["id"] for d in dialogues] == ["D93", "D94", "D95", "D293"]
    pairs = [pair for dialogue in dialogues for pair in _pairs(dialogue)]
    assert len(pairs) == 12
    text = " ".join(part for pair in pairs for part in pair)
    assert "HikePro" in text
    assert "0952059972" not in text
    assert "82 Lạch Tray" not in text
    assert "[địa chỉ giao hàng đã ẩn]" in text
    assert len(digest) == 64


def test_spoken_phone_and_unanswered_turn_are_preserved_safely() -> None:
    _, dialogues, _ = prepare("C004")
    first = _pairs(dialogues[0])
    assert first[-1][0].startswith("[khách cung cấp số điện thoại")
    third = _pairs(dialogues[2])
    assert third[-1][1] == ""
