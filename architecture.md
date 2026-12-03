# MemoriCall — kiến trúc và luồng xử lý

Tài liệu này mô tả luồng chạy live hiện có trong repository: giao diện Streamlit, API FastAPI, agent LangGraph, PostgreSQL, các MCP server, bộ tìm kiếm chính sách RAG, ASR và TTS. Đây là mô tả theo mã nguồn; không hàm ý rằng mọi dịch vụ ngoài (database, model provider, ASR/TTS) đang được triển khai hoặc luôn sẵn sàng.

## 1. Sơ đồ tổng quan

```mermaid
flowchart LR
    U[Nhân viên / khách hàng] --> UI[Streamlit UI]
    UI -->|HTTP: text, audio file, session, context| API[FastAPI API]
    UI -->|WebSocket: PCM16 chunks| WS[FastAPI /turn/stream]
    WS --> VP[Pipecat voice pipeline]
    VP --> ASR[Parakeet ASR]
    ASR --> AG[LiveSystemAgent]
    API -->|audio file: chuẩn hóa + ASR| ASR
    API -->|text hoặc transcript| AG
    AG --> LG[LangGraph turn graph]
    LG --> QP[Query Processor / route]
    LG --> LLM[OpenAI, Gemini hoặc local vLLM]
    LLM -->|function/tool calls| TOOLS[Tool dispatcher]
    TOOLS --> MCP[MCP gateway]
    MCP --> MEM[MCP Memory server]
    MCP --> CAT[MCP Catalog/CRM server]
    TOOLS --> DB[(PostgreSQL: CRM, catalog, orders, calls)]
    TOOLS --> RAG[Policy KnowledgeService / RAG]
    MEM --> DB
    CAT --> DB
    LG -->|validated text + trace| API
    API -->|optional: synthesize WAV| TTS[VieNeu TTS]
    API --> UI
```

Streamlit là giao diện nhân viên; FastAPI là lớp API cho phiên, ngữ cảnh, lượt chat/audio và feedback. Agent dùng chung cho text và transcript từ ASR. RAG chính sách và Memory là hai kho/chức năng riêng: RAG tra tài liệu chính sách, còn Memory cung cấp ngữ cảnh hội thoại/khách hàng qua MCP.

## 2. Bắt đầu phiên và nạp ngữ cảnh

1. Giao diện gửi số điện thoại, cấu hình (`full` hoặc `baseline_no_memory`), kênh và tùy chọn model tới `POST /sessions/start`.
2. API kiểm tra token, định dạng số điện thoại, tạo/kiểm tra `call_id` và ràng buộc phiên với số điện thoại, khách hàng và kênh. API lấy dữ liệu CRM có kiểm soát; ở chế độ `full`, gọi `memory_preview` qua MCP để dựng Call Brief và timeline.
3. Phân giải danh tính không được coi số điện thoại dùng chung là đủ để xác định khách. Nếu dữ liệu identity không duy nhất hoặc không khớp, hồ sơ và Memory không được gắn vào phiên.
4. API trả `session_id`/`call_id`, hồ sơ nếu xác minh được, Call Brief, chiến lược/lời mở đầu và execution trace. Phiên mới sau đó tái sử dụng `call_id` trong các lượt chat.

`GET /context` cũng tải hồ sơ/Call Brief cho UI. `full` đọc Memory qua MCP; `baseline_no_memory` bỏ Memory xuyên cuộc gọi nhưng vẫn có lịch sử trong chính phiên khi xử lý lượt và vẫn dùng policy RAG.

## 3. Luồng input text

1. Streamlit gửi `POST /turn/text` với `phone`, `text`, `call_id`, cấu hình, provider/model và các trường tùy chọn như xác nhận đặt hàng, địa chỉ giao hàng hoặc bật TTS. API kiểm tra token và chuyển lượt vào `_run`.
2. API lấy cấu hình model, xác minh phiên/kênh nếu có, khởi tạo `LiveSystemAgent` và truyền `input_mode` (thường là `text`).
3. Graph LangGraph chạy tuần tự bảy node: `perceive → retrieve → plan → act → observe → respond → remember`.

## 4. Luồng input audio

### Audio file (`POST /turn/audio`)

