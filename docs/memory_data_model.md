# Memory data model và customer identity

Mô hình dữ liệu gồm Customer, IdentityMapping, Session, Fact, WorkingState và Episode.
Các thành phần sử dụng contract nội bộ **1.0** và lưu trữ trên PostgreSQL.
Hành vi truy xuất và cập nhật được mô tả tại [Memory repository](memory_repository.md).

## Công nghệ và quản lý contract

Module sử dụng PostgreSQL 17 + pgvector, Python 3.12, Pydantic v2 và Psycopg3.
Docker image được khóa digest trong compose.yaml; SQL migration có version và checksum.
MEM-001 cung cấp model, seed adapter và identity lookup độc lập với framework agent.

- Contract nội bộ sử dụng `schema_version="1.0"`.
- Models Pydantic là nguồn sinh JSON Schema; script verification kiểm tra schema drift.
- JSON Schema kiểm tra cấu trúc, kiểu dữ liệu, format và key/value rules. Model bổ sung validation
  thời gian/scope; PostgreSQL kiểm tra quan hệ giữa các bản ghi và constraints lưu trữ.
- ID, SĐT, channel ID là string. Ngân sách VND integer; size string; diện tích số dương.
- Fact hỗ trợ room_area_m2, budget_vnd, has_children, size, color, blocker, selected_product,
  order_id và payment. Advice/quote collection nằm ngoài model Fact hiện tại.
- Namespace gồm run_id/config/scenario_id; UUID5 được tính ổn định từ biểu diễn JSON của model
  Namespace. Các khóa và liên kết dữ liệu bao gồm namespace, tách full/baseline và từng scenario.
- Quy ước ID: customer ID từ CRM/seed; session/turn/event/run IDs từ harness; fact ID từ Memory.

## Bảng và quan hệ

| Bảng | Vai trò |
|---|---|
| memory.namespaces | Run/config/scenario riêng biệt |
| memory.customers | Hồ sơ định danh, source |
| memory.customer_identities | Mapping phone/Zalo/FB; không UNIQUE(phone) |
| memory.sessions | Phiên, business date, summary lịch sử và nguồn |
| memory.facts | Typed value JSONB, scope/subject, status, validity và supersedes |
| memory.seed_imports | Checksum import, version, counts và thời điểm import |
| memory.schema_migrations | Version/checksum migration |
| memory.working_states | Snapshot từng lượt, revision, pending/accepted và tool/advice state |
| memory.episodes | Một bản tóm tắt có nguồn theo namespace/session |
| memory.event_receipts | Payload hash và acknowledgement để retry không ghi trùng |
| memory.write_audit | Mutations, source, event/turn và revision |
| memory.policy_receipts | Quyết định policy theo event và kết quả retry |
| memory.memory_deletions | Receipt xóa tối thiểu và barrier chống phát lại lịch sử |

Customer có nhiều identity mapping, session và fact. Session chưa xác định customer có thể giữ
customer_id=null. Profile là projection fact hợp lệ; repository ba lớp đã có trong MEM-002.

Source seed chứa file/record_ref/hash. Source customer chứa session/turn; source tool chứa
session/tool_call/result ref. Các phiên seed chỉ có ngày được lưu với started_at/ended_at=null.
valid_from/to biểu diễn hiệu lực fact; observed_at biểu diễn thời điểm quan sát.

Database chặn fact supersedes khác khách/scope/subject/key, self-link, khoảng hiệu lực ngược,
hai scalar fact active cùng scope/key, sai kiểu budget/room/boolean và foreign key sai namespace.
Transaction supersede và chống event retry nằm trong MEM-002. MEM-003 bổ sung policy confidence/polarity,
confirmation queue và cập nhật fact tự động từ Observation hợp lệ.
Hàm insert_fact phục vụ validated insertion và constraint tests. Giao tiếp ghi hiện tại là API Python
nội bộ; lớp mcp-memory (MEM-005) chưa được triển khai.

## CRM seed mapping

