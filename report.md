# Báo cáo hệ thống Harness Agent telesales

Ngày rà soát: 09/11/2026. Repo dùng dữ liệu BTC trong `catalog/`, `policy/`, `test_set/` và đề bài ở `đề bài.md`. Dữ liệu BTC có ngày tham chiếu 15/10/2026; giá, tồn kho, khuyến mãi trong đó là **snapshot phục vụ demo**, không phải số liệu kinh doanh hiện hành.

## 1. Đường chạy và kiến trúc

```mermaid
flowchart LR
    A[Text / WAV / PCM16 WebSocket] --> B{Audio?}
    B -- Có --> C[Pipecat: gom một lượt nói]
    C --> D[NVIDIA Parakeet CTC 0.6B Vietnamese]
    B -- Không --> E[Text]
    D --> E
    E --> F[LangGraph: Perceive → Retrieve → Plan → Act → Observe → Respond → Remember]
    F --> G[PostgreSQL: lịch sử, fact, đơn, feedback]
    F --> H[Business tools: catalog, inventory, CRM, order, handoff]
    F --> I[KnowledgeService: policy RAG, nguồn đã lọc]
    F --> J{LLM provider}
    J --> K[OpenAI gpt-6-luna]
    J --> L[Gemini 3.1 Flash-Lite]
    F --> M[Trả lời tiếng Việt và tool trace]
```

| Thành phần | File chính | Trách nhiệm |
| --- | --- | --- |
| HTTP và giao diện | `src/agent/api.py`, `src/agent/static/index.html` | Text, upload WAV, WebSocket microphone, Call Brief, timeline, feedback 👍/👎 |
| Voice | `src/agent/voice_pipeline.py`, `src/agent/asr.py` | Pipecat nhận các chunk PCM 16 kHz; hết lượt nói thì gọi **một** checkpoint NVIDIA Parakeet local |
| Agent live | `src/agent/live_system.py` | LangGraph bảy node; native tool calling qua OpenAI Responses hoặc Gemini generateContent; guardrail đầu ra |
| Database và tools | `migrations/0004_live_agent.sql`, `src/tools/live_backend.py` | Lịch sử theo số điện thoại, fact chọn lọc, catalog, snapshot tồn kho, đơn nội bộ, handoff, feedback |
| RAG | `src/rag/`, `scripts/rag_cli.py`, `config/rag.toml` | Biên dịch corpus `policy/`, PostgreSQL/pgvector E5, kiểm quyền/nguồn và chỉ trả `safe_evidence` cho LLM |
| MCP | `src/tools/mcp_catalog_server.py`, `src/tools/mcp_memory_server.py` | Hai server stdio; memory có Call Brief và `memory_write_event` đã kiểm contract |
| Harness | `scripts/run_comparison.py`, `scripts/feedback_round.py` | Chạy cùng scenario ở full/baseline, đánh giá bằng BTC reference evaluator; đề xuất, duyệt và so hai vòng feedback |

WebSocket nhận PCM liên tục và trả **một** transcript/câu trả lời sau khi client gửi `end`. Chưa trả partial transcript, chưa có barge-in hoặc TTS. Upload nhận WAV tối đa 30 MB. Text không load model ASR. Checkpoint duy nhất là `nvidia/parakeet-ctc-0.6b-Vietnamese`; repo không tải Whisper hoặc model ASR khác. File `.nemo` khoảng 2,44 GB đã có trong workspace tại `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo`.

### Bộ nhớ và guardrail

Agent live lấy tối đa 8 lượt thoại gần nhất theo số điện thoại và các fact được trích rõ ràng (diện tích phòng, ngân sách, size, màu, SKU). Fact cùng key được thay bằng giá trị mới và giữ `source_call_id`/`source_turn_no`. Nó ghi lượt thoại và trace vào PostgreSQL; `baseline_no_memory` không nạp fact/lịch sử **xuyên cuộc gọi**. Call Brief/timeline có ở `GET /context` và giao diện web. Đây là lớp bộ nhớ live tối giản; `src/memory/` là hệ Working/Episodic/Profile chi tiết hơn dùng trong harness BTC.

