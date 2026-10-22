# In-the-Wild Synthetic Vietnamese Dialogue ASR System

Hệ thống sinh âm thanh hội thoại tự động (Agent & Customer) chuẩn **In-the-Wild Speech Data** cho 40 kịch bản cuộc gọi đa vùng miền, kết hợp mô hình sinh tiếng nói **VieNeu-TTS**, kỹ thuật **Zero-Shot Voice Cloning**, bộ mô phỏng suy hao âm học kênh truyền thực tế, và bộ lọc ảo giác chất lượng cao bằng mô hình ASR **Parakeet CTC 0.6B (Vietnamese)** lưu trữ hoàn toàn cục bộ (offline/local).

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

## 📁 Cấu Trúc Dự Án

```
synthetic_asr/
├── data/
│   ├── memory_retrieval_sanity_cases.json  # 40 dialogue kịch bản benchmark
│   ├── sanity_description.json            # Mô tả chi tiết kịch bản
│   ├── background_noise/                   # Nhiễu nền thực tế (coffee_shop, fan, in_bus, outdoor)
│   └── sample_cloning/                     # File âm thanh mẫu (<gender>_<region>_<province>.mp3)
├── models/
│   ├── parakeet-ctc-0.6b-Vietnamese/       # Model ASR Parakeet CTC 0.6B tiếng Việt (local .nemo)
│   ├── mHuBERT-147/                        # Model utter-project/mHuBERT-147 & Faiss discrete index (local)
│   └── UTMOS/                              # Model UTMOS Naturalness MOS predictor (local .pt)
│       └── parakeet-ctc-0.6b-vi.nemo       # 2.4 GB checkpoint offline
├── src/
│   ├── __init__.py
│   ├── config.py             # Cấu hình đường dẫn, sample rate, thresholds
│   ├── audio_effects.py      # AudioEffectsEngine: Trộn nhiễu, Telephony filter, Reverb, đo SNR
│   ├── asr_evaluator.py      # ASREvaluator: Parakeet CTC loader, tính WER, lọc ảo giác
│   ├── text_normalizer.py    # Xử lý code-mixing từ mượn, đếm từ, cân chỉnh 120-150 WPM
│   ├── audio_utils.py        # Xuất MP3 (atempo), ghép nối variable silence (300-650ms)
│   ├── voice_registry.py     # Quét động giọng mẫu clone & phân bổ ma trận giọng theo vùng miền
│   ├── tts_engine.py         # Wrapper VieNeu-TTS v3 và đăng ký giọng clone
│   └── dialogue_generator.py # Pipeline điều phối trọn gói End-to-End
├── results/                  # Thư mục chứa kết quả audio và metadata
│   ├── D26/                  # Audio từng lượt (D26_1..8.mp3), D26_total.mp3, metadata.json
│   └── generation_manifest.json
├── main.py                   # Giao diện dòng lệnh CLI linh hoạt
├── requirements.txt          # Danh sách thư viện phụ thuộc
└── README.md
```

---

## 🛠️ Cài Đặt Môi Trường (Virtual Environment)

> [!NOTE]
> Hướng dẫn dưới đây giả định môi trường ảo `.venv` được khởi tạo và chạy trực tiếp bên trong thư mục `synthetic_asr/`.

### 1. Khởi tạo môi trường ảo Python 3.12:
```bash
cd synthetic_asr
python -m venv .venv
```

### 2. Kích hoạt môi trường:
- **Trên Windows (PowerShell):**
  ```powershell
  .venv\Scripts\Activate.ps1
  ```
- **Trên Windows (Command Prompt):**
  ```cmd
  .venv\Scripts\activate.bat
  ```
- **Trên Linux/macOS:**
  ```bash
  source .venv/bin/activate
  ```

### 3. Cài đặt các thư viện cần thiết:
```bash
pip install -r requirements.txt
```

