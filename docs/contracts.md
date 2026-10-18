# Contracts NLP–Memory–Harness v1

Contract v1 định nghĩa cấu trúc dữ liệu trao đổi giữa NLP, Memory và Harness, gồm hội thoại có
cấu trúc, sự kiện bộ nhớ, lệnh cập nhật fact, phản hồi ghi và context đọc. Phần triển khai PM-003
bao gồm models, JSON Schema, request/response fixtures và bộ kiểm tra dữ liệu.

## Version và nguồn chuẩn

Contract nội bộ dùng `schema_version: "1.0"`, JSON Schema Draft 2020-12, `additionalProperties: false`.
`src/contracts/` và `src/memory/models.py` là nguồn sinh schema qua `scripts.generate_schemas`.
Namespace 1.0 và thuật toán UUID5 của MEM-001 giữ nguyên. Migration 0001 không thay đổi.

`memory_record.schema.json` hỗ trợ sáu loại record: customer, identity_mapping, session, fact,
working và episode.
`RepositoryRecord` trong `src/contracts/records.py` đọc cả sáu loại record, bao gồm payload MEM-001.
`MemoryRecord` và `memory_record_legacy.schema.json` giữ bốn loại record của MEM-001.

Schema BTC, CRM/catalog và mock gốc giữ nguyên byte theo `data/btc/SOURCE_MANIFEST.json`.
`scenario_format.md` là tài liệu format; `tools.schema.json` là danh mục mô tả, không phải hai
JSON Schema để đưa trực tiếp vào validator tổng quát. CallBrief, HandoffBrief và trace dùng schema BTC.

## Luồng trao đổi dữ liệu

| Boundary | Provider → consumer | Contract / fixture |
|---|---|---|
| Hội thoại có cấu trúc | NLP → Memory/Harness | `structured_conversation.schema.json`; `fixtures/contracts/v1/two_session.json` |
| Lifecycle, observation, advice, tool result | Harness/NLP → Memory | `memory_event.schema.json` |
| Lệnh ghi đã được Memory chấp nhận | Policy nội bộ → repository | `memory_fact_command.schema.json` |
| Kết quả transaction | Memory → harness | `memory_write_ack.schema.json` |
| Đọc context | Harness → Memory → harness | `context_read.schema.json`, `context_packet.schema.json` |
| Record lưu trữ | Memory → consumer nội bộ | `memory_record.schema.json` |
| Trace/CallBrief/Handoff | Harness/brief generator → evaluator/UI | `data/btc/schemas/`; `btc_samples.json` |

Harness cấp run/scenario/config/session/turn/event/need IDs, business date và call reference.
Identity resolver xác định customer ID; NLP không tự gắn hồ sơ bằng tên hoặc customer ID khai báo.
Các function Python là giao tiếp local. MCP transport và quyền truy cập từ xa thuộc MEM-005.

## StructuredConversation và candidates

Conversation chứa namespace, session, call, channel, call_date, started_at và danh sách turns.
Mỗi Observation có turn_id/index, speaker=customer, input_mode, normalized_text_redacted, intent,
candidate_facts. Turn index là số nguyên tăng dần, không sort theo chuỗi T1/T10/T2.

CandidateFact chứa key/value/unit, scope_hint, subject, polarity, certainty, confidence và nguồn
session/turn. VND là integer, m2 là số dương, flags boolean, size/SKU string. Confidence trong [0,1]
là thông tin NLP, không phải quyền approve hoặc ngưỡng BTC. Candidate chưa được tự ghi active.
`MemoryPolicy` chọn promote/hold/supersede theo rule cấu hình của MEM-003. Repository MEM-002 lưu candidates ở Working và thực thi
FactCommand từ caller Memory nội bộ. `approved`, evaluator labels và key ngoài contract bị từ chối.

`null` chỉ hợp lệ ở field khai báo nullable. Field omitted không có nghĩa xóa fact cũ.
Xóa nghiệp vụ là command `delete`, chuyển fact sang `retracted`, giữ audit và khoảng hiệu lực.
`DeleteMemoryRequest` hỗ trợ xóa memory hội thoại trong namespace; `FreshnessConfig` kiểm soát
tuổi fact khi tạo brief. Account deletion và TTL/poisoning đầy đủ thuộc M2-002.

## Event, command và phản hồi

MemoryEvent dùng payload discriminator `type`:

- `session_open`: Session open, call_1/2/3; identity request được truyền riêng cho `open_session`.
- `observation`: cập nhật intent/text đã che và candidates mỗi lượt.
- `agent_advice`: collection SKU–giá–promo–ngày–session/turn; chỉ là lịch sử lời tư vấn.
- `tool_result`: trạng thái success/error và order_id/error_code theo allowlist, không nhận raw CRM/args.
- `session_end`: summary đã che, outcome, open_items và trạng thái close/handoff.

FactCommand dùng `op=set|supersede|delete`; provenance customer/tool được kiểm tra cùng session binding.
Budget/room/selected_product chỉ ở `need:<id>` khớp session; nguồn agent không được dùng làm Fact.
Order ID cần tool order.create success cùng tool_call_id/order_id đã lưu ở Working. Kết quả tool do
harness local tin cậy cung cấp; repository không gọi lại business tool hoặc tự xác thực hệ thống ngoài.

