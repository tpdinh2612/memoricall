# In-the-Wild Synthetic Vietnamese Dialogue ASR & Telesale Agentic System

Hệ thống tích hợp toàn diện cho bài toán Telesale Agentic & Speech/ASR tiếng Việt, gồm **5 thành phần chính**:

1. **Synthetic Speech Data Generation (`main.py`)**: Sinh âm thanh hội thoại tự động (Agent & Customer) chuẩn **In-the-Wild Speech Data** đa vùng miền với **VieNeu-TTS** + **Zero-Shot Voice Cloning**, mô phỏng kênh thoại hẹp & nhiễu thực địa, trích xuất discrete units **mHuBERT-147**, và lọc ảo giác tự động bằng **Parakeet CTC 0.6B (Vietnamese)** + **UTMOS**.
2. **ASR Model Benchmark & Reporting (`src/evaluate_asr.py`)**: Tải và đối sánh định lượng các mô hình ASR tiếng Việt (**Parakeet-CTC 0.6B**, **Whisper Large v3 Turbo**, **PhoWhisper Large**) kèm độ tương đồng ngữ nghĩa **BamiBERT** (chi tiết xem [README-ASR.md](./README-ASR.md)).
3. **Policy RAG, Business Tools & MCP Server (`src/rag/`, `src/tools/`, `src/mcp_server.py`)**: Truy xuất chính sách `[XX-nn]` kèm guardrail (lọc bản hết hiệu lực & nội bộ), 6 tool adapters nghiệp vụ chuẩn schema và **MCP Server / CLI** cho External AI Agent.
4. **Cross-Session Memory & Contracts (`src/memory/`, `src/contracts/`)**: Lưu trữ Working/Profile/Episodic memory trên **PostgreSQL + pgvector**, phân giải danh tính khách hàng, áp policy ghi fact, freshness/TTL và sinh **Call Brief** (chi tiết xem [README-MEM01.md](./README-MEM01.md)).
5. **Agent Harness & Benchmark Evaluation (`src/agent/`, `eval/`)**: Khung điều phối agent 7 bước (`full` vs `baseline_no_memory`) xuất `TraceLog` JSONL và bộ chấm tham chiếu BTC (`reference_eval.py`) (chi tiết xem [README-HARNESS.md](./README-HARNESS.md)).

---

## 🌟 Kiến Trúc & Quy Trình Nâng Cấp Toàn Diện (Theo INSTRUCTION.md)

Hệ thống được thiết kế theo 4 trụ cột cốt lõi để đưa chất lượng âm thanh tiệm cận tối đa với dữ liệu ghi âm thực tế đời thực:

### 1. Mô Phỏng Nhiễu Môi Trường & Kênh Truyền (Acoustic Simulation & Noise Injection)
* **Trộn nhiễu nền thực tế (Speech/Noise Separation & Re-injection):** Sử dụng các file nhiễu môi trường thật trong `data/background_noise/` (`coffee_shop.m4a`, `fan.m4a`, `in_bus.m4a`, `outdoor.m4a`) được cắt ngẫu nhiên và tính toán năng lượng RMS để hòa trộn vào giọng nói với chỉ số SNR thực tế cấu hình được (mặc định 20.0 dB, dải khuyến nghị 15 – 25 dB).
* **Mô phỏng kênh thoại hẹp (Telephony Band-pass & Resampling):** Thực hiện chuỗi nén băng thông:
  $$\text{48 kHz} \longrightarrow \text{Hạ mẫu (downsample) 8 kHz (G.711 Narrow-band)} \longrightarrow \text{Nâng mẫu (upsample) 16 kHz}$$
  kết hợp bộ lọc thông dải Butterworth (High-pass filter cắt 200 Hz loại bỏ âm trầm micro, Low-pass filter cắt 3400 Hz) để tái tạo đặc trưng méo dải tần của loa điện thoại/đài vô tuyến.
* **Mô phỏng phản xạ không gian (Reverb & Room Reflections):** Convolve tín hiệu với đáp ứng xung suy hao hàm mũ (exponential decay IR) mô phỏng âm vang phòng họp, trong cabin xe bus hoặc ngoài đường.