1. API nhận WAV hoặc MP3, giới hạn 30 MB. MP3 được giải mã, trộn về mono, resample về 16 kHz và lưu thành PCM16 WAV; thời lượng audio tối đa 5 phút.
2. ASR được chọn theo `ASR_BACKEND`: mặc định `local_nemo` dùng Parakeet cục bộ; tùy chọn `nemo_speech_cpp` gọi adapter tương ứng.
3. Transcript rỗng hoặc lỗi audio/ASR trả lỗi có mã phù hợp. Transcript hợp lệ được đưa vào cùng `_run` như text với `input_mode="audio_file"`.
4. Câu trả lời text có thể được tổng hợp thành WAV nếu TTS được bật. Response cũng kèm transcript và thông tin backend/model ASR.

### PCM stream (`WebSocket /turn/stream`)

1. Client gửi metadata phiên, sau đó gửi các chunk PCM16 mono 16 kHz và cuối cùng gửi chuỗi `end`.
2. Pipecat nhận chunk và gom thành một utterance. Sau `end`, pipeline chuyển audio thành WAV tạm, chạy ASR, rồi gọi agent bằng transcript (`input_mode="audio_stream"`).
3. API gửi kết quả lượt dưới dạng JSON qua WebSocket.

Trong triển khai hiện tại, WebSocket không phát transcript từng phần và không xử lý song song khi khách đang nói: ASR/agent chỉ chạy sau tín hiệu `end`. Giới hạn tổng thời lượng stream là 120 giây; audio ngắn hơn 100 ms bị từ chối.

## 5. Bên trong một lượt của LiveSystemAgent

### 5.1 Perceive — kiểm tra và làm sạch input

Kiểm tra input không rỗng và không quá 20.000 ký tự. Tạo `safe_text` đã redaction để dùng trong route/prompt; trích một số facts rõ ràng, ít rủi ro như SKU, size, màu, diện tích phòng và ngân sách. Nội dung gốc vẫn được lưu ở bảng lượt hội thoại; trace xuất ra dùng dữ liệu đã che/redact.

### 5.2 Retrieve — lấy lịch sử và Memory

Đọc số thứ tự lượt và tối đa 8 lượt gần nhất trong phiên từ `live_turns`. Với `full`, gọi MCP `memory_call_brief` để lấy Working State, episodic memories, lịch sử đã chọn và profile facts; kết quả Memory được ưu tiên làm nguồn ngữ cảnh. `baseline_no_memory` bỏ bước truy vấn Memory xuyên cuộc gọi.

Trong live path hiện tại, Memory có các lớp sau:

| Lớp | Dữ liệu và cách dùng |
| --- | --- |
| Identity | Ánh xạ số điện thoại tới customer ID trong namespace live. Nếu không phân giải được hoặc có nhiều chủ thể phù hợp, dữ liệu liên khách hàng bị bỏ qua. |
| Working State | Trạng thái phiên hiện tại: intent, nội dung redacted gần nhất, items còn mở và revision. Mỗi observation cập nhật revision của phiên; khi đóng phiên, trạng thái được đánh dấu kết thúc và tạo episode. |
| Profile facts | Một số fact có cấu trúc được trích từ câu hiện tại (ví dụ SKU, size, màu, diện tích, ngân sách) được ghi vào `live_customer_facts`, gắn nguồn call/turn; giá trị mới cùng khóa thay thế giá trị cũ. Đây là bộ trích xuất giới hạn, không phải bộ nhớ tự học mọi nội dung. |
| Episodic Memory | Tóm tắt ngắn của phiên đã đóng cùng ngày và intent cuối; được dùng trong Call Brief/những lần quay lại. Đây không phải bản sao đầy đủ transcript. |
| Call Brief | Phần tóm tắt, lần liên hệ gần nhất, việc cần tiếp tục và facts được chọn để mở phiên/tạo context. |

Các service Memory tổng quát trong `src/memory/` còn có hợp đồng identity, event, fact provenance, trạng thái `pending/active/superseded/retracted`, kiểm tra `expected_revision`, idempotency và policy giữ lại candidate chưa đủ chắc chắn. Tuy vậy, live adapter đang gọi `LiveMemory.observe` với `candidate_facts=[]`; không nên hiểu các khả năng tổng quát đó là pipeline live hiện tự động trích xuất và ghi mọi loại fact. Khi fact dạng slot trong live được cập nhật, upsert theo khóa là supersession thực tế; khi observation phiên đến trễ hơn revision đã ghi, repository có thể từ chối ghi xung đột để tránh ghi đè trạng thái mới hơn.

### 5.3 Plan — chuẩn hóa, phân loại và dựng context

