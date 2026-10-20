# BÁO CÁO ĐÁNH GIÁ VÀ SO SÁNH HIỆU QUẢ CÁC MÔ HÌNH NHẬN DIỆN GIỌNG NÓI TIẾNG VIỆT (ASR)

**Tác giả:** AI Speech Engineer  
**Ngày thực hiện:** 2026-10-20 11:43:44  
**Tập dữ liệu kiểm thử:** `test_asr_performance.parquet` (7,500 mẫu kiểm thử, tổng thời lượng audio: 5h 20m 4.7s (5.33 giờ), trung bình 2.56s/mẫu)  
**Phần cứng kiểm thử:** NVIDIA GeForce RTX 3070 Laptop GPU / CUDA 12.4  

---

## 1. TỔNG QUAN VÀ BẢNG KẾT QUẢ ĐỐI ĐẦU (EXECUTIVE LEADERBOARD)

Báo cáo được trích xuất và tổng hợp hoàn toàn thích ứng (adaptive) từ dữ liệu đo lường thực tế tại `asr_model_comparison_metrics.csv`.

### Bảng kết quả định lượng tổng hợp:

| Chỉ số / Metric | NVIDIA Parakeet-CTC 0.6B (Vietnamese) | OpenAI Whisper Large v3 Turbo | VinAI PhoWhisper Large | Tiêu chuẩn |
| :--- | :---: | :---: | :---: | :---: |
| **Kiến trúc (Architecture)** | FastConformer-CTC | Encoder-Decoder Transformer (Seq2Seq) | Encoder-Decoder Transformer (Seq2Seq) | - |
| **Số tham số (Parameters)** | 600M | 809M | 1550M | Triệu tham số |
| **Normalized WER ↓** | **7.94%** | 44.15% | 10.06% | Càng thấp càng tốt |
| **Normalized CER ↓** | **4.77%** | 36.28% | 8.19% | Càng thấp càng tốt |
| **Raw WER ↓** | 31.74% | 58.14% | **19.35%** | Gồm dấu câu & viết hoa |
| **Raw CER ↓** | 10.77% | 40.33% | **10.64%** | Gồm dấu câu & viết hoa |
| **BamiBERT Cosine Sim ↑** | 0.9076 | 0.8525 | **0.9373** | Ngữ nghĩa [-1..1] |
| **Exact Match Rate ↑** | 51.65% | 42.0% | **54.0%** | Khớp chính xác 100% |
| **Thời gian suy luận** | 133.05s | **49.76s** | 101.81s | Giây |
| **Real-Time Factor (RTF) ↓** | **0.0069** | 0.0962 | 0.1969 | < 1.0 là nhanh hơn thực tế |
| **Tốc độ so với thực tế** | **144.3x** | 10.4x | 5.1x | Lần |
| **Độ trễ trung bình / mẫu** | **17.7 ms** | 248.8 ms | 509.1 ms | Miligiây |

### Điểm nhấn số liệu thực nghiệm:
* **Tốc độ nhanh nhất:** `NVIDIA Parakeet-CTC 0.6B (Vietnamese)` đạt RTF = **0.0069** (nhanh gấp **144.3x** thời gian thực, độ trễ **17.7 ms/mẫu**).
* **Độ chính xác từ vựng cao nhất (Normalized WER):** `NVIDIA Parakeet-CTC 0.6B (Vietnamese)` đạt WER = **7.94%** (CER = **4.77%**).
* **Độ tương đồng ngữ nghĩa cao nhất (BamiBERT):** `VinAI PhoWhisper Large` đạt điểm Cosine Similarity = **0.9373**.
* **Bảo toàn dấu câu và viết hoa tự nhiên (Raw WER):** `VinAI PhoWhisper Large` đạt Raw WER = **19.35%**.

---

## 2. PHÂN TÍCH TƯƠNG QUAN CHỈ SỐ KỸ THUẬT DỰA TRÊN DỮ LIỆU

* **Tương quan giữa Normalized WER và Raw WER:**
  * Raw WER luôn cao hơn Normalized WER do phản ánh thêm lỗi về dấu câu và định dạng viết hoa. Mô hình có Raw WER thấp nhất là `VinAI PhoWhisper Large` (19.35%), phản ánh khả năng tái tạo văn bản tự nhiên sẵn sàng cho con người đọc mà không cần bước phục hồi dấu câu.
* **Tương quan giữa BamiBERT Cosine Similarity và WER:**
  * Chỉ số BamiBERT đo lường độ tương đồng ngữ nghĩa trên không gian embedding. Mô hình dẫn đầu về ngữ nghĩa là `VinAI PhoWhisper Large` (0.9373).
* **Tương quan giữa Real-Time Factor (RTF) và Độ trễ:**
  * Mô hình có RTF thấp nhất là `NVIDIA Parakeet-CTC 0.6B (Vietnamese)` với RTF **0.0069**, xử lý nhanh hơn thực tế **144.3 lần**.

---

## 3. MẪU ĐỐI SOÁNH THỰC TẾ TRÍCH XUẤT TỪ DỮ LIỆU (CASE STUDIES)

Các mẫu dưới đây được truy vấn tự động từ tập kết quả dự đoán chi tiết:

#### Mẫu có độ chính xác tuyệt đối trên các mô hình (WER = 0%) (Mẫu #0 - Thời lượng: 3.00s)
* **Reference (Ground Truth):** `tôi thì tôi nghĩ rằng là hầu hết tất cả`
* **Parakeet Ctc 0.6B:** `Tôi thì tôi nghĩ rằng là hầu hết tất cả.` *(WER: 0.0%, Cosine Sim: 0.9432)*

#### Mẫu đối chiếu thực tế bổ sung (Mẫu #2 - Thời lượng: 2.06s)
* **Reference (Ground Truth):** `sơn đang làm ở việt nam`
* **Parakeet Ctc 0.6B:** `Phơm đang làm ở Việt Nam.` *(WER: 16.67%, Cosine Sim: 0.8188)*

---

## 4. KẾT LUẬN & ĐỀ XUẤT TRIỂN KHAI DỰA TRÊN DỮ LIỆU THỰC ĐO

1. **Ứng dụng Real-time Voice Agent (ưu tiên độ trễ & throughput):**
   * **Khuyến nghị:** `NVIDIA Parakeet-CTC 0.6B (Vietnamese)`
   * **Căn cứ số liệu:** RTF đạt **0.0069** (144.3x real-time), độ trễ **17.7 ms/mẫu**, Normalized WER **7.94%**.

2. **Ứng dụng Ghi âm & Phân tích Sau cuộc gọi (Post-Call Analytics / Lưu trữ CRM):**
   * **Khuyến nghị:** `VinAI PhoWhisper Large`
   * **Căn cứ số liệu:** BamiBERT Cosine Sim đạt **0.9373**, Raw WER đạt **19.35%** (tự động giữ dấu câu và viết hoa).

---

### Dữ liệu nguồn thực nghiệm:
* 📊 **File chỉ số tổng hợp:** [`asr_model_comparison_metrics.csv`](file:///C:/Users/VINH/OneDrive - VNU-HCMUS/Attachments/Desktop/sudo code/asr_preprocess/results/asr_model_comparison_metrics.csv)
* 📝 **File dự đoán chi tiết:** [`asr_predictions_detailed.csv`](file:///C:/Users/VINH/OneDrive - VNU-HCMUS/Attachments/Desktop/sudo code/asr_preprocess/results/asr_predictions_detailed.csv)
