Để tạo dữ liệu âm thanh tổng hợp (**Synthetic Speech Data**) có độ chân thực cao và tiệm cận nhất với dữ liệu thực tế ngoài đời thực (**in-the-wild speech**), các tài liệu nghiên cứu đề xuất một quy trình kết hợp toàn diện từ cấp độ văn bản, mô hình hóa giọng nói cho đến mô phỏng nhiễu môi trường.

---

### 1. Mô phỏng Nhiễu Môi trường & Điều kiện Kênh truyền (Acoustic Simulation & Noise Injection)
Âm thanh ngoài đời thực hiếm khi ở trong trạng thái sạch tuyệt đối (clean audio). Để giả lập điều kiện thực tế:
* **Tách và trộn lại nhiễu nền thực tế (Speech/Noise Separation & Re-injection):** Thay vì chỉ cộng nhiễu trắng (white noise) nhân tạo, quy trình sử dụng các nhiễu nền thực tế (`data\background_noise`) từ các bản ghi gốc, sau đó trộn lại vào file lời thoại vừa tổng hợp.
* **Mô phỏng đáp ứng kênh radio/thiết bị (Band-pass Filtering & Resampling):** Thực hiện hạ tần số lấy mẫu (downsampling) xuống 8kHz rồi nâng lên (upsampling) 16kHz, kết hợp với bộ lọc thông cao (High-pass filter với ngưỡng cắt 200 Hz) để tái tạo đặc tính băng thông hẹp của loa điện thoại hoặc kênh đài vô tuyến.
* **Thêm hiệu ứng vang (Reverb) & suy hao:** Giúp mô phỏng lại phản xạ âm thanh trong các không gian thực tế như phòng họp, xe hơi hay ngoài đường.

---

### 2. Đa dạng hóa Giọng nói & Khẩu âm Vùng miền (Speaker & Accent Diversity)
Dữ liệu *in-the-wild* có sự đa dạng rất lớn về người nói và ngữ điệu:
* **Kết hợp Generative TTS với Zero-Shot Voice Cloning:** Sử dụng mô hình tổng hợp tiếng nói (như VieNeu-TTS và `hynt/ZipVoice-Vietnamese-2500h`) để tạo ra các chất giọng đặc trưng (unique voices), sau đó kết hợp với mô hình Voice Cloning để duy trì chất giọng nhất quán của từng nhân vật xuyên suốt cuộc hội thoại.
* **Chuyển đổi Khẩu âm L1-to-L2 (Accent Conversion):** Để mô phỏng giọng nói của người nói tiếng mẹ đẻ (L1) hoặc có khẩu âm vùng miền/tiếng nước ngoài (L2), quy trình trích xuất các token discrete `utter-project/mHuBERT-147` từ âm thanh chuẩn, sau đó dùng mô hình chuyển đổi token kết hợp với Accent Encoder để điều khiển khẩu âm mục tiêu. Việc tăng cường đa dạng khẩu âm giúp mô hình ASR chống chịu tốt hơn với tiếng nói thực tế.
* **Mô phỏng tốc độ nói chuyện:** Mô phỏng tốc độ nói chuyện của người Việt (120 - 150 từ/phút) ngẫu nhiên giữa các hội thoại nhằm giúp tăng tính tự nhiên của bản ghi.
---

### 3. Tối ưu độ Tự nhiên của Lời thoại & Ngữ điệu (Prosody & Paralinguistic Naturalness)
* **Xử lý Trộn ngôn ngữ (Code-Mixing / Loanwords):** Trong thực tế, người nói hay chèn các từ tiếng Anh hoặc từ mượn. Việc tích hợp lớp nhận diện ngôn ngữ (Language Recognizer & Chunking) cùng mô hình G2P (Grapheme-to-Phoneme) đa ngôn ngữ giúp mô hình TTS đọc đúng ngữ âm từng đoạn từ mượn mà không bị gượng hay ngọng.
* **Mô phỏng nhịp điệu giao tiếp tự nhiên:** Tự động chèn các khoảng lặng ngắt nghỉ (variable silence intervals) với độ dài linh hoạt giữa các lượt nói, điều chỉnh tốc độ nói (speech rate), từ đệm và sự thay đổi cảm xúc (emotional progression) theo diễn biến kịch bản.

---

### 4. Hậu xử lý & Lọc Chất lượng Dữ liệu Tự động (Quality Control & Filtering)
* **Lọc bỏ ảo giác (Hallucination Filtering) bằng ASR:** Cho mô hình ASR `models\parakeet-ctc-0.6b-Vietnamese` nhận dạng lại âm thanh vừa sinh ra. Lọc bỏ toàn bộ các mẫu có Tỷ lệ Lỗi Từ (WER) > 50% so với kịch bản gốc để đảm bảo chất lượng âm thanh không bị méo tiếng hoặc mất từ.
* **Đánh giá chỉ số Acoustic:** Kiểm tra chỉ số Tỷ lệ Tín hiệu trên Nhiễu (SNR) và UTMOS để đảm bảo cân bằng giữa độ rõ lời và mức độ nhiễu thực tế mong muốn.