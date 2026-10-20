# HỆ THỐNG ĐÁNH GIÁ & TIỀN XỬ LÝ NHẬN DIỆN GIỌNG NÓI TIẾNG VIỆT (VIETNAMESE ASR BENCHMARK SUITE)

Hệ thống đánh giá độc lập, toàn diện và so sánh đối đầu trực tiếp giữa 3 mô hình Nhận dạng tiếng nói (Automatic Speech Recognition - ASR) tiêu biểu cho tiếng Việt hiện nay:
1. **NVIDIA Parakeet-CTC 0.6B (Vietnamese)** (`nvidia/parakeet-ctc-0.6b-Vietnamese`) - Kiến trúc FastConformer-CTC.
2. **OpenAI Whisper Large v3 Turbo** (`openai/whisper-large-v3-turbo`) - Kiến trúc Encoder-Decoder Transformer Seq2Seq (tối ưu hóa 4 decoder layers).
3. **VinAI PhoWhisper Large** (`vinai/PhoWhisper-large`) - Mô hình Whisper kích thước lớn chuyên sâu cho ngữ cảnh & phương ngữ tiếng Việt.

Tập kiểm thử được trích xuất và hợp nhất từ bộ dữ liệu **viet_bud500** (`test_asr_performance.parquet`), bao gồm **7.500 mẫu âm thanh** (~5.34 giờ hội thoại tự nhiên).

---

## 📁 Cấu trúc Thư mục Dự án

```
asr_preprocess/
├── data/
│   ├── README.md                      # Nguồn gốc dữ liệu (viet_bud500)
│   └── test/
│       ├── test_asr_performance.parquet  # Toàn bộ 7.500 mẫu kiểm thử chuẩn (~607.8 MB)
│       └── test-00001-of-00002-...parquet # Shard dữ liệu gốc trước khi hợp nhất
├── models/                            # Thư mục lưu trữ weights các mô hình (được tự động tải về)
│   ├── parakeet-ctc-0.6b-Vietnamese/  # Model .nemo (~2.44 GB)
│   ├── whisper-large-v3-turbo/        # Model .safetensors (~1.62 GB)
│   └── PhoWhisper-large/              # Model .bin (~6.17 GB)
├── results/                           # Kết quả đánh giá và báo cáo Markdown
│   ├── asr_model_comparison_metrics.csv # Bảng tổng hợp các chỉ số định lượng
│   ├── asr_predictions_detailed.csv   # Kết quả dự đoán chi tiết từng câu cùng điểm số
│   └── REPORT_ASR_BENCHMARK.md        # Báo cáo kỹ thuật đối sánh chi tiết
├── src/
│   ├── download_models.py             # Script tải các mô hình từ Hugging Face
│   ├── explore_dataset.py             # Script khám phá cấu trúc file parquet
│   ├── test_pipeline.py               # Script kiểm tra sanity-check nhanh pipeline
│   ├── evaluate_asr.py                # Pipeline đánh giá ASR toàn diện (hỗ trợ GPU & Batch)
│   └── generate_report.py             # Script tự động sinh REPORT_ASR_BENCHMARK.md
├── requirements.txt                   # Danh sách thư viện phụ thuộc
└── README.md                          # Hướng dẫn cài đặt & vận hành hệ thống
```

---

## ⚙️ 1. Hướng dẫn Cài đặt Môi trường (Installation & Setup)

Hệ thống được kiểm thử hoàn hảo trên môi trường **Windows 11 / Windows 10**, **Python 3.10 - 3.12**, và card đồ họa **NVIDIA GPU (CUDA 12.4)**.

### Bước 1: Khởi tạo và kích hoạt Virtual Environment
Mở terminal PowerShell tại thư mục gốc của repository:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Bước 2: Cài đặt PyTorch với hỗ trợ CUDA 12.4
Để tận dụng tối đa GPU khi suy luận, cài đặt PyTorch phiên bản hỗ trợ CUDA:
```powershell
pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
```

### Bước 3: Cài đặt các thư viện phụ thuộc từ `requirements.txt`
```powershell
pip install -r asr_preprocess/requirements.txt
```

---

## 🚀 2. Quy trình Thực thi Hệ thống (Execution Workflow)

### Bước 1: Tải các mô hình ASR về máy
Chạy script để tự động tải các checkpoint mô hình về thư mục `asr_preprocess/models/`:
```powershell
.\.venv\Scripts\python.exe asr_preprocess\src\download_models.py
```
* **NVIDIA Parakeet-CTC 0.6B:** Tải file checkpoint `.nemo` (~2.44 GB).
* **Whisper Large v3 Turbo:** Tải weights `model.safetensors` (~1.62 GB).
* **PhoWhisper Large:** Tải weights `pytorch_model.bin` (~6.17 GB).
* Mô hình đánh giá ngữ nghĩa **Qualcomm BamiBERT** sẽ được tự động cache qua Hugging Face khi chạy đánh giá lần đầu.

