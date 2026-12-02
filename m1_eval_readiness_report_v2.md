# M1 evaluation pipeline readiness v2

**Ngày:** 2026-12-02  
**Kết luận:** **HOLD — implementation một phần; chưa có bằng chứng integration hoặc public smoke.** Không chạy frozen 27-scenario evaluation.

## Thay đổi trong code

- `src/tools/eval_business_adapter.py`: adapter eval-only trực tiếp gọi reference functions trong `eval/mock_tools.py`; bind call date và customer; expose catalog, inventory, quote, quote-order, order create/status/update; strip internal price-floor field; filter order lookups theo customer owner.
- `src/agent/live_system.py`: chỉ expose quote/order tool schemas khi `M1_EVAL_MODE=1`; route business calls vào adapter; ghi canonical effective arguments; thêm chỉ dẫn dùng tools theo call date; giữ nhánh Live hiện có.
- `src/agent/mcp_gateway.py`, `src/tools/mcp_memory_server.py`: trả fact-level set/supersede writes được ghi vào `live_customer_facts`; không lấy dữ kiện từ scenario gold.
- `eval/annotate_trace.py`: draft annotator chỉ đọc raw trace, trích candidate questions/prices với source spans; chưa xác minh thì `facts_used`/guardrail để null, không đánh dấu reviewed.
- `eval/run_eval.py`, `schemas/trace_log.schema.json`: ghi trace cho quote tools, memory write evidence và clock metadata; export giữ PII redacted.
- `tests/test_m1_eval_business_adapter.py`: thêm parity, order ownership/isolation và annotation draft tests.

## Kết quả kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| Reference mock tool contract | PASS theo tài liệu `schemas/tools.schema.json`, cho phép bọc trực tiếp `eval/mock_tools.py` khi giữ input/output parity. |
| Adapter/reference parity + annotation draft | **PASS**: `tests/test_m1_eval_business_adapter.py` — 4 passed. |
| Routing/date/schema/effective runtime args | **PASS**: `tests/test_m1_eval_routing.py` — 8 passed sau khi sửa optional-safe `eval_business`. |
| MCP unit/integration harness | **PASS**: `tests/test_live_mcp.py` — 8 passed; đây là test harness, chưa chứng minh PostgreSQL E2E. |
| PostgreSQL integration | **BLOCKED**: migration/catalog/identity preparation succeeded in a new seed DB, but dense RAG ingest produced no output for 3 minutes and was interrupted; Full/Base clones were not created. No existing DB was touched. |
| Public sample E2E smoke | **CHƯA CHẠY**. |
| Frozen 27 scenario replay | Không chạy theo yêu cầu. |

## Blockers còn lại

1. Cần chạy và sửa lỗi từ unit/parity tests; adapter chưa được xác nhận executable.
2. Cần tạo run mới bằng `eval.prepare_text_eval`, chạy cả hai API và public sample smoke trên ba DB clone mới; chỉ khi đó mới chứng minh PostgreSQL Memory, sequential calls và isolation thực tế.
3. `/turn/text` vẫn trả JSON sau khi hoàn thành. `NativeToolModel` đo provider SSE text delta bằng monotonic clock, nhưng delta không được gửi cho client; đó chưa phải TTFT user-visible. Không dùng số này làm TTFT chính thức.
4. Trace export redacts phone/address theo privacy flow; `args_match` assertion yêu cầu giá trị thô có thể không match. Chưa có phê duyệt cho protected PII scoring trace, nên không ghi raw PII để mở scoring.
5. `eval/annotate_trace.py` chỉ sinh draft có evidence. `facts_used`, guardrail judge và human review vẫn bắt buộc; draft không thể đưa thẳng qua `--export-reviewed`.
6. Reference evaluator hiện loại 3 dòng đầu cho latency thay vì nhận danh sách warm-up riêng; vì vậy protocol warm-up/measured chưa độc lập và scoring latency chưa sẵn sàng.
7. Business adapter hiện tập trung catalog/inventory/pricing/promo/order. Shipping fee, complete return/warranty policy và multi-SKU claim-to-gold field joining còn phụ thuộc policy/evaluator và chưa được chứng minh end-to-end.

## Database routing và migration

`eval.prepare_text_eval` tạo mới `btc_m1_seed_<run-id>`, rồi clone thành `btc_m1_full_<run-id>` và `btc_m1_base_<run-id>` trước khi có live turns. Nó dùng `DATABASE_URL` làm PostgreSQL endpoint/credential, không sửa database được chỉ bởi tên đó. `serve_text_eval --role full|baseline --dsn-source manifest` phải trỏ hai server đến clone riêng. `FULL_DSN` và `BASELINE_DSN` là đường direct-role; không dùng chúng đồng thời với manifest clones cho cùng run. Dev/Live không được reset.

