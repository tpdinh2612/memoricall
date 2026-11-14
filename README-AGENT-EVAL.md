# Agent baseline và evaluation

## Thiết kế

`src/agent/system_agent.py` là agent tiếng Việt chạy bằng **LangGraph** (thuộc hệ LangChain). Bảy node: Perceive → Retrieve → Plan → Act → Observe → Respond → Remember. Planner và responder dùng quy tắc xác định, nên baseline chạy offline, không cần API LLM. Tools đi qua Pydantic adapters trong `src/tools/`; giá, KM, tồn kho và đơn hàng do BTC mock tools tính theo ngày `on`.

Hai cấu hình dùng cùng code, scenarios và tool implementation:

- `baseline_no_memory`: bỏ đọc/ghi memory liên cuộc gọi.
- `full`: đọc/ghi memory. Mặc định dùng PostgreSQL qua `SeedStore`, `MemoryPolicy`, `MemoryRepository` và `CallBriefService`. `--memory-backend local` là lựa chọn chạy sample khi PostgreSQL chưa sẵn sàng, được ghi rõ trong report.

Scenario runner dùng `runtime_call()` để chỉ đưa input thoại, ngày và kênh vào agent. Các trường `facts_established`, `success_if` và `ground_truth_facts` chỉ evaluator đọc. `questions[]` và `claims[]` được tạo cùng lời đáp theo rule. `facts_used[]` chỉ ghi fact liên phiên thực sự dùng.

## Cài đặt

PowerShell, Python 3.12, từ thư mục gốc repo:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[mcp]"
```

`uv.lock` có thể chưa phản ánh các extras mới của hệ live. Cài bằng pip theo
[report.md](report.md) cho cấu hình tích hợp; cập nhật lock trước khi dùng
`uv sync --locked`.

File `.env` tại root là tùy chọn; code nạp `DATABASE_URL` từ file này nếu có, hoặc dùng mặc định local từ `scripts/import_crm_seed.py`. Checkout hiện tại có `.env.example` nhưng chưa có `.env`. PostgreSQL local:

```powershell
docker compose up -d --wait
```

## Chạy agent và metrics

Chạy PostgreSQL memory thật cho cả hai cấu hình và chấm bằng BTC `eval/reference_eval.py`:

```powershell
.venv\Scripts\python scripts/run_comparison.py --scenarios test_set/public_sample --memory-backend postgres --out results/agent_eval_postgres.json
```

Chạy sample khi không có PostgreSQL, kết quả ghi nhãn `memory_backend=local`:

```powershell
.venv\Scripts\python scripts/run_comparison.py --scenarios test_set/public_sample --memory-backend local --out results/agent_eval_local.json
```

Chạy riêng một cấu hình theo giao diện BTC:

```powershell
.venv\Scripts\python scripts/run_eval.py --scenarios test_set/public_sample --config full --memory-backend postgres --out results/full.jsonl
.venv\Scripts\python scripts/run_eval.py --scenarios test_set/public_sample --config baseline_no_memory --out results/baseline.jsonl
.venv\Scripts\python eval/reference_eval.py --scenarios test_set/public_sample --trace results/full.jsonl --baseline results/baseline.jsonl --out results/btc_reference.json
```

Mỗi lần compare tạo 2 trace JSONL bên cạnh report, kiểm tra schema BTC từng dòng, tính RQR/CCR/TSR/HR/guardrail/latency và ghi target/actual/status. `run_id` mới được sinh mỗi lần để PostgreSQL namespace độc lập. BTC cảnh báo cần ≥100 turns để p95 có ý nghĩa.

## MCP

Hai stdio servers có thể discovery/call:

```powershell
.venv\Scripts\python scripts/check_mcp.py
```

`mcp_catalog_server` expose `catalog_search`, `crm_lookup` dạng chỉ đọc; `mcp_memory_server` expose `memory_ping`, `memory_call_brief`, `memory_write_event`. Tool ghi nhận `MemoryEvent` đã kiểm contract; cần PostgreSQL cho read/write thật. Lệnh check gọi một tool trên mỗi server mà không cần DB và kiểm cả tên tool ghi. Có thể thử đường catalog qua MCP trong runner bằng `--mcp-catalog`; lỗi MCP được map thành tool error và response an toàn.

## NVIDIA Parakeet-CTC 0.6B Vietnamese

ASR audio là đường riêng để text scenarios vẫn chạy khi chưa có checkpoint. `requirements.txt` chứa dependency ASR; cài PyTorch phù hợp CUDA trước theo `README-ASR.md`. Chỉ tải checkpoint `nvidia/parakeet-ctc-0.6b-Vietnamese` vào `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` hoặc truyền `--model-path`. Audio BTC đặt `D01.wav`/`.flac` ... trong thư mục theo ID của `asr/ground_truth.json`.

```powershell
.venv\Scripts\python scripts/run_parakeet_asr.py --audio-dir asr/audio --model-path models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo --out results/asr_parakeet
.venv\Scripts\python scripts/run_comparison.py --scenarios test_set/public_sample --memory-backend postgres --asr results/asr_parakeet --out results/agent_eval_postgres.json
```

ASR xuất `hypotheses.json` giữ dialogue ID, WER/CER/entity accuracy theo BTC reference evaluator và số mẫu thực có. Không có audio/model thì trường ASR trong agent report là `pending`.

Một audio turn được phiên âm bằng Parakeet rồi đưa vào chính graph agent:

```powershell
.venv\Scripts\python scripts/run_agent_turn.py --audio path/to/call.wav --phone 0984726714 --config baseline_no_memory --model-path models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo --out results/audio_turn.jsonl
```

Có thể dùng `--text` thay `--audio` để kiểm tra agent không cần model. Với PostgreSQL, dùng cùng `--run-id` và `--scenario-id` cho các cuộc liên tiếp, đổi `--call call_1/call_2` và `--date` để đọc lịch sử liên phiên.

## Feedback EVAL-004

Round 0 tự trích failure thành candidate:

```powershell
.venv\Scripts\python scripts/feedback_round.py propose --report results/agent_eval_local.json --scenarios test_set/public_sample --out results/feedback_candidates.json
```

Người duyệt ghi quyết định với tên và lý do bằng subcommand `approve`; `apply` chỉ thêm regression scenario được duyệt. Sau khi sửa knowledge gap/exemplar và chạy lại cùng scenario set, `compare --round0 ... --round1 ... --approvals ...` tạo delta và `rollback` nếu TSR/CCR/RQR/price HR/guardrail xấu đi. Pipeline không tự duyệt hoặc tự promote thay đổi.

Sau khi reviewer quyết định, chạy:

```powershell
.venv\Scripts\python scripts/feedback_round.py approve --candidates results/feedback_candidates.json --candidate-id FB-001 --reviewer "Ten reviewer" --decision approved --reason "Ly do duyet" --out results/feedback_approval.json
.venv\Scripts\python scripts/feedback_round.py apply --candidates results/feedback_candidates.json --approvals results/feedback_approval.json --out-dir eval/regression
.venv\Scripts\python scripts/feedback_round.py compare --round0 results/agent_eval_local.json --round1 results/agent_eval_round1.json --approvals results/feedback_approval.json --out results/feedback_rounds.json
```

## Kết quả hiện tại

Xem [report.md](report.md) và [báo cáo đo local](results/AGENT_EVAL_REPORT.md). PostgreSQL integration và Parakeet audio chưa được đo trong môi trường hiện tại vì Docker daemon không chạy và audio BTC chưa có. Checkpoint Parakeet đã có trên đĩa; lần smoke local chưa hoàn tất.