---

### Bước 2: Chạy Benchmark Đánh giá Mô hình (`evaluate_asr.py`)

Hệ thống hỗ trợ 2 chế độ đánh giá linh hoạt thông qua tham số `--samples`:

#### Chế độ A: Chạy Thử nghiệm Nhanh (Smoke Test - 200 mẫu)
Phù hợp để kiểm tra pipeline, kiểm tra tương thích phần cứng và lấy mẫu đối chiếu nhanh trong khoảng ~2.5 phút:
```powershell
.\.venv\Scripts\python.exe asr_preprocess\src\evaluate_asr.py --samples 200
```

#### Chế độ B: Chạy Đánh giá Trên Toàn Bộ Tập Dữ Liệu (Full Dataset - 7.500 mẫu)
Chạy trên toàn bộ 7.500 mẫu dữ liệu kiểm thử (~5.34 giờ audio):
```powershell
.\.venv\Scripts\python.exe asr_preprocess\src\evaluate_asr.py --samples -1
```

> [!TIP]
> **Khuyến nghị lưu Log chạy nền:**  
> Vì toàn bộ 7.500 mẫu cần khoảng **1.5 – 2.0 giờ** trên GPU RTX 3070 8GB VRAM, bạn nên sử dụng lệnh sau để vừa theo dõi trên màn hình vừa ghi lại toàn bộ log vào file:
> ```powershell
> .\.venv\Scripts\python.exe asr_preprocess\src\evaluate_asr.py --samples -1 | Tee-Object -FilePath "asr_preprocess\results\benchmark_full_run.log"
> ```

---

### Bước 3: Tự động Sinh Báo cáo Benchmark (`generate_report.py`)

Khi script `evaluate_asr.py` chạy xong, nó sẽ **tự động gọi** `generate_report.py` để cập nhật báo cáo `REPORT_ASR_BENCHMARK.md`.

Ngoài ra, nếu bạn muốn tinh chỉnh giao diện báo cáo hoặc sinh lại báo cáo từ kết quả CSV đã có mà **không cần chạy lại inference**, chỉ cần thực thi:
```powershell
.\.venv\Scripts\python.exe asr_preprocess\src\generate_report.py
```

Báo cáo được sinh tự động với các tính năng thông minh:
* **Phần 1 (Executive Leaderboard):** Tự động thống kê số mẫu, thời lượng audio, bảng so sánh và **tự động in đậm (bold)** các giá trị tốt nhất trong từng chỉ số.
* **Phần 3 (Case Studies):** Thuật toán tự động phân loại và chọn lọc 3 nhóm ca kiểm thử điển hình (Đồng thuận hoàn hảo 100%, Ảo giác nuốt từ của Whisper, Bảo toàn ngữ nghĩa qua BamiBERT).
* **Phần 4 (Khuyến nghị Kiến trúc):** Tự động tổng hợp đề xuất triển khai Voice Bot thời gian thực và Hệ thống ghi chú sau cuộc gọi.

---

## 📊 3. Hệ thống Chỉ số Đo lường (Evaluation Metrics)

Hệ thống đánh giá trên 6 nhóm chỉ số kỹ thuật toàn diện:

| Chỉ số / Metric | Ý nghĩa kỹ thuật | Cách đo lường / Công thức |
| :--- | :--- | :--- |
| **Normalized WER (Word Error Rate)** | Tỷ lệ lỗi nhận diện từ cốt lõi | Chuẩn hóa Unicode NFC, chữ thường, bỏ dấu câu; tính khoảng cách Levenshtein mức từ. |
| **Normalized CER (Character Error Rate)** | Tỷ lệ lỗi nhận diện ký tự | Đo lường độ sai lệch mức ký tự sau khi chuẩn hóa. |
| **Raw WER & Raw CER** | Đo lường dấu câu & viết hoa tự nhiên | Giữ nguyên dấu câu, chữ hoa; phản ánh độ tự nhiên của văn bản đầu ra. |
| **BamiBERT Cosine Similarity** | Độ tương đồng ngữ nghĩa tiếng Việt | Trích xuất embedding từ `Qualcomm-AI-Research/BamiBERT`, tính Cosine Sim [-1..1] giữa Reference và Hypothesis. |
| **Exact Match Rate (%)** | Tỷ lệ câu chuẩn xác 100% | Tỷ lệ phần trăm câu dự đoán trùng khớp hoàn toàn với câu tham chiếu. |
| **Real-Time Factor (RTF) & Latency** | Tốc độ suy luận & Độ trễ | $\text{RTF} = \frac{T_{\text{inference}}}{T_{\text{audio}}}$. $\text{Speedup} = \frac{1}{\text{RTF}}$. $\text{RTF} < 1.0$ là nhanh hơn thời gian thực. |

---

## 🏆 4. Bảng Kết quả Thực nghiệm Tóm tắt (Benchmark Preview)