Giá/tồn kho do tool trả về, có ngày snapshot. Tạo đơn phải có xác nhận tường minh, địa chỉ, giá và tồn kho đều chốt ngày hiện tại; ghi đơn và trừ tồn trong một transaction. `policy_search` mặc định dùng RAG đã lọc, trả `source` và `id`; lỗi RAG thì trả thiếu dữ liệu. Agent không tạo đơn khi khách chưa xác nhận. Đầu vào gửi LLM được che số điện thoại, email, địa chỉ có nhãn; các PII khác cần xử lý thêm trước khi dùng dữ liệu thật. API demo dùng một token chung, chỉ nên bind `127.0.0.1`.

## 2. Cài đặt và chạy

Yêu cầu Python 3.12, PostgreSQL có `pgvector`, PyTorch phù hợp máy, và một API key. Các lệnh dưới đây chạy từ thư mục `BTC-Data-Vong1-TEAMS` chứa `pyproject.toml`.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e ".[rag,mcp,asr,api,voice]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Với ASR, cài PyTorch cho CPU/CUDA phù hợp máy **trước** lệnh cài extras ở trên, theo hướng dẫn của PyTorch/NeMo. Điền `DATABASE_URL`, `AGENT_API_TOKEN`, và một trong `OPENAI_API_KEY`/`GEMINI_API_KEY` trong `.env`. Mặc định `OPENAI_MODEL=gpt-6-luna`; đổi `LLM_PROVIDER=gemini` để dùng `GEMINI_MODEL=gemini-3.1-flash-lite`. Gemini có mức sử dụng miễn phí theo điều kiện tài khoản/project của Google, còn OpenAI API cần quyền truy cập và thanh toán tương ứng. Không commit `.env`.

```powershell
docker compose up -d --wait
.venv\Scripts\python.exe -m scripts.rag_cli migrate
.venv\Scripts\python.exe -m scripts.rag_cli ingest --dense
.venv\Scripts\python.exe src/download_models.py
```

`rag_cli` đọc cấu hình `config/rag.toml` và cần E5 trong cache; `rag_cli check` kiểm tra dependency/DB/model trước khi ingest. `src/download_models.py` chỉ tải Parakeet. Trên máy không có Docker daemon, dùng PostgreSQL riêng và sửa `DATABASE_URL`. Nếu chỉ thử text mà chưa có ASR, có thể cài `-e ".[rag,mcp,api]"` và bỏ bước tải Parakeet. Các model API **không** được tải local.

Nạp catalog/CRM thật bằng CSV đã xác minh:

```powershell
.venv\Scripts\python.exe -m scripts.ingest_live_data --products D:\business\products.csv --customers D:\business\customers.csv
```

Schema CSV và cách gắn `as_of` có trong [agent.md](agent.md). Nếu muốn dùng fixture BTC để demo đường tool, chạy lệnh sau và coi mọi kết quả là dữ liệu lịch sử:

```powershell
.venv\Scripts\python.exe -m scripts.ingest_btc_sample
```

Corpus `policy/` BTC phải qua `rag_cli ingest` ở trên. `scripts.ingest_live_data --policy-dir` chỉ dùng cho tài liệu riêng đã duyệt với `RAG_BACKEND=live_lexical`; không nạp trực tiếp corpus BTC vào nhánh đó vì có tài liệu nội bộ và bản hết hiệu lực.

### Giao diện và API

```powershell
.venv\Scripts\python.exe -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8000
```

Mở `http://127.0.0.1:8000/`, nhập token trong `.env`, số điện thoại, chọn Gemini/OpenAI và Full/Baseline. Gửi text, file WAV hoặc bấm Bắt đầu/Dừng microphone. Với khách gọi lại, giữ cùng số điện thoại và tạo cuộc gọi mới; Call Brief và timeline sẽ nạp từ PostgreSQL. Nút 👍/👎 ghi `live_feedback` cho lượt vừa nhận.

HTTP: `POST /turn/text` (JSON), `POST /turn/audio` (multipart), `GET /context?phone=...`, `POST /feedback`; tất cả dùng header `X-Agent-Token`. WebSocket `/turn/stream`: gửi JSON đầu tiên `{ "token": "...", "phone": "0984726714", "provider": "gemini", "config": "full", "call_id": null }`, tiếp theo các binary frame PCM16 little endian, mono 16 kHz, rồi text frame `end`. Câu trả lời là JSON. Có thể dùng CLI:

```powershell
.venv\Scripts\python.exe -m scripts.run_live_agent --text "Tôi cần máy lọc không khí cho phòng 25m²" --phone 0984726714 --provider gemini
```

Để tiếp tục **cùng** cuộc gọi, truyền `--call-id` từ JSON trước. Để chứng minh nhớ xuyên cuộc gọi, dùng cùng số điện thoại nhưng không truyền `--call-id` ở cuộc gọi thứ hai. Không dùng số khách thật nếu chưa được phép và chưa ẩn danh.

### MCP

```powershell
.venv\Scripts\python.exe scripts/check_mcp.py
```

Lệnh kiểm discovery và gọi một tool mỗi server. `mcp-memory` expose `memory_ping`, `memory_call_brief`, `memory_write_event`. Tool ghi chỉ nhận `MemoryEvent` hợp lệ (mở phiên, observation, advice, tool result, kết phiên), trả `WriteAck`; promotion fact trực tiếp `FactCommand` bị chặn tại MCP, phải qua MemoryPolicy. Server hiện là stdio và cần DB cho thao tác đọc/ghi thật. Đây là giao diện của hệ memory BTC; đường live hiện dùng PostgreSQL trực tiếp.

## 3. Harness và vòng feedback

Chạy paired evaluator trên **cùng** kịch bản, chỉ đổi bộ nhớ:

```powershell
.venv\Scripts\python.exe scripts/run_comparison.py --scenarios test_set/public_sample --memory-backend postgres --out reports/agent_eval_postgres.json
```

Nếu chưa có DB, dùng `--memory-backend local` để kiểm logic fixture; báo cáo sẽ gắn nhãn local. Trace full/baseline được ghi cạnh report; `eval/reference_eval.py` tính RQR, CCR, TSR, HR và WER/CER nếu có hypotheses ASR. Chạy riêng giao diện chấm BTC bằng `scripts/run_eval.py --scenarios <dir> --config full|baseline_no_memory --out <trace.jsonl>`.

Sau vòng 0, script `feedback_round.py propose` lấy failure/violation làm candidate có nguồn scenario. Candidate thực tế của lượt này ở `reports/system_build_20261109/feedback_candidates.json`: `FB-001` đề xuất kiểm tra lỗi `order.update` trong `SAMPLE-03`, đang chờ người duyệt. Người duyệt ghi `approve` hoặc `rejected` kèm lý do. `apply` thêm regression được duyệt; sau khi chỉnh knowledge/prompt/tool bằng review, chạy lại **cùng scenario inputs** thành vòng 1, rồi `compare` tạo delta và đề nghị rollback nếu RQR, CCR, TSR, price HR hoặc guardrail xấu đi. Script không tự duyệt, không tự sửa tài liệu chính sách, và không tự áp dụng thay đổi vào live agent. Phần này là bộ khung vòng lặp có phê duyệt; một chu kỳ cải thiện vòng 0→1 có hiệu quả đo được vẫn phải được thực hiện.

```powershell
.venv\Scripts\python.exe scripts/feedback_round.py propose --report reports/agent_eval_postgres.json --scenarios test_set/public_sample --out reports/feedback_candidates.json
```

Các lệnh `approve`, `apply`, `compare` và định dạng tham số có trong [README-AGENT-EVAL.md](README-AGENT-EVAL.md). Dữ liệu `rag/qa_labeled.json`, `success_if`, `facts_established` chỉ evaluator đọc, không đưa vào prompt runtime.

### Kết quả đã đo trong checkout này

`reports/system_build_20261109/agent_eval_local.json` được tạo từ 7 scenario public, 39 lượt mỗi cấu hình, `memory_backend=local`, không dùng LLM API hoặc PostgreSQL. Đây là phép đo **harness fixture**, không phải chất lượng agent live.

| Chỉ số | Baseline không nhớ | Full | Phạm vi |
| --- | ---: | ---: | --- |
| Repeat-Question Rate | 81,8% | 0,0% | Public sample, local |
| Context Carryover Rate | 0,0% | 19,0% | Public sample, local |
| Task Success Rate | 57,1% | 85,7% | 7 scenario |
| Hallucination Rate giá/KM | 0,0% | 0,0% | 16 claim giá/KM ở full |
| WER/CER | Chưa đo | Chưa đo | Không có audio BTC khớp ground truth |

