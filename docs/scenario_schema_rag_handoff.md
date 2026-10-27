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

Dùng **PostgreSQL + pgvector** để tìm chính sách, FAQ và thông số liên quan đến câu hỏi. Dữ liệu hiện có **14 tài liệu, 99 mục và 60 câu hỏi có nhãn** để đánh giá. Hiện đã có cấu trúc giao tiếp; phần lưu và truy xuất tài liệu chưa triển khai.

Memory cung cấp lịch sử và nhu cầu của đúng khách; RAG cung cấp quy định/thông số để tư vấn; công cụ nghiệp vụ cung cấp giá, tồn kho và trạng thái đơn hiện tại. Một lượt trả lời có thể cần kết hợp cả ba nguồn.

### Chuẩn bị kho tài liệu

| Thành phần | Cách thực hiện |
|---|---|
| Đoạn tài liệu | Giữ ranh giới theo mã mục BTC như `DT-03`, `FAQ-03`; giữ bảng, đơn vị và cảnh báo đầu tài liệu. Không đưa câu hỏi/đáp án kiểm thử vào kho |
| Thông tin đi kèm | Lưu mã mục, đường dẫn nguồn, phiên bản, nhóm chính sách, điều kiện áp dụng theo ngày đơn và quyền công bố. Giữ bản cũ để tra đơn cũ |
| Vector | Dùng model embedding chuyển nội dung thành dãy số biểu diễn ý nghĩa, lưu trong PostgreSQL qua pgvector. Corpus và câu hỏi phải dùng cùng model/cấu hình; chọn model sau khi thử chất lượng và tốc độ |

### Dữ liệu trao đổi giữa các phần

| Bên thực hiện | Dữ liệu cung cấp / sử dụng |
|---|---|
| Vinh - NLP/dữ liệu | Câu hỏi đã chuẩn hóa và che thông tin cá nhân; SKU, ngày hoặc yêu cầu nhận ra từ lời khách, có nguồn và giữ trạng thái chưa chắc chắn. Trong kịch bản, gán nhãn mục chính sách mong đợi tại `evaluation.rag_checks` để chấm riêng |
| Phụng - harness/agent | Tạo yêu cầu RAG: `request_id`, `query_redacted`, `call_date`; thêm `sku_refs`, `order_created_on`, `received_on` khi có nguồn hợp lệ. Ngày gọi lấy từ metadata, dữ liệu đơn có thể lấy từ tool; không lấy từ đáp án kiểm thử |
| Minh Anh - RAG | Nhận yêu cầu, tìm/lọc bằng chứng, trả `decision`, `reason`, `safe_evidence` kèm mã mục/nguồn/phiên bản và `required_tools` nếu cần xác minh thêm |

Các ngày/SKU là ngữ cảnh tra cứu, không bắt buộc trở thành fact trong profile. 

### Xử lý một câu hỏi

1. **Xác định thông tin cần tra:** Phụng gửi câu hỏi và ngữ cảnh đang biết. Nếu câu hỏi phụ thuộc ngày đơn nhưng chưa có ngày, RAG trả yêu cầu làm rõ để agent tra đơn hoặc hỏi khách.
2. **Tìm và chọn bằng chứng:** tạo vector câu hỏi bằng cùng model với tài liệu, tìm các mục gần nghĩa, đối chiếu điều kiện hiệu lực và chọn 3–5 mục phù hợp. Nếu cần nhiều nguồn, lấy thêm mục liên quan như chính sách đổi trả và nhật ký thay đổi; không mặc định bản mới nhất luôn đúng cho mọi đơn.
3. **Lọc trước khi đưa cho model:** loại giá nhập, nhà cung cấp, giá sàn; ghi chú hàng về chỉ xuất phần ngày dự kiến được phép. RAG trả nội dung đã lọc cùng nguồn, trạng thái xử lý và công cụ cần gọi thêm; không chuyển nguyên tài liệu nội bộ vào prompt.
4. **Agent phản hồi và thực hiện:** Phụng dùng kết quả RAG theo bảng dưới. Nếu cần giá/tồn kho/trạng thái đơn, gọi tool rồi đối chiếu kết quả trước khi cam kết. Chỉ ghi nghiệp vụ thành công về Memory khi tool xác nhận thành công.