*(Dữ liệu mẫu từ cuộc kiểm định trên GPU RTX 3070 8GB VRAM)*

| Chỉ số / Metric | NVIDIA Parakeet-CTC 0.6B | OpenAI Whisper Large v3 Turbo | VinAI PhoWhisper Large | Đơn vị / Tiêu chuẩn |
| :--- | :---: | :---: | :---: | :---: |
| **Kiến trúc** | FastConformer-CTC | Encoder-Decoder Seq2Seq | Encoder-Decoder Seq2Seq | - |
| **Số tham số** | 600M | 809M | 1550M | Triệu tham số |
| **Normalized WER ↓** | **8.43%** | 44.15% | 10.06% | Càng thấp càng tốt |
| **Normalized CER ↓** | **4.77%** | 36.28% | 8.19% | Càng thấp càng tốt |
| **Raw WER ↓** | 32.12% | 58.14% | **19.35%** | Giữ nguyên dấu câu |
| **BamiBERT Cosine Sim ↑** | 0.9058 | 0.8525 | **0.9373** | Tương đồng ngữ nghĩa |
| **Exact Match Rate ↑** | 53.0% | 42.0% | **54.0%** | Chuẩn xác 100% |
| **Real-Time Factor (RTF) ↓** | **0.0206** | 0.0962 | 0.1969 | < 1.0 là nhanh hơn thực tế |
| **Tốc độ so với thực tế (Speedup)** | **48.6x** | 10.4x | 5.1x | Lần |
| **Độ trễ trung bình / mẫu** | **53.2 ms** | 248.8 ms | 509.1 ms | Miligiây / mẫu |

---

## 🛠️ 5. Các Giải pháp Kỹ thuật Đã Xử lý (Engineering Highlights)

1. **Khắc phục lỗi Windows Safetensors Memory Mapping (`os error 1455 - paging file too small`):**  
   Khi nạp model Whisper dung lượng lớn trên Windows, `safetensors` memory-mapping có thể gây tràn paging file. Được xử lý triệt để bằng cách thiết lập `low_cpu_mem_usage=False` trong hàm `WhisperForConditionalGeneration.from_pretrained()`.
2. **Khắc phục lỗi Fast Tokenizer của BamiBERT (`TypeError: 'dict' object is not an instance of 'Sequence'`):**  
   Xử lý bằng cách khởi tạo `PreTrainedTokenizerFast(tokenizer_file=...)` trỏ trực tiếp vào snapshot `tokenizer.json` của mô hình và gán `pad_token = "<pad>"`.
3. **Đồng bộ hóa Audio Signal cho NeMo FastConformer:**  
   Toàn bộ mảng sóng âm thanh (raw audio numpy) được ép kiểu nghiêm ngặt về `np.float32` ở tần số lấy mẫu 16 kHz mono trước khi truyền vào `EncDecCTCModelBPE.transcribe()`.
4. **Tối ưu hóa VRAM GPU:**  
   Chạy suy luận theo cơ chế tuần tự: Model A -> Trút bỏ khỏi bộ nhớ (`del model`) -> Dọn dẹp cache CUDA (`torch.cuda.empty_cache()`) -> Chạy Model B. Đảm bảo vận hành mượt mà trên các dòng GPU phổ thông 8GB VRAM mà không bị quá tải bộ nhớ.

---

## 🎯 6. Khuyến nghị Triển khai Thực tế (Deployment Recommendation)

* **Đối với Voice Bot Thời gian thực (Real-time Full-Duplex Agent - TTFA ≤ 2.5s):**  
  **NVIDIA Parakeet-CTC 0.6B** là sự lựa chọn vượt trội nhất nhờ độ trễ cực thấp (~53.2 ms/mẫu, RTF 0.0206 - nhanh gấp 48.6 lần thời gian thực), Normalized WER tốt nhất (8.43%) và kiến trúc CTC hoàn toàn không bị hiện tượng ảo giác lặp từ (*hallucination loop*).
* **Đối với Hệ thống Ghi âm & Phân tích Sau cuộc gọi (Post-Call Analytics & CRM):**  
  **VinAI PhoWhisper Large** là lựa chọn số 1 nhờ khả năng bảo toàn ngữ nghĩa tối đa (BamiBERT Cosine Sim 0.9373) cùng khả năng tự động khôi phục dấu câu và viết hoa tự nhiên (Raw WER 19.35%).
* **Kiến trúc Tối ưu Đề xuất (Hybrid Dual-Engine Architecture):**  
  Sử dụng Parakeet-CTC 0.6B cho luồng giao tiếp thời gian thực của Call Center Voice Bot, và đẩy file ghi âm cuộc gọi sau khi kết thúc vào hàng đợi nền cho PhoWhisper Large phiên âm hoàn chỉnh phục vụ báo cáo và kiểm soát chất lượng (QA).