Query Processor có thể chuẩn hóa cách viết, viết lại câu dựa trên input/lịch sử, nhận diện intent và đề xuất `fast`, `complex` hoặc `out_of_scope`. Route được kiểm tra schema, privacy và quy tắc không được tự tạo hoặc làm rơi định danh/số liệu. Nếu provider hoặc JSON không hợp lệ, agent dùng route dự phòng `complex` trên câu gốc.

Context gửi cho LLM được giới hạn: câu hiện tại, query đã chuẩn hóa/viết lại, intent, tối đa 4 lượt trước, tối đa 12 profile facts, tối đa 3 memory episodes và trạng thái xác nhận đơn/địa chỉ. Context được cắt gọn nếu vượt giới hạn ký tự.

### 5.4 Act — chọn nhánh trả lời và thực thi công cụ

Agent xử lý một số nhánh không cần LLM: lời chào/cảm ơn, hỏi lại fact đã nhớ, tra giá/tồn kho cho SKU rõ ràng, câu chính sách có bằng chứng RAG đủ rõ, yêu cầu chuyển nhân viên, ngoài phạm vi, hoặc dữ liệu thời tiết không được hỗ trợ. Nếu câu hỏi cần suy luận hoặc nhánh nhanh thiếu bằng chứng, agent đi theo nhánh phức hợp.

Ở nhánh phức hợp, LLM được cung cấp function tools và có thể yêu cầu gọi công cụ. Dispatcher thực thi và đưa kết quả về model để hoàn thành câu trả lời, tối đa theo số vòng lặp của provider adapter. Các công cụ live chính:

| Công cụ | Mục đích và nguồn |
| --- | --- |
| `catalog_search` | Tìm sản phẩm, SKU, giá snapshot và ngày snapshot trong catalog PostgreSQL qua Catalog MCP. |
| `inventory_check` | Đọc tồn kho theo đúng SKU và ngày snapshot qua Catalog MCP. |
| `crm_get_customer`, `order_status` | Kiểm tra hồ sơ/đơn gắn với khách hàng đã xác minh trong phiên. |
| `policy_search` | Tìm bằng chứng chính sách qua KnowledgeService/RAG; kết quả có thể gồm quyết định, đoạn trích và nguồn. |
| `order_create` | Ghi đơn chỉ khi có xác nhận tường minh, địa chỉ, số lượng hợp lệ; có kiểm tra identity và idempotency. |
| `handoff_create` | Ghi yêu cầu chuyển nhân viên hỗ trợ. |

Catalog/CRM/Memory đi qua MCP gateway tới hai MCP server stdio: `catalog` và `memory`. Business/order tools khác được dispatcher gọi qua `LiveTools` với PostgreSQL. Ở chế độ đánh giá `M1_EVAL_MODE=1`, một số công cụ nghiệp vụ được thay bằng evaluation adapter; đó là đường cấu hình riêng, không đồng nghĩa với backend live thông thường.

### 5.5 Observe, respond — kiểm tra kết quả

`observe` giữ lại bằng chứng và trace của các lần gọi công cụ. `respond` áp dụng các kiểm tra độc lập trước khi trả lời: giá cần có bằng chứng catalog/quote, tồn kho cần có kết quả tra cứu, chính sách cần có đoạn trích RAG, và tuyên bố tạo đơn cần có kết quả tạo đơn thành công. Nếu thiếu bằng chứng hoặc dữ liệu là snapshot cũ, nội dung được thay hoặc bổ sung bằng cách diễn đạt thận trọng. Câu trả lời được redact trước khi xuất ra API.

### 5.6 Remember — lưu lượt và cập nhật Memory

Ghi `input_mode`, nội dung khách, câu trả lời, tool trace, provider và model vào `live_turns`. Với `full`, sau khi ghi lượt, agent gọi `memory_observe_turn` qua MCP để cập nhật Working State và ghi các slot facts đã trích; trace được cập nhật cùng trạng thái ghi. Khi kết thúc cuộc gọi (`POST /call/end`), Memory server đóng Working State và tạo episode ngắn cho phiên.

## 6. Output trả về

Response của lượt gồm các trường chính:

- `call_id`, `turn`, `config`, `input_mode` và `path` (ví dụ `simple`, `memory`, `business_tool`, `fast_policy`, `complex`, `handoff`).
- `customer_text` đã làm sạch và `agent_text` là câu trả lời đã qua kiểm tra.
- `route`, `tool_calls`/execution trace và một phần Working State để giao diện hiển thị tiến trình xử lý.
- Các số đo thời gian server: `call_brief_loading_ms`, `chat_ttft_ms`, `chat_total_latency_ms`, `voice_ttfa_ms`. TTFT có thể `null` ở nhánh không stream; voice TTFA chỉ có khi WAV TTS hoàn chỉnh đã sẵn sàng.
- Nếu audio đầu vào: `asr` chứa transcript và thông tin backend/model. Nếu TTS được bật và chạy được: `tts_wav_base64` chứa WAV; nếu không thì text vẫn có thể trả bình thường cùng mã `tts_error`.

