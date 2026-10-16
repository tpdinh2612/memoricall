# MEM-001: data model và quyết định nội bộ v1

## Quyết định thực hiện

Người dùng chốt PostgreSQL + pgvector ngày 16/10/2026. Dùng PostgreSQL 17, image pgvector khóa digest;
Python 3.12, Pydantic v2, Psycopg3, SQL migration có checksum. Repo chưa có code/convention khác.
Không thêm ORM hoặc framework agent cho MEM-001. Các quyết định dưới đây đã được triển khai local;
đây chưa phải sign-off của Vinh/Phụng cho PM-003.

- Internal `schema_version="1.0"`; W1 `0.1` là proposal, không được tự nhận tương thích v1.
- Pydantic models là nguồn chính; script sinh JSON Schema và CI/local check drift.
- JSON Schema kiểm tra shape/type/format và key-value rules; các quan hệ thời gian/cross-record
  kiểm tra thêm bằng model và PostgreSQL. Không coi JSON Schema pass là chứng minh đúng nghiệp vụ.
- ID, SĐT, channel ID là string. Ngân sách VND integer; size string; diện tích số dương.
- Bộ key Fact tối thiểu: room_area_m2, budget_vnd, has_children, size, color, blocker,
  selected_product, order_id, payment. Mở rộng bằng version/review; advice/quote collection ở task sau.
- Namespace gồm run_id/config/scenario_id, ID nội bộ UUID5 từ JSON canonical; mọi khóa/FK trong DB
  bao gồm namespace để full/baseline và scenario không lẫn dữ liệu.
- Customer ID do CRM/seed; session/turn/event/run IDs do harness; fact ID do Memory ở task sau.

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

Profile là view/tập fact hợp lệ ở MEM-002; Episode/Working store cũng thuộc MEM-002.
Source seed có file/record_ref/hash, không bịa session/turn. Source customer bắt buộc session/turn;
source tool có session/tool_call/result ref. Seed chỉ biết ngày nên started_at/ended_at=null.
valid_from/to là hiệu lực fact; observed_at là thời điểm quan sát, không thay thế nhau.

Database chặn fact supersedes khác khách/scope/subject/key, self-link, khoảng hiệu lực ngược,
hai scalar fact active cùng scope/key, sai kiểu budget/room/boolean và foreign key sai namespace.
Transaction supersede thực tế, chống event retry và confidence/polarity policy thuộc MEM-003.
Hàm insert_fact chỉ phục vụ validated insertion/constraint tests, chưa phải memory.write public.

## CRM seed mapping

| BTC | Nội bộ |
|---|---|
| customer_id/name/honorific/region | Customer giữ nguyên nghĩa |
| phone | IdentityMapping kind=phone, giữ string 10 số |
| zalo_id/fb_id | Mapping nếu khác null; không lowercase/bỏ dấu/suy từ tên |
| sessions[].date | Session.call_date, giữ độ chính xác ngày |
| sessions[].summary/outcome/channel | Historical Session; không suy diễn active facts |
| orders/shared_phone_with | Giữ nguyên trong nguồn BTC; không promote thành fact/merge rule |

50 customers → 92 mappings (50 phone, 25 Zalo, 17 FB), 3 historical sessions, 0 inferred facts.
Import transaction, khóa namespace khi import, duplicate checksum là no-op; seed khác checksum bị từ
chối trong cùng namespace. Không overwrite runtime history/facts. Orders vẫn do tool nghiệp vụ xử lý.

## Contract identity (để Phụng tích hợp)

Input: IdentityRequest {schema_version, namespace, phone?, zalo_id?, fb_id?}.
Output: IdentityResult {schema_version, status, customer_id?, candidate_ids, reason, unlinked_kinds}.

| Status | Ý nghĩa / hành vi |
|---|---|
| resolved | Một customer khớp, tất cả identifier cung cấp đã biết và nhất quán |
| not_found | Không khớp hoặc có identifier mới chưa được liên kết; không tự tạo/link |
| ambiguous | Nhiều ứng viên, gồm C034/C035; customer_id=null |
| conflict | Các identifier đã biết có tập ứng viên không giao nhau |
| invalid | Thiếu identifier hoặc sai định dạng; không fuzzy repair |

Phone nhận canonical 0xxxxxxxxx và chuyển +84/84 hợp lệ về 0; không tự đoán số thiếu hoặc bỏ ký tự lạ.
Alias giữ exact-match. Shared phone + alias không tự resolve ở v1; harness xác minh và quy trình link
được bổ sung sau review. Khi có alias lạ cùng phone đã biết vẫn không tự nhận là chủ alias đó.

Raw BTC `crm.get_customer` giữ nguyên OR matching và tên/args; resolver là API nội bộ an toàn hơn,
không thay output raw tool BTC. Candidate IDs chỉ local; result.model_view() không chứa candidates.
seed_history(request) resolve lại, trả rỗng khi unresolved hoặc baseline_no_memory; không tin customer
ID caller khai. Baseline được lookup customer nhưng không nhận history xuyên phiên.

## Phần còn lại cần phối hợp (không chặn nghiệm thu local MEM-001)

- PM-003: Vinh/Phụng review v1, structured conversation/event schema và ID ownership.
- MEM-002: ba lớp store, event ID, revision và attach session đã xác minh.
- MEM-003: policy confidence/polarity/update/confirmation; current scope từ harness.
- MEM-004: build CallBrief đúng BTC, freshness thực và latency.
- MEM-005: mcp-memory read/write; auth/permission/session binding.
- AGT-002: tool registry thuộc Phụng; BTC functions không nhận on thì adapter không truyền keyword đó.
- M2: policy chunks/vector retrieval/TTL/deletion; pgvector đã sẵn, chưa ingest RAG corpus.

Không có remote push, MCP transport, agent runtime, RQR/CCR/TSR hoặc benchmark Call Brief ở MEM-001.
