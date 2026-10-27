# Schema kịch bản và phương án RAG

Đã có schema, ví dụ và bộ kiểm tra để viết kịch bản, cùng cấu trúc đầu vào/đầu ra RAG để nối agent. 

## 1. Nội dung 

- **Kịch bản:** [schema](../schemas/scenario_authoring.schema.json) và [ví dụ SC-HANDOFF-01](../fixtures/scenario_authoring/SC-HANDOFF-01.json). Bộ ví dụ có 3 kịch bản/6 phiên: đổi ngân sách qua hai kênh, hai người chung SĐT, chính sách cũ/nội bộ/ngoài tài liệu.
- **RAG:** [cấu trúc đầu vào](../schemas/knowledge_request.schema.json) và [đầu ra](../schemas/knowledge_result.schema.json). Các ví dụ trả về hiện được viết tay để kiểm tra cấu trúc, chưa phải kết quả tìm kiếm thực.
- **Kiểm tra:** đã có chương trình kiểm tra file kịch bản và tách đầu vào agent khỏi nhãn đánh giá.

## 2. Các thông tin cần có trong kịch bản

| Nhóm | Trường chính | Nội dung cần thể hiện |
|---|---|---|
| Kịch bản | `scenario_id`, `level`, `persona`, `hard_case`, `category` | Mã, mức M1/M2, kiểu khách/tình huống, ca khó, ngành hàng |
| Nguồn và chia tập | `source`, `split_group`, `split` | Nguồn/phiên bản dữ liệu; giữ các phiên liên quan và cùng khách trong cùng tập |
| Khách hàng | `customer_phone`, `customer_name`, `honorific` | Thông tin khách trong dữ liệu giả lập; không thay kết quả nhận diện khi chạy |
| Mỗi phiên | `dialogue_id`, `call_date`, `channel`, `modality`, `incoming_identity` | Ngày, kênh, thoại hay chữ và SĐT/Zalo/FB đầu vào |
| Người nói và lời thoại | `speaker_profiles`, `turns` | Giọng vùng miền; từng lượt có số thứ tự, người nói A/C và câu nói |
| Thông tin gán nhãn | `annotations.facts` | Ngân sách, diện tích, size, màu, SKU… kèm câu nguồn, nhu cầu/đơn liên quan và mức chắc chắn |
| Yêu cầu bổ sung | `annotations.requirements` | Số lượng, tính năng bắt buộc/loại trừ, hạn giao, giá được nhắc, yêu cầu mua/hủy/đổi và điều kiện |
| Kỳ vọng kiểm thử | `evaluation` | Khách/nhu cầu mong đợi, thông tin phải nhớ/không hỏi lại, điều kiện thành công; nhãn chính sách khi có ca RAG |
| Âm thanh/ASR | `audio`, `input_mode`, `customer_turns_asr` | File và chất lượng âm thanh cuối; bản ASR khớp thứ tự lượt khách nếu sử dụng |

Các quy tắc chính:

- A là lời nhân viên mẫu, C là lời khách. Agent chỉ nhận lượt C và dữ liệu đầu vào hợp lệ; nhãn `evaluation` và lời A mẫu không dùng làm đáp án cho agent.
- Mỗi thông tin gán nhãn phải có câu nguồn và phạm vi nhu cầu/đơn. Không gộp hai khách chung SĐT hoặc ghi đè ngân sách của hai nhu cầu khác nhau.
- Ngày cuộc gọi được ghi rõ; hạn giao theo buổi không tự chuyển thành giờ chính xác. Phân biệt Zalo thoại với Zalo chat.
- Chưa đo chất lượng audio thì để chờ kiểm tra, không điền điểm mặc định. Các phiên liên quan không chia sang các tập khác nhau.

## 3. Phương án RAG

Dùng **PostgreSQL + pgvector**. Dữ liệu gồm **14 tài liệu, 99 mục chính sách và 60 câu hỏi có nhãn**.

Luồng xử lý: **tài liệu → chia theo mã mục → lưu nội dung, vector và thông tin hiệu lực/quyền công bố → tìm đoạn liên quan → agent trả lời dựa trên bằng chứng và kết quả công cụ**.

- Giữ mã mục, bảng và đơn vị của BTC; không đưa đáp án kiểm thử vào kho tìm kiếm.
- Chọn chính sách theo ngày gọi/ngày tạo đơn/ngày nhận hàng; giữ bản cũ để xử lý đơn cũ.
- Không đưa giá nhập, nhà cung cấp hoặc giá sàn vào câu trả lời. Chỉ cung cấp phần được phép, như ngày hàng về dự kiến.
- Giá, khuyến mãi đủ điều kiện, tồn kho và trạng thái đơn lấy từ công cụ nghiệp vụ.
- Thử tìm theo từ khóa trước, bổ sung tìm theo ngữ nghĩa bằng pgvector; đánh giá Recall@3/@5, khả năng từ chối và độ đúng câu trả lời.

**Đầu vào RAG:** câu hỏi đã che thông tin cá nhân, ngày nghiệp vụ, SKU và ngày đơn/nhận hàng nếu đã biết từ nguồn hợp lệ. **Đầu ra:** bằng chứng có nguồn, trạng thái trả lời được/cần hỏi rõ/từ chối/chuyển người và công cụ cần gọi thêm.

Phụng nối RAG riêng với Memory; full và baseline cùng dùng chính sách/công cụ, chỉ khác lịch sử Memory xuyên phiên. Phần còn phải làm gồm chọn model embedding, lưu và lập chỉ mục tài liệu, truy xuất, lọc nội dung được phép, benchmark và nối agent thật.

## 4. Công việc tiếp nối

| Phụ trách | Công việc |
|---|---|
| Vinh | Viết và kiểm tra mẫu theo schema trước khi sinh full; bổ sung ngày/kênh/định danh, nhãn liên phiên, chia tập và QC audio cuối; xuất dữ liệu từ extractor |
| Minh Anh | Review mẫu; nối các trường mở rộng vào Memory; triển khai và đánh giá RAG trên PostgreSQL + pgvector |
| Phụng | Nhận đầu vào hội thoại, gọi Memory/RAG/công cụ; nối agent API, kiểm soát phản hồi và xuất trace đánh giá |