| BTC | Nội bộ |
|---|---|
| customer_id/name/honorific/region | Customer giữ nguyên nghĩa |
| phone | IdentityMapping kind=phone, giữ string 10 số |
| zalo_id/fb_id | Mapping khi khác null; giữ nguyên giá trị định danh |
| sessions[].date | Session.call_date, giữ độ chính xác ngày |
| sessions[].summary/outcome/channel | Historical Session; không suy diễn active facts |
| orders/shared_phone_with | Giữ trong nguồn BTC; chưa chuyển thành record riêng |

Seed hiện tại được nạp thành **50 customers, 92 mappings** (50 phone, 25 Zalo, 17 FB),
**3 historical sessions và 0 fact suy diễn**. Summary được giữ dưới dạng lịch sử có nguồn.
Migration 0002/import adapter tạo ba Episode tương ứng cùng session ID, không nhân số phiên.

Import chạy trong transaction, khóa namespace khi import đồng thời. Cùng seed/checksum trả
duplicate; seed khác checksum bị từ chối trong cùng namespace để bảo toàn dữ liệu runtime.
Orders tiếp tục được xử lý qua công cụ nghiệp vụ.

## Contract identity

Input: IdentityRequest {schema_version, namespace, phone?, zalo_id?, fb_id?}.
Output: IdentityResult {schema_version, status, customer_id?, candidate_ids, reason, unlinked_kinds}.

| Status | Ý nghĩa / hành vi |
|---|---|
| resolved | Một customer khớp, tất cả identifier cung cấp đã biết và nhất quán |
| not_found | Không khớp hoặc có identifier mới chưa được liên kết |
| ambiguous | Nhiều ứng viên, gồm C034/C035; customer_id=null |
| conflict | Các identifier đã biết có tập ứng viên không giao nhau |
| invalid | Thiếu identifier hoặc sai định dạng |

Phone hỗ trợ dạng nội địa 10 chữ số và chuyển prefix +84/84 hợp lệ về 0. Alias được so khớp chính xác.
Resolver v1 giữ trạng thái ambiguous khi SĐT chung xuất hiện cùng alias. Alias mới không được tự
liên kết với hồ sơ; trường hợp có alias lạ cùng phone đã biết trả trạng thái chưa xác định.

Raw BTC `crm.get_customer` giữ nguyên OR matching, tên, args và output. Resolver nội bộ bổ sung
kiểm tra nhất quán giữa các định danh. Candidate IDs thuộc dữ liệu local; result.model_view() loại
candidates và không chứa raw identifiers.

seed_history(request) thực hiện resolve trước khi đọc lịch sử, trả rỗng khi identity chưa rõ hoặc
config là baseline_no_memory. Customer ID do client khai không thay thế bước resolve.
Baseline vẫn có customer lookup nhưng không nhận history xuyên phiên qua API này.

Nhận diện bằng seed phục vụ mô phỏng. MEM-002 kiểm tra binding qua resolver khi open/read session.
Authentication/permission từ xa, OTP và voiceprint không thuộc repository local.

## Các thành phần đã triển khai

| Thành phần | Nội dung |
|---|---|
| Customer và identity | CRM seed adapter, mapping phone/Zalo/FB và conservative identity resolution |
| Session | Business date, trạng thái phiên và binding với customer đã resolve |
| Fact | Kiểu dữ liệu theo key, scope/subject, provenance, status và khoảng hiệu lực |
| Working | Snapshot từng lượt, pending candidates, accepted facts, advice và tool states |
| Episodic | Lịch sử phiên có nguồn, summary/outcome, fact references và open items |
| Contracts | Models và JSON Schema cho conversation, events, commands, acknowledgements và context |
| Transaction | Atomic supersede/retract, revision, event receipts và write audit |
| Memory services | Policy, freshness, Call Brief và xóa memory hội thoại theo namespace |

Tests bao phủ seed mapping, import lặp/đồng thời, rollback, identity conflict/shared phone,
namespace/full-baseline isolation và fact constraints trên PostgreSQL.
