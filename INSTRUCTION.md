# HƯỚNG DẪN ĐIỀU HÀNH & ĐÓNG GÓI MODULE (INSTRUCTION.MD)
## Hệ Thống Sinh Dữ Liệu Luyện & Đánh Giá Telesale Đa Phương Thức (RAG + ASR Speech Pipeline)

> **Dành cho:** External AI Agents (Cursor, Claude Code, Gemini CLI, Autogen) và Kỹ sư Forward Deployed.
> **Mục tiêu:** Tạo dữ liệu hội thoại tổng hợp (**Synthetic Spoken Dialogue**) và file âm thanh mô phỏng thực địa (**In-the-Wild Speech Data**) có độ chân thực cao, triệt tiêu hoàn toàn ảo giác (Zero Hallucination) nhờ đối chiếu RAG & Catalog, và vượt qua kiểm duyệt chất lượng ASR tự động.

---

## 🏗 1. Kiến Trúc 5 Giai Đoạn (End-to-End Generation Loop)

```
[External AI Agent / Generator LLM]
                  │
                  ▼
┌────────────────────────────────────────────────────────┐
│ Giai đoạn 0: RAG & Catalog Knowledge Alignment         │
│  - Tra cứu chính sách [XX-nn] qua PolicyRetriever      │
│  - Check tồn kho theo ngày: inventory_check(sku, on)   │
│  - Tính báo giá & khuyến mãi: pricing_get_quote(...)   │
│  - Resolve CRM khách & SĐT chung: crm_get_customer(...)│
└─────────────────────────┬──────────────────────────────┘
                          │
                          ▼
┌────────────────────────────────────────────────────────┐
│ Giai đoạn 1: Chuẩn Hóa Văn Bản Hội Thoại (Phonetic)   │
│  - Hạ toàn bộ chữ thường (lowercase), không dấu câu    │
│  - Viết số bằng chữ: "năm triệu hai trăm nghìn"        │
│  - Phiên âm nhãn hiệu & từ viết tắt: "e pia", "cê ô đê"│
│  - Gán nhãn Entity chuẩn hóa theo từng turn idx       │
└─────────────────────────┬──────────────────────────────┘
                          │
                          ▼
┌────────────────────────────────────────────────────────┐
│ Giai đoạn 2: Khẩu Âm & Nhất Quán Giọng Nói (Prosody)  │
│  - Zero-shot Voice Cloning (data/sample_cloning)       │
│  - Phân bổ khẩu âm vùng miền: Bắc, Trung, Nam          │
│  - Đồng bộ tempo người Việt: 200 - 260 WPM             │
└─────────────────────────┬──────────────────────────────┘
                          │
                          ▼
┌────────────────────────────────────────────────────────┐
│ Giai đoạn 3: Mô Phỏng Kênh Thoại & Nhiễu Thực Địa      │
│  - Trộn nhiễu nền thực tế (data/background_noise)      │
│  - Kênh thoại G.711: Downsample 8kHz -> Upsample 16kHz │
│  - Lọc thông dải (Butterworth HPF 200Hz, LPF 3400Hz)   │
│  - Mô phỏng âm vang phòng (Exponential Decay Reverb)   │
│  - Chèn khoảng lặng linh hoạt giữa các lượt (300-650ms)│
└─────────────────────────┬──────────────────────────────┘
                          │
                          ▼
┌────────────────────────────────────────────────────────┐
│ Giai đoạn 4: Hậu Xử Lý & Lọc Ảo Giác Bằng ASR QC       │
│  - Giải mã audio bằng local Parakeet CTC 0.6B ASR      │
│  - Lọc bỏ turn có WER > 50% (kích hoạt re-synthesis)  │
│  - Đo lường SNR thực tế (15 - 25 dB) & UTMOS Score     │
│  - Xuất bản metadata.json và audio file hoàn chỉnh     │
└────────────────────────────────────────────────────────┘
```

---

## 📦 2. Danh Mục Modules & Interfaces

Hệ thống được đóng gói thành các module độc lập trong thư mục `src/`:

| Module | Chức năng cốt lõi | Public Classes / Functions |
|---|---|---|
| `src.rag.policy_retriever` | RAG tra cứu 99 policy chunks `[XX-nn]`, chặn tài liệu nội bộ `NB-01/03/04`, cảnh báo hết hiệu lực | `PolicyRetriever`, `search()`, `format_evidence_for_agent()` |
| `src.tools.adapters` & `eval.mock_tools` | Mock tools tra cứu Catalog, CRM, Inventory timeline, Quoting | `catalog_search()`, `inventory_check()`, `pricing_get_quote()`, `crm_get_customer()` |
| `src.text_normalizer` | Chuẩn hóa phiên âm âm thanh spoken ASR, số thành chữ, đếm WPM | `clean_spoken_asr_text()`, `number_to_vietnamese_words()`, `phone_to_words()`, `calibrate_speed_for_target_wpm()` |
| `src.voice_registry` | Quản lý personas, phân bổ giọng đọc cố định theo kịch bản | `VoiceRegistry`, `allocate_dialogue_voices()` |
| `src.audio_effects` | Hòa trộn nhiễu RMS, mô phỏng kênh thoại 8k/16k, lọc tần số, reverb | `AudioEffectsEngine`, `apply_acoustic_pipeline()`, `measure_snr()` |
| `src.asr_evaluator` | Kiểm duyệt chất lượng audio bằng Parakeet CTC 0.6B local | `ASREvaluator`, `transcribe_and_evaluate()` |
| `src.dialogue_generator` | Orchestrator điều phối toàn bộ quy trình tổng hợp | `DialogueGenerator`, `generate_dialogue()` |
| `src.mcp_server` | Máy chủ MCP / CLI chuẩn cho External AI Agent | `call_tool()`, `run_stdio_mcp_server()`, `TOOLS` |