Migration `0009_scenario_call_date.sql` được apply thành công lên seed clone bởi `eval.prepare_text_eval` trước catalog ingest. Seed progress: `btc_m1_seed_m1v2smoke_1202b`, 136 catalog rows và 7 identity rows, 0 sessions/facts. Dense ingest chưa hoàn tất; Full/Base clones và `dbs.json` chưa được xác nhận. Giữ seed để có thể tiếp tục bằng `--resume-seed`, không tạo seed trùng.

`--resume-seed` ban đầu từ chối nhầm public sample vì đếm riêng tên file `M1-*.json`; đã sửa để đếm scenario JSON trực tiếp, bỏ file `_manifest.json`. Regression test được thêm trong `tests/test_m1_eval_routing.py`.

## Git Bash commands

Dùng run ID mới chưa tồn tại. Mở hai terminal riêng sau khi lệnh prepare hoàn tất:

```bash
run_id=m1smoke_1202b
./.venv/Scripts/python.exe -m eval.prepare_text_eval --run-id "$run_id" --dataset test_set/public_sample
```

Nếu bước dense ingest bị ngắt sau catalog/identity seed, tiếp tục đúng seed (không đổi run ID):

```bash
./.venv/Scripts/python.exe -m eval.prepare_text_eval --run-id m1v2smoke_1202b --dataset test_set/public_sample --resume-seed
```

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1smoke_1202b --role baseline --dsn-source manifest
```

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1smoke_1202b --role full --dsn-source manifest
```

```bash
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/public_sample --run-id m1smoke_1202b --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002 --smoke
```

Không chạy cặp lệnh sau trước khi TTFT, annotation, PII assertion handling, parity tests và PostgreSQL smoke được xác nhận:

```bash
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202b --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202b --export-reviewed
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202b --score-only
```

## Follow-up execution update

**Final state: HOLD.** The earlier routing count of 8 is superseded by 9.

- Sequential targeted suites: `test_m1_eval_routing.py` **9 passed**; `test_m1_eval_business_adapter.py` **4 passed**; `test_live_mcp.py` **8 passed**.
- `test_prepare_m1_dataset.py -k "not actual_split_and_candidate_trajectories_are_customer_isolated"`: **12 passed**. The excluded test needs absent `data/processed/conversations_clean.json`. A full run had 11 passed and 2 failures: that missing input, plus an old trace fixture that omitted required `customer_input_mode`; the fixture was corrected and the targeted rerun passed.
- `compileall` for the edited runner, API, adapter, MCP, and annotation modules: **PASS**.
- The repeated `--resume-seed` attempt was stopped after about seven minutes without progress. A read-only probe confirms only `btc_m1_seed_m1v2smoke_1202b` exists. It has 136 catalog rows and 7 identity rows; RAG documents, embeddings, and dense corpora are all 0. Full/Base clones were not created. The public sample smoke therefore **did not run**. No existing Baseline, Full, Dev, or Live database was changed.
- Trace semantics were tightened: buffered `/turn/text` now records `ttft_ms=null`; provider SSE first-text timing is retained only as `provider_first_text_ms`. This is not user-visible TTFT. The score gate still requires measured TTFT evidence and independent reviewed annotations; no score was produced.
- No PostgreSQL end-to-end proof of Full memory retrieval, baseline isolation, or sequential order state was obtained because clone preparation stopped before creating the two arms. Reference-adapter parity tests are unit tests, not PostgreSQL E2E.

### Commands to resume the public smoke

Continue the owned seed only; do not choose a new run ID:

```bash
./.venv/Scripts/python.exe -m eval.prepare_text_eval --run-id m1v2smoke_1202b --dataset test_set/public_sample --resume-seed
```

After that command completes and creates both clones, start one server in each Git Bash terminal:

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1v2smoke_1202b --role baseline --dsn-source manifest
```

```bash
./.venv/Scripts/python.exe -m eval.serve_text_eval --run-id m1v2smoke_1202b --role full --dsn-source manifest
```

Then run only the non-scoring public sample smoke:

```bash
./.venv/Scripts/python.exe -m eval.run_eval --dataset test_set/public_sample --run-id m1v2smoke_1202b --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002 --smoke
```

Official paired replay and `--score-only` remain blocked. Do not run them until dense RAG preparation, PostgreSQL sequential replay, client-visible streaming TTFT, annotation review, and PII-safe order assertion handling have all been verified.