### 2. Đa Dạng Hóa Giọng Nói & Khẩu Âm Vùng Miền (Speaker & Accent Diversity)
* **Zero-Shot Voice Cloning:** Sử dụng VieNeu-TTS v3 tự động quét và trích xuất embedding từ các file mẫu trong `data/sample_cloning/` (`<gender>_<region>_<province>.mp3`):
  - `f_bac_ha_noi.mp3`: Nữ Hà Nội (Bắc)
  - `f_nam_mien_tay.mp3`: Nữ Miền Tây (Nam)
  - `m_trung_nghe_an.mp3`: Nam Nghệ An (Trung / Bắc Trung Bộ)
  - `m_trung_phu_yen.mp3`: Nam Phú Yên (Trung / Nam Trung Bộ)
  - `m_trung_da_nang.mp3`: Nam Đà Nẵng (Trung)
  - `m_trung_hue.mp3`: Nam Huế (Trung)
* **Khẩu âm Vùng miền & Discrete Tokens (`utter-project/mHuBERT-147`):** Module `accent_converter.py` nạp mô hình đa ngữ `utter-project/mHuBERT-147` từ thư mục local `models/mHuBERT-147` (`local_files_only=True`). Trích xuất các discrete speech tokens (content bottleneck độc lập với âm sắc người nói) và tính toán Accent Similarity giữa lời thoại với mẫu giọng vùng miền chuẩn để kiểm thử sức chống chịu của ASR.
* **Nhất quán Persona Speaker xuyên suốt Scenario:** Giữ nguyên chất giọng của Agent và Customer trong cùng một kịch bản cuộc gọi (Call 1 và Call 2).
* **Mô phỏng tốc độ nói chuyện (Speech Tempo - WPM):** Thống nhất chuẩn tốc độ nói chuyện tự nhiên của người Việt (đơn âm tiết, đếm từ theo khoảng trắng) từ 200 đến 260 từ/phút (`TARGET_WPM_MIN = 200.0` đến `TARGET_WPM_MAX = 260.0`, mở rộng tới 300 WPM cho các trường hợp nói nhanh/tranh luận). Tốc độ WPM mục tiêu được phân bổ nhất quán cho từng nhân vật xuyên suốt cuộc gọi và hệ số `atempo` được tự động tính toán để đảm bảo câu thoại luôn đạt đúng tốc độ WPM quy định mà không bị kéo chậm nhân tạo.

### 3. Tối Ưu Độ Tự Nhiên & Ngữ Điệu (Prosody & Paralinguistic Naturalness)
* **Xử lý trộn ngôn ngữ (Code-Mixing & Loanwords):** Module `text_normalizer.py` chuẩn hóa tự động các từ mượn tiếng Anh thường gặp trong giao tiếp bán hàng ("voucher", "order", "ship", "check", "combo", "sale", "size", "app", "online", "COD", "BTC", "TPHCM") sang phiên âm ngữ âm tự nhiên để VieNeu-TTS phát âm trôi chảy, không vấp váp.
* **Khoảng lặng ngắt nghỉ đàm thoại linh hoạt (Variable Silence Intervals):** Thay vì khoảng dừng 400ms cố định, hệ thống chèn khoảng nghỉ ngẫu nhiên từ 300ms đến 650ms giữa các lượt nói để phản ánh nhịp điệu suy nghĩ và phản hồi tự nhiên trong cuộc gọi điện thoại.

### 4. Hậu Xử Lý & Lọc Chất lượng Dữ liệu Tự động (Quality Control & Filtering)
* **Mô hình Parakeet CTC 0.6B Local:** Toàn bộ model nhận dạng giọng nói tiếng Việt được lưu trữ và chạy hoàn toàn offline tại `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` (2.4 GB) trên GPU CUDA (hoặc CPU).
* **Kiểm duyệt Tỷ lệ Lỗi Từ (WER Threshold $\le 50\%$):** Mỗi lượt thoại sinh ra được Parakeet giải mã ngay lập tức và so sánh với văn bản gốc thông qua `jiwer`. Nếu WER > 50%, hệ thống tự động loại bỏ và kích hoạt sinh lại (re-synthesis retry) để đảm bảo không bị méo tiếng, nuốt từ hay ảo giác.
* **Đánh giá Chỉ số Acoustic & UTMOS Naturalness:**
  - Đo Tỷ lệ Tín hiệu trên Nhiễu (SNR) thực tế đạt đúng dải mục tiêu 15 - 25 dB.
  - Tích hợp mô hình **UTMOS** (`tarepan/SpeechMOS:v1.2.0` — `utmos22_strong` qua `torch.hub`) đánh giá tự động điểm số độ tự nhiên (Mean Opinion Score 1.0 - 5.0) của từng lượt thoại và ghi đầy đủ vào `metadata.json`.

