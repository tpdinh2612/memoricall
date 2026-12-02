# M1 curated: final validation before freeze

**Date:** 2026-12-02

## Result

- Current candidate set: **27 scenarios, 20 normal, 7 hard, 66 calls**. All 66 source dialogue IDs occur in the locked Test split; the split hash matches its manifest.
- Persona and freeze-required call fields pass static checks. All 66 calls have `replay_reviewed=true`. Synthetic positive and negative `reference_eval` fixtures pass for all 66 calls.
- Stateful mock run retained order/promotion state within each scenario: **9 `order.create` calls and 2 `order.status` lookups passed**, including multi-call scenarios. State reset between customers.
- C029 MOM-FREESHIP: call_1 dated quote is 4,790,000? and eligible/free ship; call_2 is 490,000?, below 500,000?, ineligible (`min_order`) and not free ship. Added call_1 dated quote facts to its gold; they do not assert a historical order discount.
- Updated `reports/dataset/m1_curated/scenario.json`, `scenario_mapping.json`, `validation_report.json`, and `reports/dataset/dataset_statistics.json` to 27 scenarios / 66 calls.

## Remaining issue

C031 is absent from the curated root and not available in `HEAD`; an earlier aggregate contained a C031 snapshot, which is saved under `test_set/m1_hold/M1-CURATED-C031.json` and explicitly marked as a pre-v2 reconstruction. It is not included in the 27 candidates. The exact v2 JSON could not be moved byte-for-byte; human should decide whether the hold snapshot needs replacement before future reuse.

Per the user's explicit approval, all 27 curated candidates now have `review_status=approved` and `reviewed_by=pdinh`. C031 remains on hold. Freeze validation was not run and no frozen set was created.