Streamlit hiển thị hội thoại, hồ sơ/Call Brief, trace và tùy chọn phát giọng nói. Endpoint `/feedback` nhận đánh giá nội bộ; các endpoint `/handoffs` cho nhân viên xem và xử lý yêu cầu chuyển tiếp.

## 7. Thành phần lưu trữ và ranh giới dữ liệu

| Thành phần | Vai trò |
| --- | --- |
| PostgreSQL `live_calls`, `live_turns` | Phiên và lịch sử lượt; lưu kênh, nội dung, kết quả và trace. |
| PostgreSQL CRM/catalog/orders | Hồ sơ khách, dữ liệu sản phẩm snapshot, tồn kho và đơn nghiệp vụ. |
| PostgreSQL schema `memory` | Identity, Working State, profile/episodic memory và các dữ liệu memory theo migration. |
| RAG/KnowledgeService | Corpus tài liệu chính sách và bằng chứng trích dẫn; tách biệt với Memory và lịch sử hội thoại. |
| Provider LLM | Query Processor và sinh câu trả lời/tool calls; lựa chọn provider/model được cấu hình theo môi trường hoặc request được cho phép. |

Giá/tồn kho trong catalog có ngày snapshot và không tự động đại diện cho dữ liệu mới nhất nếu ngày không khớp ngày cuộc gọi. Lịch sử hội thoại không phải nguồn chính sách. Trong `baseline_no_memory`, chỉ Memory xuyên cuộc gọi bị tắt; agent vẫn dùng RAG, tool nghiệp vụ và ngữ cảnh của cuộc gọi hiện tại.

## 8. Chi tiết pipeline Policy RAG

Policy RAG là dịch vụ riêng với version corpus/config, không phải lịch sử hội thoại hay kho Memory. Luồng retrieval trong `KnowledgeService`:

1. Đọc snapshot corpus đang active và xác minh version, manifest, hash tài liệu/chunk và cấu hình; snapshot lệch yêu cầu có thể làm dịch vụ yêu cầu ingest lại hoặc khởi động lại process.
2. Theo `config/rag.toml` hiện tại, embedder là `intfloat/multilingual-e5-small`, revision được pin, vector 384 chiều; truy vấn dùng prefix `query: ` và passages dùng `passage: `.
3. Mode hiện hành là `dense`: truy vấn được embed và xếp hạng exact cosine trong PostgreSQL/pgvector. Retriever kiểm tra `space_id`, số vector và version trước khi dùng kết quả. Code cũng có BM25 và chế độ RRF hybrid tường minh, nhưng cấu hình hiện tại không bật hybrid; không dùng fuzzy matching hay reranker.
4. Kết quả candidate được lọc theo intent, metadata/phạm vi công bố, phiên bản và các claim/facet cần trả lời. Hệ thống phát `answerable`, `needs_clarification` hoặc `abstain`; khi thiếu bằng chứng trực tiếp cho mọi ý hỏi, nó từ chối kết luận thay vì coi điểm gần nhất là câu trả lời.
5. `model_view` chỉ đưa evidence đã chiếu an toàn ra tool/agent, kèm chunk ID và nguồn để câu trả lời có thể dẫn nguồn. Các kiểm tra ở `respond` còn yêu cầu bằng chứng chính sách khi câu trả lời đưa ra claim chính sách.

`pgvector` ở đây là nơi lưu và so cosine vectors; không nên mô tả cấu hình đang chạy như ANN search hoặc hybrid retrieval. BM25/hybrid là các backend được hỗ trợ trong code và chỉ hoạt động khi cấu hình tương ứng được bật rõ ràng.

## 9. Evaluation: đường riêng ngoài request live

Evaluation không nằm trong luồng xử lý một yêu cầu của khách. Một runner riêng phát scenario vào API/agent trên DB đánh giá, thu trace, rồi chấm bằng evaluator tham chiếu. So sánh `full` với `baseline_no_memory` nhằm đo tác động của Memory xuyên phiên; hai arm cần cùng input/model và business/RAG snapshot tương ứng. Gold labels và đáp án chấm phải được tách khỏi dữ liệu runtime.

