# Working, Profile và Episodic store

Memory repository quản lý ba lớp Working, Profile và Episodic trên PostgreSQL 17 + pgvector.
Phần triển khai tại `src/memory/repository.py` hỗ trợ lưu trạng thái từng lượt, truy xuất lịch sử
theo khách hàng và cập nhật fact bằng transaction. Dữ liệu trao đổi sử dụng [Contracts v1](contracts.md).

## Dữ liệu và pipeline

```mermaid
flowchart LR
    A[Identity lookup] --> B[Open session có binding]
    B --> C[Observation mỗi lượt]
    C --> W[(Working)]
    P[Memory policy nội bộ] --> D[FactCommand]
    D --> F[(Facts: Profile projection)]
    W --> E[Session end]
    E --> H[(Episode)]
    F --> R[ContextPacket cho harness]
    H --> R
    W --> R
```

| Layer | Nguồn lưu | Nội dung |
|---|---|---|
| Working | memory.working_states | Intent/text đã che, pending, accepted fact IDs, advice, tool states, open items, revision |
| Profile | Projection memory.facts | Facts đúng customer/scope/subject và khoảng hiệu lực tại as_of |
| Episodic | memory.episodes + sessions | Summary/outcome/date, fact refs, nhiều SKU/quote, việc còn mở và source |
| Retry/audit | memory.event_receipts, memory.write_audit | Payload hash, ack và mutations theo event/source/revision |

Profile không có bản JSON snapshot riêng có thể lệch facts. Source seed giữ file/ref/hash; source
khách giữ session/turn; business fact giữ session/tool_call/result ref. Advice có nguồn phát ngôn
riêng, không trở thành selected_product hoặc giá hiện tại. Giá/tồn kho hiện tại vẫn lấy từ tool.

Migration 0002 thêm store và backfill ba historical sessions seed thành ba episodes, không tạo fact.
Import seed sau migration cũng backfill trong cùng transaction. Episode và Session cùng session ID
đại diện một phiên, không cộng thành hai lần tương tác. Seed date-only giữ timestamp null.
Migration runner duyệt theo thứ tự, kiểm tra checksum; thay đổi migration đã áp dụng bị từ chối.

## Transaction, revision và retry

Mỗi batch chỉ thuộc một namespace, tối đa 100 events. Transaction khóa hàng namespace hiện hữu,
bảo vệ cả lúc chưa có fact active; khóa được lấy theo một thứ tự. Writers trong cùng
run/config/scenario được xử lý tuần tự, trong khi các namespace độc lập với nhau.
Lock timeout 5 giây, statement timeout 10 giây. Lỗi làm rollback cả batch mới, Working, fact và receipt.

Event ID unique theo namespace. Hash được tính từ payload đã validate cùng kết quả binding an toàn
khi mở phiên, không chứa raw identity hoặc thời gian xử lý tự sinh. Cùng payload retry trả ack cũ với
status duplicate, không tăng revision. Cùng ID khác payload trả EVENT_ID_CONFLICT.
Batch gồm duplicate + event mới vẫn atomic; nếu event mới lỗi, duplicate cũ giữ nguyên và mọi ghi mới rollback.

Open có expected_revision=0, state đầu tiên revision=1. Mỗi mutation tăng một revision.
Caller gửi revision mong đợi; revision cũ hoặc event đến muộn bị từ chối. Observation mới phải có
turn_index lớn hơn state trước; advice/tool/commands cùng lượt được phép giữ nguyên turn_index.
Ordering dùng timestamp có timezone và turn index số nguyên.

Supersede đóng valid_to/status bản cũ, thêm bản mới cùng customer/scope/subject/key và lưu audit
trong một transaction. Active uniqueness còn được DB bảo vệ. Delete chuyển sang retracted;
get/list mặc định không trả bản đã hết hiệu lực. include_history trả cả lịch sử, vẫn lọc scope/as_of.
as_of áp dụng facts/episodes; Working là snapshot hiện tại, không phải hệ thống time-travel Working.

## API local

| API | Hành vi |
|---|---|
| open_session(event, identity) | Resolve identity trong transaction, so khớp customer của Session |
| update_working_state(event) | Ghi observation/advice/tool result mỗi lượt |
| get_working_state(namespace, session_id) | Snapshot local cho checkpoint/handoff |
| set_fact / supersede_fact / retract_fact(command) | Primitive do caller Memory/policy nội bộ gọi |
| finalize_episode(event) | Close/handoff Session, Working và Episode cùng transaction |
| write_events(events, identity=...) | Batch atomic, dùng identity riêng khi có open |
| read_context(request) | Working hiện tại + Profile/previous Episodes phù hợp |
| get_profile / get_fact / list_facts(request) | Scope và identity binding bắt buộc; include_history tùy chọn |
| get_episode / list_episodes(request) | List loại phiên hiện tại; get có thể lấy Episode hiện tại đã close |

ContextRead chứa IdentityRequest, current session, scope_ids, as_of và limit episode (1–100).
Read sử dụng snapshot REPEATABLE READ, resolve và kiểm tra session binding trong cùng transaction.
Episode được sắp theo call_date/ended_at giảm dần rồi session_id; facts theo scope/subject/key/time/id.
Need-specific history được lọc bằng scope. Lịch sử seed không có need chỉ dùng như lịch sử khách,
không được tự suy thành facts của nhu cầu hiện tại. Phiên seed chỉ có ngày được xem là trước as_of
khi ngày seed nhỏ hơn ngày as_of, tránh giả định giờ cụ thể.

Identity chưa resolved chỉ có Working tạm customer_id=null, không đọc/ghi Profile ứng viên.
Repository không tự attach hoặc replay Working vào hồ sơ khi identity thay đổi; harness mở phiên mới
sau khi có định danh đủ rõ. Authentication/permission từ xa và workflow xác minh bổ sung thuộc lớp tích hợp.
Các API Python local tin cậy không phải ranh giới xác thực người dùng qua mạng.

Full/baseline có namespace riêng. Baseline vẫn lưu Working hiện tại, ContextPacket không chứa
Profile/Episodes xuyên phiên. Primitive list_facts chỉ cho facts có source từ phiên hiện tại ở baseline.
get_episode có thể lấy episode của chính phiên hiện tại để handoff, không mở history phiên khác.

## Luồng xử lý hai phiên

Demo import CRM, mở S1, lưu candidates/accepted budget 5 triệu và phòng 25 m2, lưu hai quote,
đóng Episode, mở S2 và supersede budget lên 6 triệu. Một process Python mới đọc lại PostgreSQL,
kiểm tra một Episode trước, hai quote và ba fact records kể cả lịch sử. Chạy lại dùng receipts,
không thêm facts/episodes. Kết quả hiện hành gồm ngân sách 6 triệu, diện tích 25 m2, một Episode
của phiên trước và hai quote riêng biệt. Lịch sử fact giữ cả giá trị ngân sách cũ và nguồn từng bản.

## Phạm vi kiểm thử

Tests gồm migration sạch/upgrade, regressions MEM-001, contracts, pending/working, provenance,
supersede/retract, rollback sau khi UPDATE fact cũ, batch, retry/concurrent writers, scope/isolation,
shared phone, PII guard, tool error/success và deterministic ordering.

`tests/test_memory_repository.py` bao phủ hành vi ba lớp store và transaction.
`tests/test_memory_migrations.py` kiểm tra cài đặt mới, nâng cấp từ 0001 và phát hiện thay đổi checksum.
Tests sử dụng namespace riêng; migration tests sử dụng database tạm để tách khỏi dữ liệu ứng dụng.
