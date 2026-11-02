# Đối chiếu yêu cầu BTC — Memory và contracts

Các thành phần Memory và contracts sử dụng dữ liệu, schema và mock tools của BTC.
Phần triển khai gồm ingest CRM seed, identity resolution, store ba lớp, policy cập nhật fact,
Call Brief, freshness, xóa memory hội thoại và contract giao tiếp NLP–Memory–Harness.

## Nguồn yêu cầu

- [README dữ liệu BTC](../data/btc/README.md), [điều chỉnh đề](../data/btc/DIEU-CHINH-DE.md)
  và [giải đáp mentor](../data/btc/GIAI-DAP-MENTOR.md).
- [Scenario format](../data/btc/schemas/scenario_format.md),
  [tools](../data/btc/schemas/tools.schema.json),
  [CallBrief](../data/btc/schemas/call_brief.schema.json),
  [HandoffBrief](../data/btc/schemas/handoff_brief.schema.json) và
  [trace](../data/btc/schemas/trace_log.schema.json).

## Đối chiếu triển khai

| Yêu cầu / chuẩn | Triển khai và phạm vi |
|---|---|
| Customer/identity/session/fact có nguồn/hiệu lực/status/supersedes | Models v1, schema, migration và tests |
| Seed CRM/channel IDs | Import nguyên nghĩa, không sửa data nguồn; checksum manifest |
| SĐT chung C034/C035 | Hai hồ sơ riêng, ambiguous candidates, không lộ history |
| CallBrief schema BTC | Giữ nguyên schema; MEM-004 tạo brief, opening và must_not_ask từ memory hợp lệ |
| Tools tên/args/kết quả BTC | Raw mock không sửa, kiểm tra raw ambiguous; registry thuộc AGT-002 |
| Scenario / evaluator labels | Ground truth/must_not_ask/success_if tách khỏi runtime Memory |
| Trace/Handoff schemas BTC | Schema nguyên bản và fixtures đã có validation; chưa tích hợp xuất trace/handoff từ Harness runtime |
| Local PII và model/export boundary | Lookup local dùng raw identifier; CLI/model_view loại identifiers và history ứng viên |
| Full/baseline cùng điều kiện | Namespace/config isolation; baseline history API trả rỗng |
| PostgreSQL + pgvector | Migration bật extension; integration test thực thi vector distance |
| Ngày nghiệp vụ | Session.call_date lấy từ seed; không thay bằng ngày máy |
| Working mỗi lượt | Observation event persist ngay; get snapshot cho handoff |
| Profile/Episodic có nguồn | Fact projection theo scope/as_of; Episode giữ session/turn hoặc seed ref |
| Set/get/list/supersede | Repository có primitive, atomic revision/receipt/audit và retract |
| Contract-first fixtures | StructuredConversation/MemoryEvent/FactCommand/WriteAck, flow hai phiên, negative cases |
| BTC output schemas | Validate samples CallBrief/Handoff/trace bằng bản gốc; trace_writes chỉ xuất mutation thật |
| Fact conflict | MEM-003 kiểm tra confidence/polarity/scope, giữ queue và atomic supersede |
| Freshness | TTL cấu hình khi đọc, cảnh báo lịch sử cũ và kiểm tra business tools theo ngày cuộc gọi |
| Delete request | Primitive xóa memory hội thoại; giữ identity, audit xóa tối thiểu và chặn replay |

Các thành phần chính gồm [models](../src/memory/models.py),
[contracts](../src/contracts/), [seed adapter](../src/memory/seed_adapter.py),
[repository](../src/memory/repository.py) và [migrations](../migrations/).

## Bảo toàn schema và dữ liệu nguồn

Các file BTC được giữ nguyên byte và kiểm tra bằng [SHA-256 manifest](../data/btc/SOURCE_MANIFEST.json).
Git attributes bảo toàn line endings của dữ liệu nguồn. Internal models/schema v1 được lưu riêng;
CallBrief schema mô tả output brief, không phải schema bảng database Memory.

`scenario_format.md` là tài liệu mô tả format; `tools.schema.json` là danh mục contract tool dạng mô tả.
Hai nguồn này mô tả cấu trúc scenario và danh mục tool. Các schema CallBrief/Handoff/trace là
JSON Schema dùng để validate payload tương ứng trong adapter và fixtures.

Database sử dụng **PostgreSQL + pgvector**. Kết quả ingest gồm **50 customers, 92 identity mappings
và 3 historical sessions**. Adapter giữ summary dưới dạng lịch sử có nguồn; số fact suy diễn bằng 0.

## Identity và ranh giới dữ liệu

Tests sử dụng seed synthetic của BTC. Package BTC tại gốc repository gồm catalog, policy corpus, public sample
scenarios, ASR ground truth và reference evaluator. Snapshot `data/btc/` phục vụ regression MEM-001;
audio và bộ test ẩn không nằm trong dữ liệu hiện có.

Raw identifiers phục vụ lookup local. CLI và model_view không xuất raw identifiers,
lịch sử ứng viên hoặc DSN. Identity chưa rõ trả history rỗng; baseline lookup customer vẫn hoạt động
nhưng không nhận history xuyên phiên qua API seed_history.

Repository kiểm tra session binding qua identity resolver khi mở và đọc phiên. Authentication
người dùng, OTP/voiceprint và quyền truy cập từ xa thuộc lớp tích hợp.

## Phạm vi kiểm thử

| Nhóm kiểm thử | Nội dung |
|---|---|
| Dữ liệu nguồn | Checksum BTC, số lượng seed và mapping từng trường |
| Identity | Unique match, not_found, shared phone, conflict và invalid input |
| Contracts | Schema drift, required fields BTC, positive/negative fixtures và provenance |
| Store | Working từng lượt, Profile theo scope/as_of và Episodic history |
| Transaction | Atomic batch, rollback, supersede/retract, retry và concurrent writers |
| Isolation và PII | Tách namespace/full-baseline, chặn history ứng viên và PII chưa che |
| Database | Cài đặt mới, nâng cấp migration, ràng buộc dữ liệu và pgvector distance |
| Policy và Call Brief | Conflict, confirmation queue, freshness, schema BTC, business-tool refresh và timeout fallback |
| Xóa memory | Transaction, retry, cách ly khách hàng và chặn replay lịch sử đã xóa |

Tests nằm trong [tests/](../tests/). Thiết kế giao tiếp và lưu trữ được mô tả tại
[Contracts v1](contracts.md), [Memory repository](memory_repository.md) và [Memory services](memory_services.md).
