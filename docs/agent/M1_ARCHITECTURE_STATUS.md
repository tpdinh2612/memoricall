# Trạng thái tích hợp kiến trúc M1 (27/11/2026)

Đối chiếu đề xuất sáu module với code hiện tại. Đây là trạng thái triển khai, không phải kết quả nghiệm thu M1.

## Luồng hiện có

`Streamlit / text, thu âm hoặc tải WAV/MP3 / PCM16 -> FastAPI -> chuẩn hóa MP3 thành WAV 16 kHz nếu cần -> ASR (nếu là audio) -> LangGraph perceive -> retrieve (Memory MCP ở full) -> plan -> act (Catalog/CRM MCP) -> observe -> respond -> remember (Memory MCP ở full) -> PostgreSQL -> FastAPI -> Streamlit`

`/sessions/start` mở `live_calls`, tra danh tính theo số điện thoại trong phạm vi dữ liệu đã nhập, tạo Call Brief và lời chào. Lượt tiếp theo dùng `call_id` đó. `baseline_no_memory` giữ RAG và công cụ nghiệp vụ nhưng không đọc/ghi Memory xuyên cuộc gọi. RAG chính vẫn là `src/rag/` và `policy/`; không dùng nhãn đánh giá hoặc transcript làm corpus chính.

| Thành phần | Đã nối vào đường live | Còn thiếu hoặc cần nghiệm thu |
| --- | --- | --- |
| Perceive | Một Query Processor nhận câu đã lọc PII, ngữ cảnh intent, trả normalize/intent/route; validator ghi đè route nhạy cảm theo trạng thái. | Độ chính xác ITN/route trên audio thật; địa chỉ tự do và các dạng PII khó chưa có bảo đảm đầy đủ. |
| Session Manager | `/sessions/start`, phân giải customer, Call Brief, lời chào; Streamlit hiển thị profile → brief → log. | Brief hiện chỉ gồm tóm tắt, lần liên hệ cuối và bước tiếp theo; chưa có toàn bộ trường ví dụ trong đề xuất. Chưa có live browser/voice acceptance. |
| Context Manager | Chọn 4 lượt gần nhất, 3 episode và 12 fact, cắt bớt theo giới hạn 16.000 ký tự; giữ trạng thái xác nhận đơn. | Chưa đếm token theo tokenizer của provider, chưa có running summary và số liệu mất thông tin. |
| Fallback Manager | Lỗi API/ASR/DB chính được trả theo `AgentError`; lỗi DB không khuyến khích gửi lại khi kết quả chưa rõ. Tool/RAG vẫn có nhánh báo lỗi hoặc abstain. | Chưa có retry có ngân sách, timeout theo từng công cụ, và bộ chính sách fallback thống nhất cho mọi node. |
| Human Handoff | Tool tạo ticket, API liệt kê/nhận/xử lý bằng `STAFF_API_TOKEN` riêng, hàng đợi Streamlit cần `STAFF_UI_PASSWORD`, chặn lượt agent khi nhân viên đã nhận. API trả Handoff Brief theo các trường bắt buộc của schema, giữ giá/SKU không rõ là `null`. | Chưa có SLA/notification; tóm tắt ticket hiện dựa trên lượt gần nhất, cần kiểm chất lượng và luồng nhân viên thật. |
| MCP Integration | FastAPI giữ hai MCP stdio connection trong lifespan; graph dùng Memory MCP để đọc/ghi working state, lịch sử và fact xuyên phiên, dùng Catalog/CRM MCP cho tìm sản phẩm, tồn kho và CRM. Server xác minh `call_id`/số điện thoại/customer ID. `baseline_no_memory` không gọi Memory MCP; `tool_trace` lưu transport/server/tool. | Discovery/ping và test fake thành công; probe read/write với PostgreSQL thật chưa chạy được vì DB cấu hình không kết nối được. Chưa kiểm browser/provider thật. |

