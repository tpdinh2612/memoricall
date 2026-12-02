# M1 evaluation pipeline readiness

**Ngày audit:** 2026-12-02  
**Kết luận:** **HOLD — chưa sẵn sàng chạy/chấm M1 chính thức.** Static routing và isolation đã được xác minh; còn blockers về business-date gold, order/tool contract và trace annotation. Không chạy full 27 scenario trong lần audit này.

## Trạng thái theo yêu cầu

| Hạng mục | Trạng thái | Bằng chứng / giới hạn |
|---|---|---|
| Database routing | PASS | `.env` trỏ `BASELINE_DSN` và `FULL_DSN` đến hai database khác nhau. `serve_text_eval.py` giờ chọn DSN theo role; API dùng `DATABASE_URL` của process; MCP subprocess chỉ nhận cùng DSN đó. Runner so database fingerprint và từ chối hai arm dùng chung DB. Không in DSN/credential trong report. |
| Baseline memory isolation | PASS (code + unit) | `baseline_no_memory` giữ lịch sử trong call hiện tại nhưng không gọi MCP cross-session read, write hoặc close. Test xác nhận không có memory request. |
| Full cross-call Memory | PASS (code + unit) | Full đọc `memory_call_brief`, ghi observation sau mỗi turn và đóng episode ở `/call/end`. MCP kiểm tra call ID, phone, customer; Memory lấy call date/channel từ call DB. Test xác nhận Full nhận episode trước, nhưng chưa chạy end-to-end trên PostgreSQL. |
| Baseline/Full khởi tạo tương đương | PASS (read-only comparison) | Mỗi DB có 31 bảng; 136 products, 27 customers, 5 catalog source rows khớp hoàn toàn; cùng seed hash (27 identity, 0 session/fact); cùng active/dense RAG corpus, cùng 14 RAG docs và 97 embeddings. Hai DB đều có 0 live calls/turns/memory sessions và 0 imported fixture customers. |
| Dev/Test isolation | PASS (read-only) | Dev có 57 imported customers, 183 calls/sessions, 543 turns (`btc_fixture`). Phone/customer ID của 27 frozen scenarios không giao với 57 Dev identities. Không ghi gì vào Dev, Baseline, Full hay Live. |
| Frozen set | PASS | `run_eval._load_scenarios(test_set/m1_frozen, smoke=False)` chấp nhận manifest/hash: 27 scenario, 20 normal, 7 hard, 66 calls, 186 customer turns; cả 66 source dialogue ID đều có trong Test split; modality có cả chat và voice. |
| Call date/channel propagation | PASS một phần | Runner gửi ngày scenario và modality. API lưu `call_date`/`channel`; turn handler lấy channel từ call đã bind. Business tools và policy search dùng ngày lấy từ call row; trace lưu ngày/channel/input mode. Voice Memory session được map thành `hotline`, chat thành `web_chat`. |
| Historical business facts | **FAIL / blocker** | Runtime catalog không có historical quote/promo lookup. Giá chỉ có snapshot `2026-10-15`; stock có 6 ngày snapshot trong `2026-09-15`–`2026-10-25`. `pricing_get_quote` và promotion tool không tồn tại trong runtime tool set. `order_create` chỉ cho phép đặt khi snapshot ngày giá/tồn khớp ngày call; các ngày lịch sử khác sẽ bị từ chối. Evaluation environment báo `scenario_snapshot_only`, nên score gate của runner chủ động chặn historical scoring. |
| Tool schema/TSR order mapping | **FAIL / blocker** | Runtime order tool nhận `sku`, `quantity`, rồi backend bổ sung xác nhận, address, idempotency key và tự lấy giá từ DB. Reference gold/evaluator dùng `sku`, `qty`, `price_vnd`, `payment`, `customer_phone`, `address`. Không có alias mapping trong evaluator. Trace ghi effective arguments sau sửa, nhưng address bị mask; phone là identity binding ngoài args; payment/quoted price không đi vào runtime tool. Do đó các `args_match`/`total_match_vnd` cho order không thể chấm đúng với contract hiện tại. |
| Trace / RQR, CCR, HR | **BLOCKED pending annotation** | Raw trace có câu thoại, call date/channel, tool name/args/result, latency và event status; `questions`, `claims`, `facts_used` để null (không suy ra từ gold). `run_eval --export-reviewed` bắt buộc annotation độc lập và bằng chứng latency. RQR/CCR cần gán slot thủ công/judge; HR chỉ kiểm các claim có field trùng đúng tên gold, không tự nối field giá SKU-suffixed. |
| TSR / guardrails / memory metrics | **PARTIAL / blocked** | TSR tính được các call mà tool/schema khớp sau khi trace được annotate; order mismatch ở trên làm một số call không đáng tin. Guardrail evaluator đọc toàn trace/agent text và forbidden patterns; raw trace không tự sinh violation count. Memory expectation cần annotation `memory_writes`, hiện MCP trace chỉ ghi trạng thái read/write chứ không xuất fact-level writes. |
| Latency | **BLOCKED for official report** | Total latency/call brief được đo tự động. TTFT không có trên đường non-streaming hiện tại; export đòi measured evidence cho TTFT/total nếu thiếu. 186 turns đủ ngưỡng 100 sau warm-up về số lượng, nhưng không thay thế số đo TTFT thật. |
| Sequential replay | PASS (control flow + fake test); DB E2E chưa chạy | Runner sắp xếp `call_1` → `call_2` → `call_3`, replay hết customer turns rồi gọi `/call/end` trước call kế. IDs gồm run/config/scenario/call nên tách hai arm; scenario có phone riêng. Unit test kiểm tra thứ tự start/turn/end và ngày. Chưa ghi order/memory vào DB để xác minh toàn bộ chuỗi vì không chạy evaluation trên DB hiện có. |