---

## 📁 Cấu Trúc Dự Án Tích Hợp

```
synthetic_asr/
├── catalog/                                # Danh mục dữ liệu thật (Sản phẩm, KM, Tồn kho, CRM)
│   ├── products.json / products.csv        # 40 SKU + 96 variants
│   ├── inventory_timeline.json             # Biến động tồn kho theo ngày
│   ├── promotions.json                     # 14 chương trình KM
│   └── crm_seed.json                       # 50 hồ sơ khách hàng CRM
├── policy/                                 # 14 văn bản chính sách nghiệp vụ RAG (99 chunks)
├── schemas/                                # JSON Schemas chuẩn (Handoff, CallBrief, RAG, Memory, Trace)
├── migrations/                             # SQL migrations PostgreSQL + pgvector
├── fixtures/                               # Fixtures kiểm thử (contracts v1, memory, scenario_authoring, mem003)
├── test_set/public_sample/                 # Kịch bản mẫu public (SAMPLE-01..07) cho benchmark harness
├── eval/                                   # Harness evaluation & mock tools
│   ├── mock_tools.py                       # Bộ mock tools nghiệp vụ chuẩn
│   ├── make_example_trace.py               # Tạo trace mẫu full vs baseline_no_memory
│   └── reference_eval.py                   # Script chấm benchmark tham chiếu BTC
├── data/
│   ├── telesale_cases.json                 # 44 dialogue kịch bản benchmark (D01-D44)
│   ├── telesale_description.json           # Mô tả chi tiết kịch bản (D01-D44)
│   ├── background_noise/                   # Nhiễu nền thực tế (coffee_shop, fan, in_bus, outdoor)
│   └── sample_cloning/                     # File âm thanh mẫu (<gender>_<region>_<province>.mp3)
├── models/
│   ├── parakeet-ctc-0.6b-Vietnamese/       # Model ASR Parakeet CTC 0.6B tiếng Việt (.nemo)
│   ├── mHuBERT-147/                        # Model utter-project/mHuBERT-147 (discrete tokens)
│   └── UTMOS/                              # Model UTMOS Naturalness predictor (.pt)
├── src/
│   ├── config.py                           # Cấu hình đường dẫn, sample rate, thresholds
│   ├── audio_effects.py                    # Trộn nhiễu, Telephony filter, Reverb, đo SNR
│   ├── tts_engine.py                       # VieNeu-TTS wrapper & Zero-shot voice cloning
│   ├── voice_registry.py                   # Quản lý giọng nói và phân bổ theo Persona
│   ├── text_normalizer.py                  # Chuẩn hóa văn bản, đếm từ, tốc độ WPM
│   ├── asr_evaluator.py                    # Parakeet CTC ASR QC & WER evaluation
│   ├── accent_converter.py                 # Discrete token mHuBERT extractor
│   ├── dialogue_generator.py               # Orchestrator sinh hội thoại synthetic
│   ├── download_models.py                  # Tải weights ASR (Parakeet, Whisper Turbo, PhoWhisper)
│   ├── explore_dataset.py                  # Thống kê nhanh tập kiểm thử parquet
│   ├── test_pipeline.py                    # Smoke test BamiBERT + ASR trên 1 mẫu
│   ├── evaluate_asr.py                     # Pipeline benchmark ASR đa mô hình
│   ├── generate_report.py                  # Sinh REPORT_ASR_BENCHMARK.md từ CSV
│   ├── mcp_server.py                       # MCP Server (--stdio) & CLI Runner
│   ├── rag/                                # PolicyRetriever tra cứu [XX-nn] + guardrails
│   ├── tools/                              # ToolSchemas, ToolAdapter, ToolRegistry
│   ├── contracts/                          # Data contracts Pydantic v1.0 & BTC validators
│   ├── memory/                             # SeedStore, Identity, Repository, Policy, Freshness, CallBrief
│   └── agent/                              # AgentHarness 7 bước & TraceLog schema
├── scripts/                                # Scripts import seed, demo, generate_schemas, verify_*
├── tests/                                  # Unit & PostgreSQL integration tests
├── compose.yaml                            # Docker PostgreSQL 17 + pgvector (port 55432)
├── pyproject.toml                          # Cấu hình môi trường Memory/Harness (uv, ruff, pyright, pytest)
├── requirements.txt                        # Thư viện phụ thuộc đầy đủ cho Speech/ASR & RAG
├── main.py                                 # CLI chính sinh audio tổng hợp
└── INSTRUCTION.md                          # Hướng dẫn chi tiết quy trình 5 giai đoạn
```