Tạo đơn dùng khóa idempotency `call_id:request_id` và unique index trong migration `0008`; Streamlit giữ `request_id` nếu gửi lại cùng input sau lỗi. Caller cũ không gửi `request_id` dùng `call_id:turn_no`, chỉ bảo vệ trường hợp số lượt không đổi. Cùng khóa/cùng dữ liệu trả lại đơn cũ; cùng khóa nhưng dữ liệu khác bị từ chối. Cần kiểm với PostgreSQL thật và retry đồng thời trước khi coi đây là bảo đảm vận hành.

## Cổng nghiệm thu còn mở

- DB/model/provider/ASR/MCP chạy thật, bao gồm migration `0008` và lượt đặt đơn gửi lại.
- Bộ M1 khóa trước khi chạy: ít nhất 20 kịch bản nhiều phiên, 5 ca khó, audio thật, Full so với `baseline_no_memory`, trace đúng schema và thời gian thực.
- Đo chính xác TTFT/TTFA, p50/p95 và chất lượng route/Call Brief/handoff. Kết quả fake provider, fixture hay kiểm tra tĩnh không thay thế các cổng này.

Quyết định tích hợp: giữ `LiveSystemAgent`, `LiveTools`, `LiveMemory`, `KnowledgeRequest -> KnowledgeResult` và migration runner hiện có; không dựng một graph/Memory/RAG thứ hai. MCP server là adapter trên service hiện hữu và là đường gọi bắt buộc cho Memory/catalog/CRM trong graph live. Tool đặt đơn, handoff và policy RAG vẫn dùng service hiện hữu.

## MCP Integration (27/11/2026)

- Đã nối hai client adapter và khởi tạo/đóng connection theo FastAPI lifespan; CLI live cũng mở gateway cho phiên chạy của mình.
- Đã chuyển đọc/ghi Memory xuyên phiên, catalog search, inventory check và CRM lookup sang MCP. `/context` dùng `memory_preview` cho Call Brief, timeline và fact ở `full`.
- Server kiểm `call_id`, phone và customer ID trước khi đọc/ghi theo phiên. Baseline chỉ dùng lịch sử của call hiện tại; không gọi Memory MCP. Unit test kiểm nhánh này và nhánh disconnect/timeout.
- Execution trace gắn `transport: mcp`, `mcp_server`, `mcp_tool` trong `live_turns.tool_trace` và phản hồi API. Test fake kiểm trace; probe PostgreSQL riêng có kiểm trace persisted nhưng chưa chạy xong.
- Còn mở: probe đọc/ghi MCP và trace persisted với PostgreSQL thật, kể cả trường hợp sai customer. Lần chạy hiện tại dừng ở kết nối `127.0.0.1:55432` trước khi tạo database probe; Docker daemon không chạy.

Hướng dẫn kiểm kê dữ liệu và chạy eval M1 nằm tại [`docs/eval/RUN_M1.md`](../eval/RUN_M1.md). Giao diện nhận WAV/MP3 cho ASR offline; đây là đầu vào demo, chưa tạo trace/điểm M1 tự động.

## Chuẩn bị dataset và runner (28/11/2026)

Đã audit 303 hội thoại, cách ly 26 bản ghi thuộc 10 khóa phiên mơ hồ, giữ 277. Split theo khách và số điện thoại tạo Dev 168 hội thoại/57 khách, Test 109 hội thoại/39 khách. Có 25 bản nháp M1 từ Test, gồm 5 ca khó; các nhãn gold và điều kiện phát lại vẫn cần duyệt trước khi freeze. CLI ingest Dev dùng lại SeedStore và importer live; runner gọi hai FastAPI trên DB tách biệt, kiểm fingerprint DB/catalog, ghi raw trace và journal. PostgreSQL cấu hình hiện timeout, Docker daemon chưa chạy, nên chưa có probe ingest hay paired run thật. Trace raw chưa có annotation fact/claim và TTFT đúng nghĩa để chấm BTC; backend live còn dùng ngày máy thay vì `call_date` của scenario cho policy/giá/tồn kho, nên runner chặn scoring lịch sử.