RQR giảm tương đối 100% trên mẫu nhỏ. CCR vẫn thấp: chỉ 4/21 fact bắt buộc được dùng. Một scenario (`SAMPLE-03`) chưa đạt `order.update` đúng args. 39 lượt không đủ điều kiện ≥100 lượt của BTC để dùng p95 làm bằng chứng hiệu năng. Chưa chạy vòng 1 có thay đổi được duyệt, nên không có số cải thiện do feedback.

### Kiểm tra kỹ thuật đã chạy

- `pytest` phạm vi hợp đồng, graph, voice, protocol: **124 passed**, 1 cảnh báo dependency `audioop` trên Python 3.12.
- `scripts/check_mcp.py`: phát hiện 2 server, gọi tool ping/catalog và kiểm event sai bị từ chối, exit 0; chưa thực thi memory write với DB thật.
- FastAPI TestClient: trang `/` trả 200, `/context` và `/turn/text` thiếu token trả 401.
- TOML parse thành công, `git diff --check` sạch.
- Cài RAG extras trong `.venv`, hạ `datasets` về 4.8.5 để dùng chung Hugging Face Hub với NeMo; `pip check` exit 0 và lệnh cài toàn bộ extras ở chế độ `--dry-run --no-index` exit 0.
- PostgreSQL local không mở; Docker daemon không chạy. Vì vậy chưa có end-to-end DB + RAG + API LLM tại máy này. Parakeet checkpoint có trên đĩa nhưng lần smoke trên WAV 10 giây không hoàn tất trong thời gian thử và đã dừng; không công bố transcript hay WER/CER.

## 4. Khoảng còn thiếu để đạt trọn M1

| Yêu cầu đề bài | Trạng thái hiện tại / việc cần làm |
| --- | --- |
| ≥120 transcript, ≥40 audio/1 giờ, ≥30 khách đa phiên, ≥10 khách đa kênh | Gói BTC public chưa cung cấp đủ; cần tạo/thu thập dữ liệu có quyền sử dụng, gán nhãn và chạy audit. Không dùng ghi âm khách thật chưa ẩn danh. |
| ≥20 scenario đa phiên + ≥5 scenario khó | Repo public có 7 sample; cần bổ sung test riêng và giữ bộ ẩn BTC ngoài runtime. |
| WER/CER trên ≥20 file, chuẩn hóa số/teencode | Parakeet đã nối vào đầu vào; thiếu audio khớp nhãn và chưa có pipeline chuẩn hóa số đầy đủ. |
| Call Brief ≤5 giây, chat TTFT p95 ≤3 giây / total p95 ≤8 giây | Chưa đo trên DB + provider thật và số lượt đủ lớn. |
| Vòng 0→1 có cải thiện đo được | Feedback proposal/approval/regression/compare có sẵn; cần một thay đổi tài liệu, memory hoặc script đã duyệt, chạy lại cùng input và ghi delta. |
| MCP memory read/write thực tế | Tool ghi đã có; cần DB test end-to-end và chứng minh write→read trong cùng namespace. |
| Live agent chất lượng M1 | Cần chạy end-to-end với DB, RAG corpus, API key và đánh giá gán nhãn. Bộ nhớ live hiện chỉ giữ fact đơn giản, chưa giải quyết hết identity đa kênh và mâu thuẫn phức tạp. |

Do các khoảng trên, không thể tuyên bố repo đã nghiệm thu toàn bộ M1. Các giao diện/luồng chính đã được nối và có đường chạy rõ ràng; kết quả chất lượng thực tế phụ thuộc dữ liệu và môi trường triển khai.

## Nguồn kỹ thuật

- [NVIDIA Parakeet CTC Vietnamese](https://huggingface.co/nvidia/parakeet-ctc-0.6b-Vietnamese)
- [Pipecat PipelineWorker](https://reference-server.pipecat.ai/en/latest/api/pipecat.pipeline.worker.html)
- [OpenAI gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna) và [Responses conversation state](https://developers.openai.com/api/docs/guides/conversation-state)
- [Gemini 3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) và [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing/)
