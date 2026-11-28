# HƯỚNG DẪN VẬN HÀNH & TÁI HIỆN THỰC NGHIỆM ASR (REPRODUCE GUIDE)

Tài liệu hướng dẫn cấu trúc thư mục, quy trình chuẩn bị dữ liệu và các bước tái hiện (reproduce) toàn bộ pipeline tiền xử lý, đánh giá benchmark 3 mô hình nhận dạng giọng nói tiếng Việt (**NVIDIA Parakeet-CTC 0.6B**, **OpenAI Whisper Large v3 Turbo**, **VinAI PhoWhisper Large**).

---

## 🎙️ 1. Pipeline Sinh Dataset cho Speech Audio

Quy trình tạo lập và lọc dữ liệu âm thanh huấn luyện (Training & Gold Audio) được mô hình hóa theo sơ đồ dưới đây:

![Pipeline sinh dataset cho speech audio](../data/assets/dataset_generate.png)

### Tóm tắt luồng xử lý:
1. **Kiểm định chất lượng ngữ nghĩa thô:** Âm thanh hội thoại gốc (Raw audio 1–2 phút) được đối soát qua mô hình ASR để tính điểm tương đồng ngữ nghĩa (**ASR Model Cosine Similarity**) so với văn bản kịch bản:
   * **Độ tương đồng cao (High):** Chuyển sang bước tính toán chất lượng tín hiệu qua mô hình **DNSMOS**:
     * *Chất lượng cao (High quality):* Đi qua khâu lọc sạch âm (Audio Cleaning) để tạo tập chuẩn vàng (**Gold audio**), sau đó phối trộn nhiễu giả lập (**Synthetic noise**) phục vụ huấn luyện.
     * *Chất lượng thấp (Low quality):* Bổ sung trực tiếp vào tập dữ liệu huấn luyện (**Training audio**).
   * **Độ tương đồng thấp (Low) / Âm thanh từ Mạng xã hội (Social Media):** Được phân loại vào nhóm âm thanh chưa đồng bộ (Unrelated audio).
2. **Kỹ thuật Voice Cloning & Tái tạo âm thanh:**  
   Sử dụng kịch bản hội thoại kết hợp các công cụ TTS giọng đọc tự nhiên (**VieNeu-TTS / ElevenLabs**) để nhân bản giọng nói (**Cloned audio**), sau đó đưa qua module **Synthetic noise** nhằm sinh tập dữ liệu huấn luyện đa dạng môi trường.

---

## 📁 2. Cấu trúc Thư mục Dự án

```
Call-Center-E-commerce-Telesale/
├── assets/
│   └── dataset_generate.png           # Sơ đồ kiến trúc pipeline sinh dataset speech audio
├── data/
│   ├── README.md                      # Thông tin nguồn gốc dữ liệu (viet_bud500)
│   └── test/
│       ├── test_asr_performance.parquet  # Tập dữ liệu kiểm thử chuẩn (từ test Bud500)
├── models/                            # Thư mục lưu trữ weights các mô hình (tự động tải về)
│   ├── parakeet-ctc-0.6b-Vietnamese/  # Checkpoint FastConformer-CTC (.nemo)
│   ├── whisper-large-v3-turbo/        # Weights Whisper Turbo (.safetensors)
│   └── PhoWhisper-large/              # Weights PhoWhisper Large (.bin)
├── results/                           # Toàn bộ kết quả thực nghiệm và báo cáo đối sánh
│   ├── asr_model_comparison_metrics.csv # Bảng tổng hợp các chỉ số định lượng
│   ├── asr_predictions_detailed.csv   # Kết quả dự đoán chi tiết từng câu cùng điểm số
│   └── REPORT_ASR_BENCHMARK.md        # Báo cáo kỹ thuật đối sánh thích ứng (adaptive)
├── src/
│   ├── download_models.py             # Script tải 3 mô hình từ Hugging Face
│   ├── explore_dataset.py             # Script kiểm tra cấu trúc dữ liệu parquet
│   ├── evaluate_asr.py                # Pipeline đánh giá ASR đa mô hình (Incremental Auto-save)
│   └── generate_report.py             # Script tự động sinh REPORT_ASR_BENCHMARK.md từ CSV
├── requirements.txt                   # Danh mục thư viện phụ thuộc
└── README.md                          # Tài liệu hướng dẫn vận hành & reproduce
```