| `decision` từ RAG | Hành vi của agent |
|---|---|
| `answerable` — có bằng chứng phù hợp | Trả lời trong phạm vi bằng chứng; vẫn gọi các `required_tools` nếu cần số liệu nghiệp vụ |
| `needs_clarification` — thiếu dữ kiện quyết định | Tra nguồn hợp lệ hoặc hỏi đúng thông tin còn thiếu, rồi gửi yêu cầu RAG mới |
| `abstain` — không có thông tin hoặc không được công bố | Nói rõ chưa có thông tin/không thể cung cấp, không suy đoán |
| `handoff_required` — cần người phụ trách | Thực hiện quy trình chuyển người kèm thông tin bàn giao |

**Ví dụ xuyên suốt:** khách nói “Đơn tạo 28/09, nhận 29/09; hôm nay 09/10 tôi còn được yêu cầu trả hàng không?”

- NLP giữ đúng các ngày từ câu nói; Phụng tạo request với `call_date=2026-10-09`, `order_created_on=2026-09-28`, `received_on=2026-09-29`.
- RAG lấy `CL-01` và `DT-OLD-01`: đơn trước 01/10 áp dụng bản cũ 14 ngày từ ngày nhận; không áp bản mới 7 ngày chỉ vì đang gọi trong tháng 10.
- Agent giải thích đơn đang trong mốc thời gian của chính sách cũ và cần kiểm tra điều kiện sản phẩm trước khi xử lý trả hàng. Việc đọc được chính sách chưa có nghĩa yêu cầu trả hàng đã được tạo thành công.

### Thứ tự triển khai và đánh giá

Chuẩn hóa tài liệu/metadata → tạo bản tìm theo từ khóa làm mốc so sánh → chọn model và thử tìm theo ngữ nghĩa bằng pgvector → đánh giá trên 60 câu hỏi → nối với agent. Chỉ thử kết hợp hai cách tìm nếu kết quả cho thấy cần cải thiện.

Đo **Recall@3/@5** để kiểm tra có tìm được mục đúng; với câu cần nhiều nguồn, kiểm tra lấy đủ các mục. Đánh giá thêm câu trả lời đúng phiên bản, từ chối đúng khi thiếu thông tin/nội bộ và thời gian xử lý thực. Tìm đúng đoạn chưa chứng minh câu trả lời đã đúng.

Lần tích hợp đầu tập trung bốn nhóm: chính sách thông thường, đơn áp dụng bản cũ, câu ngoài tài liệu và yêu cầu thông tin nội bộ. Lưu cả bằng chứng RAG trả về lẫn câu trả lời/hành động thực tế của agent để phân biệt lỗi tìm tài liệu với lỗi sử dụng kết quả.

Phụng nối RAG riêng với Memory. Full và baseline cùng dùng kho chính sách/công cụ, chỉ khác lịch sử Memory xuyên phiên để so sánh công bằng.

## 4. Công việc tiếp nối

| Phụ trách | Công việc |
|---|---|
| Vinh | Viết và kiểm tra mẫu theo schema trước khi sinh full; bổ sung ngày/kênh/định danh, nhãn liên phiên, chia tập và QC audio cuối; xuất dữ liệu từ extractor |
| Minh Anh | Review mẫu; nối các trường mở rộng vào Memory; triển khai và đánh giá RAG trên PostgreSQL + pgvector |
| Phụng | Nhận đầu vào hội thoại, gọi Memory/RAG/công cụ; nối agent API, kiểm soát phản hồi và xuất trace đánh giá |