---

## 🤖 3. Hướng Dẫn External AI Agent Sử Dụng MCP & CLI

External AI Agent có thể sử dụng hệ thống qua 3 phương thức:

### Cách 1: Chạy trực tiếp qua CLI Tool Runner
```bash
# 1. Tra cứu chính sách RAG (đổi trả, bảo hành, phí ship, COD limit)
python src/mcp_server.py --tool rag_search_policy --args '{"query": "thời hạn đổi trả máy lọc không khí"}'

# 2. Tra cứu catalog sản phẩm & kiểm tra tồn kho theo ngày
python src/mcp_server.py --tool catalog_search --args '{"sku": "SKU-AP-Y"}'
python src/mcp_server.py --tool inventory_check --args '{"sku": "SKU-AP-Y", "on": "2026-10-21"}'

# 3. Tính báo giá và khuyến mãi tối ưu (quy tắc KM-04)
python src/mcp_server.py --tool pricing_get_quote --args '{"sku": "SKU-AP-Y", "on": "2026-10-21"}'

# 4. Chuẩn hóa câu thoại sang dạng âm đọc ASR (lowercase, bỏ dấu câu, số thành chữ)
python src/mcp_server.py --tool format_asr_text --args '{"text": "Dạ mẫu SKU-AP-Y giá 5.200.000đ, tặng màng lọc đến 22/10!"}'

# 5. Xác thực cấu trúc kịch bản hội thoại JSON trước khi sinh audio
python src/mcp_server.py --tool validate_dialogue --args '{"dialogue": { ... }}'

# 6. Kiểm tra Voice Allocation Matrix (Dry Run)
python main.py --dialogue D05 --dry-run

# 7. Kích hoạt sinh toàn bộ Audio + ASR QC cho một hội thoại
python main.py --dialogue D05
```

### Cách 2: Kết Nối MCP Server Qua Stdio (JSON-RPC)
External AI Agent (như Claude Code hoặc Cursor) có thể khởi chạy server ở chế độ MCP stdio:
```bash
python src/mcp_server.py --stdio
```
Cấu hình mẫu trong `claude_desktop_config.json` hoặc Agent tool config:
```json
{
  "mcpServers": {
    "telesale_synthetic_asr": {
      "command": "python",
      "args": [
        "c:/Users/VINH/OneDrive - VNU-HCMUS/Attachments/Desktop/sudo code/synthetic_asr/src/mcp_server.py",
        "--stdio"
      ]
    }
  }
}
```

### Cách 3: Gọi Trực Tiếp Bằng Python API Trong Code
```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(".").resolve()))

from src.rag import PolicyRetriever
from eval.mock_tools import pricing_get_quote, inventory_check
from src.dialogue_generator import DialogueGenerator

# 1. RAG retrieval
retriever = PolicyRetriever()
evidence = retriever.format_evidence_for_agent("chính sách đổi size giày")
print("RAG Chunks:", evidence["retrieved_chunk_ids"])

# 2. Check catalog quote on specific date
quote = pricing_get_quote(sku="SKU-SN-RUN2", on="2026-10-21")
print("Final price:", quote["final_price_vnd"])

# 3. Audio generation orchestrator
generator = DialogueGenerator()
# Sinh audio với đầy đủ 4 trụ cột
target_dialogue = generator.get_all_dialogues()[0]
result = generator.generate_dialogue(target_dialogue, dry_run=False)
```

---

## 📋 4. Quy Chuẩn Dữ Liệu Đầu Ra (Output Artifacts)

Mỗi kịch bản cuộc gọi được tạo ra sẽ xuất ra thư mục `results/DXX/`:
* `DXX_total.mp3`: File âm thanh hội thoại hoàn chỉnh (trộn giọng Agent, Customer, nhiễu nền thực tế, kênh thoại 8k/16k và khoảng lặng tự nhiên).
* `DXX_Y.mp3`: File âm thanh từng turn riêng biệt đã vượt qua kiểm duyệt QC.
* `metadata.json`: Báo cáo chỉ số toàn diện:
  - `measured_snr_db`: Tỷ lệ tín hiệu trên nhiễu thực tế (chuẩn 15 - 25 dB).
  - `wer`: Word Error Rate giải mã qua Parakeet CTC 0.6B local ($\le 50\%$).
  - `avg_wpm`: Tốc độ đàm thoại trung bình (chuẩn 200 - 260 WPM).
  - `passed_qc`: `true` nếu mọi turn đều đạt yêu cầu.