---

## 🚀 3. Hướng dẫn Tái Hiện Thực Nghiệm (Step-by-Step Reproduction)

> **Lưu ý:** Các câu lệnh dưới đây thực hiện từ thư mục gốc của repository (`Call-Center-E-commerce-Telesale`).

### Bước 1: Thiết lập môi trường Python & Cài đặt thư viện

1. **Khởi tạo Virtual Environment (Python 3.10 – 3.12):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Cài đặt PyTorch hỗ trợ GPU CUDA 12.4:**
   ```powershell
   pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
   ```

3. **Cài đặt các gói phụ thuộc từ `requirements.txt`:**
   ```powershell
   pip install -r requirements.txt
   ```

---

### Bước 2: Tải các Checkpoints Mô hình từ Hugging Face

Thực thi script để tải và kiểm tra toàn bộ weights về thư mục `models/`:
```powershell
python src\download_models.py
```
* `nvidia/parakeet-ctc-0.6b-Vietnamese` -> `models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo` (~2.44 GB).
* `openai/whisper-large-v3-turbo` -> `models/whisper-large-v3-turbo/` (~1.62 GB).
* `vinai/PhoWhisper-large` -> `models/PhoWhisper-large/` (~6.17 GB).
* *(Mô hình BamiBERT dùng đo ngữ nghĩa sẽ được Hugging Face tự động cache khi chạy lần đầu).*

---

### Bước 3: Chạy Đánh giá Thực nghiệm (`evaluate_asr.py`)

Pipeline hỗ trợ cơ chế **Incremental Auto-save**: Sau khi mỗi mô hình suy luận xong, kết quả sẽ được ghi đè ngay vào các file CSV và cập nhật Markdown, kèm checkpoint lưu mỗi 100 mẫu để chống mất mát dữ liệu nếu bị ngắt giữa chừng.

#### 1. Chạy Thử nghiệm Nhanh (Smoke Test - 200 mẫu):
```powershell
python src\evaluate_asr.py --samples 200
```

#### 2. Chạy Toàn Bộ Tập Dữ Liệu (Full Dataset - 7.500 mẫu):
```powershell
python src\evaluate_asr.py --samples -1
```

#### 3. Chạy kèm Ghi Log ra Màn hình và File đồng thời:
```powershell
python src\evaluate_asr.py --samples -1 2>&1 | Tee-Object -FilePath "results\benchmark_run.log"
```

#### 4. Tùy chọn Chạy Riêng Lẻ Từng Mô hình (Tham số `--models`):
* **Chỉ chạy Parakeet-CTC 0.6B:**
  ```powershell
  python src\evaluate_asr.py --samples -1 --models parakeet
  ```
* **Chỉ chạy Whisper Large v3 Turbo:**
  ```powershell
  python src\evaluate_asr.py --samples -1 --models whisper-turbo
  ```
* **Chỉ chạy PhoWhisper Large:**
  ```powershell
  python src\evaluate_asr.py --samples -1 --models phowhisper
  ```

---

### Bước 4: Tự động Sinh Báo cáo Đối So sánh (`generate_report.py`)

* Script `evaluate_asr.py` sẽ **tự động gọi** `generate_report.py` mỗi khi một mô hình chạy xong.
* Nếu bạn muốn sinh lại file báo cáo Markdown từ các file `.csv` có sẵn mà **không cần chạy lại mô hình**:
  ```powershell
  python src\generate_report.py
  ```
* Báo cáo đầu ra tại `results/REPORT_ASR_BENCHMARK.md` được sinh **hoàn toàn thích ứng (adaptive 100%)** từ bảng số liệu thực nghiệm, tự động tìm mô hình dẫn đầu và trích xuất các mẫu đối chiếu thực tế không qua suy đoán chủ quan.

---
### NGUỒN CÁC DỮ LIỆU

- **Đường dẫn**: `test\test_asr_performance.parquet`
- **Mô tả**: Dữ liệu test lấy từ Dataset Bud500
- **Nguồn**: [linhtran92/viet_bud500](https://huggingface.co/datasets/linhtran92/viet_bud500)