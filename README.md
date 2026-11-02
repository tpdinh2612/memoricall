# In-the-Wild Synthetic Vietnamese Dialogue ASR & Telesale Agentic System

Hệ thống tích hợp toàn diện gồm:
1. **Synthetic Speech Data Generation Pipeline**: Sinh âm thanh hội thoại tự động (Agent & Customer) chuẩn **In-the-Wild Speech Data** cho các kịch bản cuộc gọi đa vùng miền, kết hợp mô hình sinh tiếng nói **VieNeu-TTS**, kỹ thuật **Zero-Shot Voice Cloning**, bộ mô phỏng suy hao âm học kênh truyền thực tế, và bộ lọc ảo giác chất lượng cao bằng mô hình ASR **Parakeet CTC 0.6B (Vietnamese)** lưu trữ offline/local.
2. **Scenario Schema, RAG & Handoff Knowledge Base**: Toàn bộ hệ thống schemas (CallBrief, HandoffBrief, KnowledgeRequest/Result), kho dữ liệu catalog (`products.json`, `inventory_timeline.json`, `promotions.json`, `crm_seed.json`), chính sách nghiệp vụ (`policy/*.md`), mock tools và harness evaluation từ đề thi AI Challenge Vòng 1.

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
* **Khẩu âm Vùng miền & Discrete Tokens (`utter-project/mHuBERT-147`):** Module `accent_converter.py` tải và chạy trực tiếp mô hình đa ngữ `utter-project/mHuBERT-147` lưu trữ local tại `models/mHuBERT-147`. Trích xuất các discrete speech tokens (content bottleneck độc lập với âm sắc người nói) và tính toán Accent Similarity giữa lời thoại với mẫu giọng vùng miền chuẩn để kiểm thử sức chống chịu của ASR.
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
  - Tích hợp mô hình **UTMOS** (`models/UTMOS/utmos22_strong.pt`) đánh giá tự động điểm số độ tự nhiên (Mean Opinion Score 1.0 - 5.0) của từng lượt thoại và ghi đầy đủ vào `metadata.json`.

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
├── schemas/                                # JSON Schemas chuẩn (Handoff, CallBrief, RAG, Trace)
├── eval/                                   # Harness evaluation & mock tools
│   ├── mock_tools.py                       # Bộ mock tools nghiệp vụ chuẩn
│   └── reference_eval.py                   # Script chấm benchmark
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
│   ├── dialogue_generator.py               # Orchestrator sinh hội thoại
│   ├── contracts/                          # Data contracts (Pydantic / Dataclasses)
│   ├── memory/                             # Memory storage & retrieval logic
│   └── agent/                              # Agent Harness logic
├── main.py                                 # CLI chính sinh audio tổng hợp
├── INSTRUCTION.md                          # Hướng dẫn chi tiết quy trình 4 trụ cột
└── requirements.txt                        # Thư viện phụ thuộc
```

---

## 🛠 Hướng Dẫn Sử Dụng CLI

### 1. Kiểm tra cấu hình (Dry run)
```bash
python main.py --dialogue D05 --dry-run
```

### 2. Sinh âm thanh cho 1 kịch bản
```bash
python main.py --dialogue D05
```

### 3. Sinh toàn bộ 40 hội thoại
```bash
python main.py --all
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
| `asr/ground_truth.json` | 12 hội thoại đa lượt (86 lượt, 2 người nói, ~12 phút), 4 có nhiễu; entity theo lượt | WER/CER/Entity Accuracy + diarization (M2) |
| `eval/reference_eval.py` | Script chấm tham chiếu: 5 chỉ số, TSR ca khó, guardrail violations, memory checks, latency, WER/CER/diarization, RAG (`--rag`) | tái lập bằng script này |