### 4. Đảm bảo mô hình ASR Parakeet CTC đã có trong `models/`:
Kiểm tra file `synthetic_asr/models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` đã sẵn sàng (dung lượng ~2.4 GB).

---

## 🚀 Hướng Dẫn Sử Dụng CLI

### 1. Xem danh sách giọng mẫu và file nhiễu nền
```bash
python main.py --list-voices
```

### 2. Chạy thử nghiệm kiểm tra phân bổ (Dry Run)
Xem trước phân bổ giọng, tốc độ nói (1.0x – 1.5x) và cấu hình âm học mà không tốn thời gian sinh audio:
```bash
python main.py --dry-run -d D26
```

### 3. Chạy Pipeline mới cho Dialogue D26 (Hà Nội & Miền Tây)
Sinh hoàn chỉnh 8 lượt thoại cho cuộc gọi **D26** (Khách hàng: Nữ Miền Tây `f_nam_mien_tay`, Tổng đài: Nữ Hà Nội `f_bac_ha_noi`) với đầy đủ tính năng in-the-wild và kiểm duyệt chất lượng ASR Parakeet:
```bash
python main.py -d D26
```

Kết quả sinh tại `results/D26/`:
- `D26_1.mp3` đến `D26_8.mp3`: Từng lượt thoại với nhiễu môi trường, lọc băng thông điện thoại 8k-16k, và hiệu ứng vang phản xạ.
- `D26_total.mp3`: File ghép toàn bộ cuộc gọi với khoảng nghỉ tự nhiên biến thiên (300 – 650ms).
- `metadata.json`: Báo cáo chi tiết từng lượt thoại (WER, WPM, SNR, ASR hypothesis, tốc độ, khoảng nghỉ).

### 4. Chạy Dialogue D13 (Nghệ An & Phú Yên)
```bash
python main.py -d D13
```

### 5. Chọn Ngẫu Nhiên N Dialogue (Ví dụ: 20 Dialogue với Seed 42)
Lấy mẫu ngẫu nhiên $N$ cuộc gọi từ danh sách 40 dialogue (mặc định sử dụng seed 42 từ `config.py` để đảm bảo tính nhất quán và tái lập):
```bash
python main.py --random 20
```
* **Xem trước danh sách 20 dialogue được chọn (Dry Run, không tốn thời gian sinh):**
  ```bash
  python main.py --random 20 --dry-run
  ```
* **Thay đổi seed ngẫu nhiên nếu muốn tập mẫu khác:**
  ```bash
  python main.py --random 20 --seed 99
  ```

### 6. Tùy biến Tham Số Âm Học Thực Tế (In-the-wild Knobs)
Hệ thống cho phép can thiệp sâu vào từng hiệu ứng âm học:

* **Chọn loại nhiễu cụ thể và mức SNR:**
  ```bash
  python main.py -d D26 --noise coffee_shop --snr 18.0
  ```
  *(Các lựa chọn noise: `coffee_shop`, `fan`, `in_bus`, `outdoor`, `random`, `none`)*

* **Chỉ sinh âm thanh sạch (Clean audio, tắt nhiễu, tắt lọc điện thoại và reverb):**
  ```bash
  python main.py -d D26 --noise none --no-telephony --no-reverb
  ```

* **Điều chỉnh ngưỡng lọc ảo giác ASR (mặc định WER $\le 0.5$):**
  ```bash
  python main.py -d D26 --wer-threshold 0.40
  ```

* **Gán giọng hoặc tốc độ chỉ định cho Agent / Customer:**
  ```bash
  python main.py -d D26 --agent-voice f_bac_ha_noi --agent-speed 1.2 --customer-voice f_nam_mien_tay --customer-speed 1.1
  ```

### 7. Chạy Hàng Loạt Toàn Bộ 40 Kịch Bản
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
      "asr_hypothesis": "Dạ số đang gọi có nhiều người sử dụng.ị cho em biết tên để em không nhầm hồ sơ ạ.",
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