WriteAck trả event_id, status, revision, writes và warnings. Hiện thực thành công dùng `applied` hoặc
`duplicate`; schema dành sẵn `held/rejected` cho service policy. Lỗi repository là exception có code,
không trả một acknowledgement thành công giả. API hiện tại trả exception cho caller Python;
ánh xạ lỗi sang response MCP chưa được triển khai.

| Code | Ý nghĩa |
|---|---|
| INVALID_CONTRACT | Sai cấu trúc/semantics hoặc PII chưa che |
| NAMESPACE_NOT_FOUND / NAMESPACE_MISMATCH | Namespace chưa seed hoặc batch trộn namespace |
| IDENTITY_REQUIRED / IDENTITY_BINDING_MISMATCH | Thiếu lookup hoặc session không khớp kết quả resolver |
| IDENTITY_UNRESOLVED | Chưa đủ identity để ghi Profile |
| SESSION_NOT_FOUND / SESSION_CLOSED | Lifecycle không hợp lệ |
| REVISION_CONFLICT / LATE_EVENT / TURN_ALREADY_OBSERVED | Revision hoặc thứ tự event đã cũ |
| EVENT_ID_CONFLICT | Cùng event ID nhưng payload khác |
| CUSTOMER_MISMATCH / SCOPE_MISMATCH / SUPERSEDE_BINDING_MISMATCH | Ghi nhầm customer/need/subject/key |
| TARGET_NOT_ACTIVE / INVALID_VALIDITY | Không có target active hoặc khoảng hiệu lực sai |
| TOOL_EVIDENCE_REQUIRED / TOOL_CALL_CONFLICT | Thiếu kết quả tool thành công hoặc tool_call_id trùng |
| CONSTRAINT_CONFLICT / STORE_BUSY | DB constraint hoặc lock timeout; transaction rollback |

Repository trả mã lỗi thay cho payload, DSN hoặc raw SQL. Validation diagnostics của Pydantic
là dữ liệu chẩn đoán nội bộ; danh sách errors có thể chứa input tùy cách lấy diagnostics.

## BTC, trace và ranh giới PII

`src/contracts/btc.py` validate CallBrief/Handoff/trace bằng schema gốc + FormatChecker.
`runtime_call` ưu tiên customer_turns_asr khi có, giữ input_mode và tính call_date hoặc days_later
cộng dồn từ 2026-10-15. Hàm chỉ trả phần lượt hội thoại cho NLP, không đưa nhãn evaluator vào runtime.
Identity envelope và seed_history do harness xử lý riêng qua adapter/seed có nguồn tin cậy.

`BTCMockTools` là adapter fixture local, giữ tên/args và logic raw BTC. Mỗi instance có mock state riêng.
Ngày `on` được đưa vào đúng các hàm raw hỗ trợ; CRM/catalog không nhận keyword này.
Đây chưa phải registry AGT-002 hoặc MCP server.

Raw identifier chỉ dùng lookup local, không lưu trong event receipt hoặc đưa vào ContextPacket.
NLP xử lý PII trong free text trước khi chuyển sang Memory. Guard Memory chặn phone/account/CCCD dạng dãy số
(kể cả dấu cách/chấm/gạch nối), không thay cho bộ nhận diện tên/địa chỉ/PII đầy đủ của NLP.
ToolState chỉ giữ allowlist, không lưu raw tool result. Dữ liệu BTC gốc giữ nguyên để đối chiếu.

`export_btc` validate payload raw trước rồi mới che nested PII/nội bộ; bản export không dùng ngược
làm raw request. Handoff phone raw bắt buộc đúng pattern BTC, bản đã che không còn thỏa pattern đó.
`trace_writes` ánh xạ writes thật thành op/key/value/source/customer_id, ví dụ `call_2#turn1`.
Retry không xuất mutation mới. `facts_used` do harness ghi từ việc agent thực sự sử dụng, không suy
ra từ toàn bộ facts đã đọc. Fixture có số latency minh họa 0, không phải phép đo CallBrief/KPI.

## Fixtures và validation

`fixtures/contracts/v1/` có flow hai phiên cùng request/response, BTC samples và negative cases.
JSON Schema kiểm tra cấu trúc/type/unit/format; Pydantic bổ sung nguồn liên kết, thứ tự, thời gian và
PII guard; PostgreSQL/repository kiểm tra quan hệ và transaction.

Các negative fixtures bao gồm version không hỗ trợ, evaluator labels trong runtime payload,
kiểu tiền hoặc đơn vị không hợp lệ, thiếu provenance, source không khớp session và PII chưa che.
Tests trong `tests/test_pm003_contracts.py` kiểm tra round-trip payload, tương thích record MEM-001,
required fields của BTC, ngày nghiệp vụ, lựa chọn ASR input và tính độc lập của mock tool state.

Contracts dịch vụ gồm `memory_policy_result.schema.json`, `delete_memory_request.schema.json`,
`delete_memory_ack.schema.json`, `write_policy_config.schema.json` và `freshness_config.schema.json`.
Các cấu hình confidence/TTL là rule nội bộ; Observation từ NLP không mang quyền sửa cấu hình policy.
