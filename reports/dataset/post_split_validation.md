# Post-split validation

Split manifest SHA256: `8afa682df4a39a999d49a4257f31db65a86eb759af2157c42ac91d37e65c3c52`.

## Integrity

- dev_hash: PASS
- test_hash: PASS
- clean_hash: PASS
- source_hash: PASS
- customer_disjoint: PASS
- phone_disjoint: PASS
- dialogue_disjoint: PASS
- unique_dialogue_ids: PASS
- complete_partition: PASS
- manifest_ids: PASS
- manifest_customers: PASS
- chronological_trajectories: PASS

## Distribution

| Measure | Dev | Test |
| --- | ---: | ---: |
| dialogues | 183 | 120 |
| customers | 57 | 39 |
| multi_session_customers | 55 | 37 |
| cross_channel_customers | 31 | 23 |
| multi_session_trajectories | 60 | 39 |
| cross_channel_trajectories | 31 | 23 |

### persona

Dev: `{"unlabeled": 183}`.
Test: `{"unlabeled": 120}`.

### modality

Dev: `{"chat": 45, "voice": 138}`.
Test: `{"chat": 32, "voice": 88}`.

### region

Dev: `{"bac": 65, "nam": 57, "trung": 61}`.
Test: `{"bac": 44, "nam": 38, "trung": 38}`.

### hard_case

Distinct tags: Dev 98, Test 68. Full distribution is in `post_split_validation.json`.

| Tag | Dev | Test |
| --- | ---: | ---: |
| voice_multicall_intro | 15 | 9 |
| voice_3rd_session_edge | 10 | 6 |
| full_catalog_variant_sweep | 8 | 5 |
| session4_policy_clarify | 6 | 4 |
| future_11_11_guard | 4 | 3 |
| voice_cod0_vs_fees | 4 | 2 |
| voice_second_exchange | 4 | 2 |
| voice_air_oct_1031_expired | 4 | 2 |
| voice_variant_oos_switch | 3 | 3 |
| competitor_price_check | 2 | 2 |

## Scenario and audio gates

Test has 37 eligible customers across 39 trajectories. M1 quantity possible: True; frozen: False. M2 40 customer-disjoint scenarios possible: False.

Readable conversation audio: 23 files (15 Dev, 8 Test), 15.15 minutes. Exact metadata/transcript matches: 23/23. BTC ASR gold/audio pairs: 0/4.

Filename and metadata matching do not prove spoken audio equals transcript; human listening is required.
