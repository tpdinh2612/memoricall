"""Read-only checks for the normalized ASR fixtures; standard library only.

Run from any directory: python synthetic_asr/scripts/verify_asr_sanity.py
"""
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
NUMERIC = set("price_vnd room_area_m2 budget_vnd delivery_days warranty_months competitor_price_vnd return_days min_free_ship_vnd bulky_fee_vnd size_old size_new exchange_fee_vnd".split())
BOOLEAN = {"has_children", "in_stock"}
STRING = set("sku promo_expiry blocker payment order_id phone color".split())
DIGITS = "không một hai ba bốn năm sáu bảy tám chín".split()

NUMBERS = {
    0: "không", 2: "hai", 7: "bảy", 12: "mười hai", 14: "mười bốn", 24: "hai mươi bốn",
    25: "hai mươi lăm", 30: "ba mươi", 36: "ba mươi sáu", 40: "bốn mươi",
    41: "bốn mươi mốt", 42: "bốn mươi hai", 43: "bốn mươi ba",
    30000: "ba mươi nghìn", 490000: "bốn trăm chín mươi nghìn",
    590000: "năm trăm chín mươi nghìn", 1000000: "một triệu",
    1690000: "một triệu sáu trăm chín mươi nghìn",
    1740000: "một triệu bảy trăm bốn mươi nghìn", 2000000: "hai triệu",
    2190000: "hai triệu một trăm chín mươi nghìn", 3000000: "ba triệu",
    3995000: "ba triệu chín trăm chín mươi lăm nghìn",
    4290000: "bốn triệu hai trăm chín mươi nghìn",
    4890000: "bốn triệu tám trăm chín mươi nghìn", 5000000: "năm triệu",
    5200000: "năm triệu hai trăm nghìn", 5700000: "năm triệu bảy trăm nghìn",
    5990000: "năm triệu chín trăm chín mươi nghìn",
    6390000: "sáu triệu ba trăm chín mươi nghìn",
    7690000: "bảy triệu sáu trăm chín mươi nghìn",
    7990000: "bảy triệu chín trăm chín mươi nghìn", 9000000: "chín triệu",
    12225000: "mười hai triệu hai trăm hai mươi lăm nghìn",
}
SKU_SPEECH = {
    "SKU-AP-X": ("e pia x", "mẫu x"),
    "SKU-AP-X-2024": ("e pia x bản hai nghìn không trăm hai mươi bốn",),
    "SKU-AP-Y": ("e pia y", "mẫu y", "máy y", "đúng là y"),
    "SKU-AP-MINI": ("e pia mi ni",),
    "SKU-AP-PRO": ("e pia pờ rô",),
    "SKU-WF-RO9": ("ka rô phi chín lõi",),
    "SKU-MB-PUMP1": ("sờ péc tra ét một",),
    "SKU-MB-MON": ("phát bốn chức năng",),
    "SKU-SN-RUN2": ("run lai hai pro",),
    "SKU-BDL-AIR": ("com bô e pia y với hai màng lọc",),
    "SKU-FAN-SEN": ("sen cô tê ét mười sáu",),
}
ORDERS = {
    "OD301177": "ô đê ba trăm linh một nghìn một trăm bảy mươi bảy",
    "OD521338": "ô đê năm trăm hai mươi mốt nghìn ba trăm ba mươi tám",
    "OD188213": "ô đê một trăm tám mươi tám nghìn hai trăm mười ba",
    "OD312456": "ô đê ba trăm mười hai nghìn bốn trăm năm mươi sáu",
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(dataset, descriptions):
    assert set(dataset) == {"description", "hypotheses_format", "normalization_rule", "reference_date", "dialogues"}
    date.fromisoformat(dataset["reference_date"])
    dialogues = dataset["dialogues"]
    ids = [f"D{i:02}" for i in range(1, 45)]
    assert [d["id"] for d in dialogues] == ids
    assert [d["id"] for d in descriptions] == ids
    for position, (d, description) in enumerate(zip(dialogues, descriptions)):
        assert set(description) == {"id", "type", "description"}
        if d["id"] in {"D01", "D02"}:
            assert description["type"] == "easy"
        elif d["id"] in {"D03", "D04"}:
            assert description["type"] == "medium"
        else:
            idx_20 = position - 4
            assert description["type"] == ("easy" if idx_20 < 12 else "medium" if idx_20 < 24 else "hard")

        assert set(d) == {"id", "customer_region", "customer_gender", "agent_region", "agent_gender", "scenario_ref", "noisy", "note", "turns", "full_text", "entities", "n_turns"}
        if d["id"] in {"D01", "D02", "D03", "D04"}:
            expected_sc = {
                "D01": "SC-01 call_1",
                "D02": "SC-01 call_2",
                "D03": "SC-07 call_1",
                "D04": "SC-12 call_2",
            }[d["id"]]
        else:
            idx_20 = position - 4
            expected_sc = f"SC-{idx_20 // 2 + 1:02} call_{idx_20 % 2 + 1}"
        assert d["scenario_ref"] == expected_sc

        call_date = re.search(r"Ngày (\d{4}-\d{2}-\d{2})", description["description"]).group(1)
        date.fromisoformat(call_date)
        if d["id"] not in {"D01", "D02", "D03", "D04"}:
            assert f"Ngày {call_date}." in d["note"]
        for role in ("customer", "agent"):
            assert d[f"{role}_region"] in {"bac", "trung", "nam"}
            assert d[f"{role}_gender"] in {"f", "m"}
        assert type(d["noisy"]) is bool
        assert type(d["n_turns"]) is int and d["n_turns"] == len(d["turns"])
        merged = {}
        for idx, turn in enumerate(d["turns"], 1):
            where = f"{d['id']}:{idx}"
            assert set(turn) == {"idx", "speaker", "text", "entities"}, where
            assert type(turn["idx"]) is int and turn["idx"] == idx, where
            assert turn["speaker"] in {"A", "C"}, where
            text = turn["text"]
            assert text and text == unicodedata.normalize("NFC", text.lower()), where
            if d["id"] not in {"D01", "D02", "D03", "D04"}:
                assert text == " ".join(text.split()), where
                assert all(ch.isalpha() or ch == " " for ch in text), where
                assert not re.search(r"\b(?:mini|combo|spect|cod|btc|airpure|karofi|runlite)\b|ây piu|e piu", text), where
            for key, value in turn["entities"].items():
                label = f"{where} {key}={value}"
                assert key in NUMERIC | BOOLEAN | STRING, label
                if key in NUMERIC:
                    assert type(value) in (int, float) and value >= 0, label
                    if value == 5700000:
                        assert "năm triệu bảy" in text or "năm triệu bảy trăm nghìn" in text, label
                    elif key == "exchange_fee_vnd" and value == 0:
                        assert "miễn phí" in text or "không" in text, label
                    else:
                        assert NUMBERS[value] in text, label
                elif key in BOOLEAN:
                    assert type(value) is bool, label
                    assert ("bé" in text if key == "has_children" else "hàng" in text), label
                else:
                    assert type(value) is str and value, label
                    if key == "sku":
                        assert any(alias in text for alias in SKU_SPEECH[value]), label
                    elif key == "phone":
                        assert re.fullmatch(r"0\d{9}", value), label
                        assert " ".join(DIGITS[int(n)] for n in value) in text, label
                    elif key == "order_id":
                        assert ORDERS[value] in text, label
                    elif key == "promo_expiry":
                        assert date.fromisoformat(value) in (date(2026, 10, 25), date(2026, 10, 22)), label
                        assert ("hai mươi lăm tháng mười" in text or "hai mươi hai tháng mười" in text), label
                    elif key == "payment":
                        assert value == "COD" and any(s in text for s in ("khi nhận hàng", "lúc nhận", "cê ô đê")), label
                    elif key == "color":
                        assert value == "den" and "đen" in text, label
                    elif key == "blocker":
                        assert value in {"can hoi chong", "so sanh gia"}, label
                        assert any(s in text for s in ("ông xã", "so giá", "so với bên khác", "hỏi chồng", "cân nhắc")), label
            merged.update(turn["entities"])
        assert d["full_text"] == " ".join(t["text"] for t in d["turns"]), d["id"]
        assert d["entities"] == merged, d["id"]


def check_regressions(dialogues):
    by_id = {d["id"]: d for d in dialogues}
    def entity(dialogue, idx):
        return by_id[dialogue]["turns"][idx - 1]["entities"]
    assert entity("D15", 4) == {}  # Deliberately incomplete phone number.
    assert all("sku" not in t["entities"] for t in by_id["D19"]["turns"])
    assert entity("D20", 2)["sku"] == "SKU-AP-Y"
    assert entity("D17", 2) == {}  # Negated budget is not a preference.
    assert entity("D33", 2)["price_vnd"] == 3995000  # Customer claim, not shop price.
    assert entity("D34", 7)["price_vnd"] == 7690000
    assert by_id["D36"]["entities"].get("payment") is None  # Not COD.
    assert entity("D41", 2)["return_days"] == 14  # Historical policy claim.
    assert entity("D41", 5)["return_days"] == 7
    assert entity("D42", 3)["return_days"] == 30
    assert entity("D10", 5)["exchange_fee_vnd"] == 0
    products = {p["sku"]: p for p in load(DATA / "btc/catalog/products.json")["products"]}
    promotions = {p["promo_code"]: p for p in load(DATA / "btc/catalog/promotions.json")["promotions"]}
    events = load(DATA / "btc/catalog/inventory_timeline.json")["events"]
    for dialogue, day in (("D29", "2026-10-15"), ("D30", "2026-10-27")):
        history = [e for e in events if e["sku"] == "SKU-SN-RUN2-41-DEN" and e["date"] <= day]
        assert entity(dialogue, 3)["in_stock"] == (max(history, key=lambda e: e["date"])["qty"] > 0)
    assert promotions["RUN-10"]["end"] < "2026-10-27"
    assert promotions["AIR-OCT"]["start"] <= "2026-10-22" <= promotions["AIR-OCT"]["end"]
    assert products["SKU-AP-PRO"]["list_price_vnd"] - promotions["AIR-OCT"]["discount_vnd"] == entity("D34", 7)["price_vnd"]
    assert promotions["AIR-2ND-50"]["start"] <= "2026-10-23" <= promotions["AIR-2ND-50"]["end"]
    assert products["SKU-AP-X"]["list_price_vnd"] * 5 // 2 == entity("D44", 3)["price_vnd"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O: assertions are required.")
    dataset_path = (
        DATA / "telesale_cases.json"
        if (DATA / "telesale_cases.json").exists()
        else DATA / "memory_retrieval_sanity_cases.json"
    )
    descriptions_path = (
        DATA / "telesale_description.json"
        if (DATA / "telesale_description.json").exists()
        else DATA / "sanity_description.json"
    )
    dataset = load(dataset_path)
    descriptions = load(descriptions_path)
    validate(dataset, descriptions)
    ground_truth_path = BASE.parent / "BTC-Data-Vong1-TEAMS" / "BTC-Data-Vong1-TEAMS" / "asr" / "ground_truth.json"
    if ground_truth_path.exists():
        ground_truth = load(ground_truth_path)
        expected = {dialogue["id"]: dialogue for dialogue in ground_truth["dialogues"]}
        actual = {dialogue["id"]: dialogue for dialogue in dataset["dialogues"]}
        for dialogue_id in ("D01", "D02", "D03", "D04"):
            assert actual[dialogue_id] == expected[dialogue_id], f"{dialogue_id} differs from BTC ground truth"
    check_regressions(dataset["dialogues"])
    print(f"PASS: {len(dataset['dialogues'])} dialogues, {sum(d['n_turns'] for d in dataset['dialogues'])} turns, {len(descriptions)} descriptions; schema, speech, entities, regression checks.")