Các báo cáo readiness hiện tại đặt pipeline ở trạng thái chưa nghiệm thu: M1 readiness v4 đang HOLD trước bước Query Processor provider; lần local smoke được ghi trong `kaggle_m1_eval/LOCAL_HANDOFF.md` đã dừng giữa chừng và không có score cuối; báo cáo Kaggle ghi rõ chưa chạy full evaluation hoặc Kaggle Run All. Vì vậy các con số scenario/call/turn nêu trong nội dung tham khảo chưa được đưa vào đây như kết quả đã xác nhận. Chỉ trace hoàn chỉnh, có manifest/run ID và được chấm độc lập mới là bằng chứng kết quả.

Khi báo cáo evaluation, cần tách rõ:

- Coverage: số scenario/call/turn dự kiến, hoàn tất, lỗi, timeout và bị bỏ qua.
- Memory: RQR/CCR và đối chiếu trace/fact provenance.
- Chất lượng xử lý: TSR, hard-case TSR, HR/guardrail và độ chính xác tool call.
- RAG: Recall@k, false-abstain/abstain theo loại câu hỏi, độ đúng phiên bản và kiểm tra nguồn.
- Voice/latency: WER/CER, entity exact match, Call Brief/TTFT/total/TTFA với p50/p95 và mẫu số.

Không gộp fixture, probe provider, local smoke, Kaggle runtime và live acceptance thành một loại bằng chứng.

## 10. Feedback và cải tiến

`POST /feedback` hiện kiểm tra call/turn rồi lưu rating `-1` hoặc `1` và ghi chú tối đa 500 ký tự vào `live_feedback`. Endpoint này là bước thu thập tín hiệu; nó không tự sửa prompt, cập nhật policy, huấn luyện model hay chạy evaluation lại.

Vòng cải tiến có kiểm soát nên được hiểu là quy trình riêng: gom feedback/trace đã che dữ liệu nhạy cảm → phân loại lỗi và đề xuất thay đổi → người phụ trách duyệt → sửa trên Dev → chạy regression/frozen test với cùng input và cấu hình → so sánh chỉ số và lỗi guardrail trước/sau → chỉ phát hành khi được duyệt. Trạng thái hiện tại trong repository chưa chứng minh một vòng self-improvement tự động hoặc hoàn tất; feedback endpoint một mình không phải self-learning.

## 11. Lỗi và giới hạn vận hành

- Thiếu `DATABASE_URL` hoặc PostgreSQL lỗi: API không thể xử lý lượt; có thể trả lỗi database.
- MCP chưa khởi động hoặc mất kết nối: chức năng phụ thuộc MCP/Memory/Catalog trả lỗi; backend không âm thầm chuyển sang truy cập Memory trực tiếp.
- LLM lỗi: API trả lỗi upstream; route dự phòng chỉ áp dụng cho lỗi của bước Query Processor, không bảo đảm tạo được câu trả lời nếu bước sinh câu trả lời thất bại.
- ASR lỗi hoặc transcript rỗng: audio không được đưa tiếp vào agent.
- TTS tùy chọn và có thể không khả dụng; phản hồi text không phụ thuộc TTS.
- Audio stream gom đủ utterance rồi mới decode; không phải streaming ASR realtime.

## 12. Mã nguồn tham chiếu

- UI: `scripts/streamlit_app.py`
- HTTP/WebSocket API và điều phối ASR/TTS: `src/agent/api.py`
- Pipeline PCM/Pipecat: `src/agent/voice_pipeline.py`
- Graph, routing trong agent, tool dispatch, kiểm tra câu trả lời và lưu lượt: `src/agent/live_system.py`
- Query route và context: `src/agent/query_routing.py`, `src/agent/context_manager.py`
- MCP gateway/adapters: `src/agent/mcp_gateway.py`, `src/tools/mcp_memory_server.py`, `src/tools/mcp_catalog_server.py`
- Memory contracts/repository/live adapter: `src/agent/live_memory.py`, `src/memory/`, `src/contracts/`
- Công cụ PostgreSQL và RAG: `src/tools/live_backend.py`, `src/rag/`, `config/rag.toml`
- ASR/TTS adapters: `src/agent/asr.py`, `src/agent/remote_asr.py`, `src/agent/tts.py`
- Evaluation/feedback references: `eval/reference_eval.py`, `eval/`, `docs/eval/M1_M2_EVAL_PLAN.md`, `src/agent/api.py`