## Sửa implementation

- `eval/serve_text_eval.py`: chọn `FULL_DSN`/`BASELINE_DSN` theo role mặc định; tùy chọn `--dsn-source manifest` cho DB clone cô lập; bật `M1_EVAL_MODE`.
- `eval/run_eval.py`, `eval/run_text_paired.py`, `src/agent/api.py`: truyền call date, channel và input mode; API kiểm tra date chỉ trong evaluation mode, lưu date/channel vào session; runner tự nạp token từ `.env` mà không in ra.
- `migrations/0009_scenario_call_date.sql`: thêm ngày business cho `live_calls`, backfill ngày local cho rows cũ; không áp migration lên DB trong lần audit này.
- `src/agent/live_system.py`, `src/tools/live_backend.py`, MCP catalog/memory và `src/agent/live_memory.py`: dùng call date của session ở business/policy logic; bind catalog/inventory MCP call với phone/customer/call ID; Memory session lưu ngày gọi và timestamp deterministic cho replay historical.
- `src/agent/live_system.py`: tool trace giờ ghi effective arguments đã gửi backend (kèm kết quả thực); không lấy args từ gold. Giá trị address tiếp tục được mask trong trace export.
- `schemas/trace_log.schema.json`: cho phép raw trace có `questions`/`claims`/`facts_used` null khi đang chờ annotation, latency TTFT null, và metadata ngày/channel.
- `tests/test_m1_eval_routing.py`: thêm test date/channel/input-mode mapping, schema raw trace, DSN chọn theo role, call-order sequencing, Full-vs-Baseline retrieval và effective order args.

Không sửa frozen scenario, Dev/Test split, catalog, policy hay `eval/reference_eval.py`. Không reset DB, không import transcript/gold, không freeze thêm dữ liệu.

## Test và kiểm tra đã chạy

- `python -m pytest -q tests/test_m1_eval_routing.py tests/test_live_mcp.py` — **16 passed**.
- `python -m compileall -q ...` trên các module runner/API/MCP/tools đã sửa — **PASS**.
- Static frozen loader — **27 / 20 normal / 7 hard / 66 calls / 186 turns**, hash manifest hợp lệ.
- Public smoke sample loader — **7 scenario / 13 calls**, date metadata hợp lệ. Chỉ kiểm tra loader, chưa gọi API/model.
- DB comparisons đều read-only. Không chạy end-to-end smoke vì cần ghi call/turn/order vào DB; không chạy full evaluation.
- Ruff full check được thử trên các module liên quan nhưng không sạch (77 style findings trên file liên quan; không auto-fix hàng loạt). Ruff E501 trên test mới, DSN helper và MCP catalog edits — **PASS**. `git diff --check` không báo whitespace error.

## CLI để chạy smoke trên DB mới

Chọn run ID chưa tồn tại. Lệnh chuẩn bị tạo ba DB mới `btc_m1_seed_*`, `btc_m1_full_*`, `btc_m1_base_*`; không xóa hay reset DB cũ.

```powershell
$runId = "m1smoke_1202a"
.\.venv\Scripts\python.exe -m eval.prepare_text_eval --run-id $runId --dataset test_set/public_sample
```

Mở hai PowerShell terminal riêng:

```powershell
.\.venv\Scripts\python.exe -m eval.serve_text_eval --run-id m1smoke_1202a --role baseline --dsn-source manifest
```

```powershell
.\.venv\Scripts\python.exe -m eval.serve_text_eval --run-id m1smoke_1202a --role full --dsn-source manifest
```

Sau đó chạy paired smoke (7 scenario sample; không phải M1 score):

```powershell
.\.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/public_sample --run-id m1smoke_1202a --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002 --smoke
```

## CLI cho paired M1 chính thức — hiện **chưa chạy**

Chỉ chạy sau khi giải quyết business-date/tool contract và có kế hoạch annotation/TTFT. Dùng run ID mới để tạo DB clone mới, không tái sử dụng DB đã có turns.

```powershell
$runId = "m1official_1202a"
.\.venv\Scripts\python.exe -m eval.prepare_text_eval --run-id $runId --dataset test_set/m1_frozen
```

Hai terminal API:

```powershell
.\.venv\Scripts\python.exe -m eval.serve_text_eval --run-id m1official_1202a --role baseline --dsn-source manifest
```

```powershell
.\.venv\Scripts\python.exe -m eval.serve_text_eval --run-id m1official_1202a --role full --dsn-source manifest
```

Paired execution sau khi blockers được đóng:

```powershell
.\.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202a --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002
```

Raw replay **không tự chấm**. Sau khi tạo đầy đủ annotation độc lập và latency evidence theo runner, các bước tiếp theo là:

```powershell
.\.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202a --export-reviewed
.\.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1official_1202a --score-only
```

Với implementation hiện tại, bước score vẫn phải bị từ chối vì business date mới ở chế độ `scenario_snapshot_only`; lệnh trên chỉ là trình tự CLI sau khi blocker được giải quyết, không phải xác nhận dataset hiện đã chấm được.