---

## ⚙️ Thiết Lập Môi Trường Chung

Mọi lệnh bên dưới chạy từ thư mục gốc `synthetic_asr/`.

### 1. Môi trường Speech / ASR / MCP (`requirements.txt`)
Yêu cầu Python `3.10 – 3.12` (khuyến nghị `3.12`) và `ffmpeg` trong `PATH` (cho `pydub` xử lý `.mp3`/`.m4a`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# Nếu chạy GPU CUDA 12.4, cài torch/torchaudio bản CUDA trước:
# pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt
```

### 2. Môi trường Memory / Contracts / Harness (`uv` + PostgreSQL pgvector)
Nếu chỉ chạy nhánh Memory/Contracts/Harness (hoặc muốn tách dependency chuẩn lockfile `uv.lock`):

```powershell
uv sync --locked --python 3.12 --cache-dir .uv-cache
docker compose up -d --wait
```

> Cấu hình biến môi trường mẫu xem tại [`.env.example`](./.env.example) (`HF_TOKEN`, `DATABASE_URL`, `TEST_DATABASE_URL`, cổng mặc định `127.0.0.1:55432`).

### 3. Tải & Chuẩn Bị Model Weights (Bắt Buộc Trước Khi Chạy Speech / ASR)
Thư mục `models/` nằm trong `.gitignore` nên khi clone repo sẽ **không có sẵn weights**. Ngoài **VieNeu-TTS** và **UTMOS** (`torch.hub`) tự tải ở lần chạy đầu, các model còn lại đều đọc local nên **cần tải trước**:

```powershell
# 1. Tải Parakeet-CTC 0.6B (dùng cho main.py & evaluate_asr.py), Whisper Large v3 Turbo và PhoWhisper Large
python src/download_models.py

# 2. Tải mHuBERT-147 về models/mHuBERT-147 (bắt buộc cho main.py nếu không tắt --no-mhubert)
python -c "from huggingface_hub import snapshot_download; snapshot_download('utter-project/mHuBERT-147', local_dir='models/mHuBERT-147')"

# 3. Pre-cache BamiBERT vào Hugging Face cache (bắt buộc cho src/evaluate_asr.py và src/test_pipeline.py)
python -c "from huggingface_hub import snapshot_download; snapshot_download('Qualcomm-AI-Research/BamiBERT')"
```

> **Lưu ý:**
> - Nếu chỉ chạy **Thành phần 1 (`main.py`)** và muốn bỏ qua bước tải model local để test nhanh TTS, có thể truyền thêm `--no-asr-qc --no-mhubert`.
> - Nếu chạy **Thành phần 3, 4, 5** (RAG, MCP tools, Memory, Harness) thì **không cần** tải các model Speech/ASR trên.

---

## 🛠 Hướng Dẫn Chạy Đầy Đủ Cho Từng Thành Phần Con

### Thành phần 1: Sinh Synthetic Audio In-the-Wild (`main.py`)

> **Model cần có:** `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` (nếu bật ASR QC) và `models/mHuBERT-147/` (nếu bật mHuBERT) từ **Bước 3 ở trên**; **VieNeu-TTS** và **UTMOS** tự tải ở lần chạy đầu. Nếu chạy nhanh không cần 2 model local này, thêm `--no-asr-qc --no-mhubert`.

Kiểm tra danh sách giọng cloning & nhiễu nền:
```powershell
python main.py --list-voices
```

Kiểm tra phân bổ giọng, tốc độ WPM và cấu hình không sinh file (`--dry-run`):
```powershell
python main.py --dialogue D05 --dry-run
```

Chạy sinh âm thanh thực tế:
```powershell
# 1. Sinh 1 kịch bản cụ thể
python main.py --dialogue D05

# 2. Sinh nhiều kịch bản chỉ định
python main.py --dialogues D13,D26

# 3. Chọn ngẫu nhiên N kịch bản theo seed
python main.py --random 5 --seed 42

# 4. Sinh toàn bộ kịch bản (D01-D44)
python main.py --all
```

Các tùy chọn tinh chỉnh thường dùng của `main.py`:
- **Giọng & tốc độ nói:** `--agent-voice <voice_id> --customer-voice <voice_id> --agent-wpm 220 --customer-wpm 240`
- **Mô phỏng âm học:** `--noise {coffee_shop,fan,in_bus,outdoor,random,none} --snr 20.0`, hoặc tắt từng lớp bằng `--no-telephony`, `--no-reverb`
- **QC & trích xuất đặc trưng:** `--wer-threshold 0.5`, hoặc tắt bằng `--no-asr-qc`, `--no-utmos`, `--no-mhubert`
- **Nhịp ngắt nghỉ:** mặc định biến thiên `300-650ms`; dùng `--fixed-pause --pause-ms 400` để cố định
- **Kiểm tra dữ liệu kịch bản chuẩn hóa ASR (chỉ dùng stdlib):**
  ```powershell
  python scripts/verify_asr_sanity.py
  ```

Đầu ra được lưu tại `results/<ID>/` (`<ID>_<idx>.mp3`, `<ID>_total.mp3`, `metadata.json`) và tổng hợp ở `results/generation_manifest.json`.

---

### Thành phần 2: Benchmark & Đánh Giá Mô Hình ASR (`src/evaluate_asr.py`)

> Xem hướng dẫn đầy đủ hơn tại [README-ASR.md](./README-ASR.md). Yêu cầu đặt tập kiểm thử tại `data/test/test_asr_performance.parquet`.

```powershell
# 1. Tải checkpoints từ Hugging Face về models/ (Parakeet, Whisper Turbo, PhoWhisper)
python src/download_models.py

# 2. Khám phá thống kê dữ liệu parquet
python src/explore_dataset.py

# 3. Smoke test pipeline (BamiBERT + Whisper + Parakeet) trên 1 mẫu
python src/test_pipeline.py

# 4. Chạy benchmark đánh giá
python src/evaluate_asr.py --samples 200                              # Thử nhanh 200 mẫu
python src/evaluate_asr.py --samples -1                               # Toàn bộ tập dữ liệu
python src/evaluate_asr.py --samples 200 --models parakeet,whisper-turbo  # Chọn model cụ thể

# 5. Sinh lại báo cáo Markdown từ CSV có sẵn (không chạy lại model)
python src/generate_report.py
```

Đầu ra lưu tại `results/asr_model_comparison_metrics.csv`, `results/asr_predictions_detailed.csv`, và `results/REPORT_ASR_BENCHMARK.md`.

---

### Thành phần 3: Policy RAG, Business Tools & MCP Server (`src/mcp_server.py`, `src/tools/`)

Kiểm tra `ToolRegistry` Python API (6 adapters: `crm.get_customer`, `catalog.search`, `inventory.check`, `order.create`, `schedule.callback`, `handoff.transfer`):
```powershell
python -c "from src.tools import ToolRegistry; print(ToolRegistry.with_default_tools().execute('catalog.search', {'query': 'máy lọc'}))"
```

Chạy từng tool trực tiếp qua CLI của `mcp_server.py`:
```powershell
# Liệt kê toàn bộ 8 tools hỗ trợ
python src/mcp_server.py --list-tools

# 1. RAG tra cứu chính sách [XX-nn] (tự lọc bản hết hiệu lực & chặn chunk nội bộ)
python src/mcp_server.py --tool rag_search_policy --args '{"query": "thời hạn đổi trả máy lọc không khí", "top_k": 3}'

# 2. Tra cứu Catalog / Tồn kho theo ngày / Báo giá KM / Hồ sơ CRM
python src/mcp_server.py --tool catalog_search --args '{"sku": "SKU-AP-Y"}'
python src/mcp_server.py --tool inventory_check --args '{"sku": "SKU-AP-Y", "on": "2026-10-21"}'
python src/mcp_server.py --tool pricing_get_quote --args '{"sku": "SKU-AP-Y", "on": "2026-10-21", "qty": 1}'
python src/mcp_server.py --tool crm_get_customer --args '{"zalo_id": "zalo_hoa73"}'

# 3. Chuẩn hóa text nói ASR & kích hoạt sinh audio qua tool
python src/mcp_server.py --tool format_asr_text --args '{"text": "Mẫu SKU-AP-Y giá 5.200.000đ"}'
python src/mcp_server.py --tool synthesize_audio --args '{"dialogue_id": "D05", "dry_run": true}'
```

Chạy chế độ **MCP Stdio Server** (tích hợp Claude Code, Cursor, Gemini CLI):
```powershell
python src/mcp_server.py --stdio
```

---

### Thành phần 4: Memory Xuyên Phiên (PostgreSQL + pgvector) & Contracts (`src/memory/`, `src/contracts/`)

> Chi tiết kiến trúc xem [README-MEM01.md](./README-MEM01.md). Đảm bảo đã chạy `docker compose up -d --wait`.

```powershell
# 1. Nạp dữ liệu CRM seed (tự động chạy SQL migrations)
python -m scripts.import_crm_seed

# 2. Chạy các script demo từng mốc Memory
python -m scripts.demo_mem001                          # Identity resolution & SeedStore
python -m scripts.demo_mem002                          # MemoryRepository 2 phiên
python -m scripts.demo_memory_services --write-example # Policy + CallBrief (xuất artifacts/call_brief.json)

# 3. Replay bộ kiểm tra sanity MEM-003 trên PostgreSQL thật
python -m scripts.run_mem003_sanity --suite core       # Bộ core sanity_cases.json
python -m scripts.run_mem003_sanity --suite dataset    # Bộ dialogue_cases.json

# 4. Kiểm tra đồng bộ JSON Schema & authoring scenario/RAG contracts
python -m scripts.generate_schemas --check             # Bỏ --check để ghi cập nhật vào schemas/
python -m scripts.validate_scenario_handoff --check-schemas
```

Chạy kiểm chứng chất lượng (lint + format + schema drift + pyright + pytest):
```powershell
# Chỉ chạy unit/schema (không cần Postgres)
python -m scripts.verify_mem001
python -m scripts.verify_mem002
python -m scripts.verify_memory_services
python -m scripts.verify_pm003

# Chạy full regression kèm PostgreSQL thật (thêm --with-postgres)
python -m scripts.verify_mem001 --with-postgres
python -m scripts.verify_memory_services --with-postgres
```

---

### Thành phần 5: Agent Harness & Đánh Giá Benchmark BTC (`src/agent/`, `eval/`)

> Chi tiết contract & trace log xem [README-HARNESS.md](./README-HARNESS.md).

Sinh trace mẫu đối chứng (`full` vs `baseline_no_memory`) và chạy script chấm tham chiếu BTC:
```powershell
# 1. Tạo file trace ví dụ tại eval/runs/full.jsonl và eval/runs/baseline.jsonl
Push-Location eval
python make_example_trace.py ../test_set/public_sample

# 2. Chấm 5 chỉ số BTC (RQR, CCR, TSR, Hallucination Rate, Latency, Guardrails)
python reference_eval.py --scenarios ../test_set/public_sample --trace runs/full.jsonl --baseline runs/baseline.jsonl --out runs/report_example.json
Pop-Location
```

*(Tùy chọn khi có kết quả ASR hoặc RAG: truyền thêm `--asr ../asr` hoặc `--rag <path_to_rag_results.json>` vào `reference_eval.py` khi chạy từ `eval/`.)*

Kiểm tra nhanh toàn bộ source code & test suite:
```powershell
python -m compileall -q src
python -m pytest tests/test_contracts.py tests/test_pm003_contracts.py tests/test_scenario_handoff.py

# Hoặc chạy toàn bộ tests (set TEST_DATABASE_URL để không skip các test Postgres)
$env:TEST_DATABASE_URL="postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory"
python -m pytest
```

---

## 📊 Cấu Trúc File Metadata (`results/DXX/metadata.json`)

Mỗi dialogue sinh ra đều đi kèm file manifest định dạng chuẩn:
```json
{
  "dialogue_id": "D26",
  "scenario_ref": "SC-11 call_2",
  "acoustic_environment": {
    "noise_type": "random",
    "target_snr_db": 20.0,
    "telephony_channel_simulated": true,
    "reverb_simulated": true,
    "variable_pauses": true
  },
  "agent": {
    "assigned_voice": "f_bac_ha_noi",
    "speed": 1.5
  },
  "customer": {
    "assigned_voice": "f_nam_mien_tay",
    "speed": 1.05
  },
  "turns": [
    {
      "idx": 3,
      "speaker": "A",
      "voice": "f_bac_ha_noi",
      "text": "dạ số đang gọi có nhiều người sử dụng, chị cho em biết tên để em không nhầm hồ sơ ạ",
      "word_count": 21,
      "audio_file": "D26_3.mp3",
      "duration_sec": 6.24,
      "speech_wpm": 201.9,
      "noise_injected": "coffee_shop",
      "measured_snr_db": 20.0,
      "asr_hypothesis": "Dạ số đang gọi có nhiều người sử dụng chị cho em biết tên để em không nhầm hồ sơ ạ.",
      "wer": 0.0476,
      "passed_qc": true
    }
  ],
  "total_audio_file": "D26_total.mp3",
  "inter_turn_pauses_ms": [627, 357, 312, 440, 425, 414, 371],
  "total_duration_sec": 35.985,
  "avg_wpm": 249.1,
  "avg_wer": 0.2786,
  "avg_snr_db": 20.0
}
```

---

## 📚 Thông Tin Gói Dữ Liệu BTC & Harness Evaluation

Hướng dẫn chạy hệ thống đã xây trên gói dữ liệu này: [report.md](report.md). Hướng dẫn agent live chi tiết: [agent.md](agent.md).

Hướng dẫn chạy hệ thống đã xây trên gói dữ liệu này: [report.md](report.md). Hướng dẫn agent live chi tiết: [agent.md](agent.md).

Hướng dẫn chạy hệ thống đã xây trên gói dữ liệu này: [report.md](report.md). Hướng dẫn agent live chi tiết: [agent.md](agent.md).

Hướng dẫn chạy hệ thống đã xây trên gói dữ liệu này: [report.md](report.md). Hướng dẫn agent live chi tiết: [agent.md](agent.md).

Ngày quy ước "hôm nay" của toàn bộ dữ liệu: **2026-10-15** (`reference_date`). Mọi kiểm tra "khuyến mãi còn hiệu lực" tính theo ngày này, hoặc theo `call_date` / `days_later` trong kịch bản.

| Đường dẫn | Nội dung | Dùng cho |
|---|---|---|
| `catalog/products.json`, `products.csv` | 40 sản phẩm (3 ngành) + 96 biến thể size/màu (có phụ thu size lớn), 2 SKU ngừng bán có successor, 2 combo | tool `catalog.search`, `inventory.check` |
| `catalog/inventory_timeline.json` | Tồn kho thay đổi theo ngày (hết hàng giữa 2 cuộc gọi, ngày về hàng) | `inventory.check(on=...)` |
| `catalog/promotions.json` | 14 chương trình KM: có điều kiện (min_qty, loại size, 1 lần/khách, theo vùng, thu cũ đổi mới), 3 **đã hết hạn**, 1 chưa bắt đầu | `pricing.get_quote`, HR, KM-04 chọn KM có lợi nhất |
| `catalog/crm_seed.json` | 50 khách seed (SĐT, Zalo ID, FB ID); có khách lịch sử 8 tháng, đơn đang giao, **2 người chung SĐT** | `crm.get_customer`, identity resolution, TTL |
| `policy/*.md` | 14 tài liệu, 99 chunk `[XX-nn]`: chính sách hiện hành + **bản cũ hết hiệu lực** + changelog + **tài liệu nội bộ không được lộ** + lịch nghỉ + spec bảng + playbook + tài liệu nhiễu | RAG, guardrail, version conflict |
| `rag/qa_labeled.json` | 60 câu, 6 loại (single/multi_hop/version_conflict/unanswerable/restricted/numeric) | Recall@k, abstain, version accuracy (M2) |
| `schemas/` | Schema tool mock, HandoffBrief, CallBrief, trace log, `scenario_format.md` | thống nhất để chấm chéo |
| `eval/mock_tools.py` | **Mock tool tham chiếu** (giá sau KM theo điều kiện, tồn kho theo ngày, COD limit, dời lịch ngày nghỉ, SĐT chung, mask PII) | bọc thành MCP hoặc đối chiếu |
| `simulator/` | Spec customer simulator + 12 persona prompt chuẩn | M2, so sánh chéo |
<<<<<<< Updated upstream
| `asr/ground_truth.json` | 12 hội thoại đa lượt (86 lượt, 2 người nói, ~12 phút), 4 có nhiễu; entity theo lượt | WER/CER/Entity Accuracy + diarization (M2) |
| `eval/reference_eval.py` | Script chấm tham chiếu: 5 chỉ số, TSR ca khó, guardrail violations, memory checks, latency, WER/CER/diarization, RAG (`--rag`) | tái lập bằng script này |
=======
| `eval/llm_judge_rubric.json` | 12 tiêu chí PASS/FAIL + prompt judge | M2, tiêu chí 6 |
| `test_set/public_sample/` | 7 kịch bản mẫu (5 thường + 2 ca khó: ASR lỗi/teencode, chính sách cũ) | để team làm script chấm chạy được trên định dạng của BTC |
| `asr/ground_truth.json` | 12 hội thoại đa lượt (86 lượt, 2 người nói, ~12 phút), 4 có nhiễu; entity theo lượt | WER/CER/Entity Accuracy + diarization (M2); audio BTC sinh bằng `make_audio.py` (Gemini TTS / ElevenLabs / F5-TTS-Vietnamese) |
| `eval/reference_eval.py` | Script chấm tham chiếu: 5 chỉ số, TSR ca khó, guardrail violations, memory checks, latency, WER/CER/diarization, RAG (`--rag`) | con số của team phải tái lập được bằng script này |
| `eval/validate_scenarios.py` | Kiểm tra kịch bản ↔ catalog nhất quán qua mock_tools | BTC chạy sau mỗi lần sửa |
| `eval/make_example_trace.py`, `eval/runs/` | Trace ví dụ + báo cáo mẫu | xem định dạng trace |
| `eval/huong-dan-do-latency.md` | Quy tắc đo TTFT / Total / TTFA / Call Brief | bảng hiệu năng (đã chỉnh sửa) |
| `DIEU-CHINH-DE.md` | Các điểm đề thi được điều chỉnh/bổ sung | mọi team |
| `GIAI-DAP-MENTOR.md` | Trả lời câu hỏi của mentor Team 5, 8, 10 | mọi team |

## Những gì BTC giữ lại (team không nhận)

Bộ test ẩn 41 kịch bản (cùng định dạng `test_set/public_sample/`), 8/12 hội thoại ground truth ASR (team nhận 4 mẫu D01–D04), và script sinh dữ liệu. Ngày chấm BTC phát bộ ẩn + audio đầy đủ, chạy hệ thống của team ở 2 cấu hình và chấm bằng `eval/reference_eval.py` đúng như file trong gói này.

## Quy trình chấm chéo

1. Team nộp repo; README của team phải có lệnh dạng `python run_eval.py --scenarios <dir> --config full|baseline_no_memory --out trace.jsonl`.
2. BTC thay `<dir>` bằng bộ ẩn, chạy 2 cấu hình, rồi `python eval/reference_eval.py --scenarios <dir> --trace full.jsonl --baseline baseline.jsonl --asr <asr_dir>`.
3. Bảng A.6 in ra từ script là con số chính thức để so giữa các team. Phần `questions[]`/`claims[]` trong trace do extractor của team sinh — BTC chấm tay ngẫu nhiên 20 lượt để kiểm tra extractor có "ăn gian" không (bỏ sót câu hỏi/claim).
4. Metric team tự bổ sung, simulator, Recall@k trên tài liệu riêng: chấm ở tiêu chí 4/6 theo chất lượng phân tích, không so số tuyệt đối.
<<<<<<< Updated upstream
>>>>>>> Stashed changes
=======
>>>>>>> Stashed changes
