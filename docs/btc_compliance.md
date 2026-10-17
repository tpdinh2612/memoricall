# Đối chiếu yêu cầu BTC — Memory và contracts

Tài liệu tổng hợp yêu cầu, cách triển khai và bằng chứng kiểm chứng của
**MEM-001, PM-003 và MEM-002**. Evidence MEM-001 giữ tại mốc **16/10/2026**;
contracts/store có báo cáo riêng.

## Nguồn yêu cầu

- project_plan_sudo_code_2026.xlsx: Master Task Plan dòng 16, Member 2 dòng 5,
  Integration & API Contracts — contract identity INT-002.
- Biên bản họp 15/10/2026: lựa chọn database phù hợp và ingest dữ liệu dựa trên mẫu/chuẩn BTC.
- [README dữ liệu BTC](../data/btc/README.md), [điều chỉnh đề](../data/btc/DIEU-CHINH-DE.md)
  và [giải đáp mentor](../data/btc/GIAI-DAP-MENTOR.md).

Contract identity INT-002 và task vertical slice INT-002 là hai mục riêng trong workbook.
Kế hoạch và biên bản họp là nguồn quản lý dự án, không nằm trong subset BTC của repository.

## Đối chiếu triển khai

| Yêu cầu / chuẩn | Triển khai và phạm vi |
|---|---|
| Customer/identity/session/fact có nguồn/hiệu lực/status/supersedes | Models v1, schema, migration và tests |
| Seed CRM/channel IDs | Import nguyên nghĩa, không sửa data nguồn; checksum manifest |
| SĐT chung C034/C035 | Hai hồ sơ riêng, ambiguous candidates, không lộ history |
| CallBrief schema BTC | Copy nguyên byte và giữ required fields; generator thuộc MEM-004 |
| Tools tên/args/kết quả BTC | Raw mock không sửa, kiểm tra raw ambiguous; registry thuộc AGT-002 |
| Scenario / evaluator labels | Ground truth/must_not_ask/success_if tách khỏi runtime Memory |
| Trace/Handoff schemas BTC | Copy nguyên byte; xuất trace/handoff runtime ở task sau |
| Local PII và model/export boundary | Lookup local dùng raw identifier; CLI/report/model_view không xuất chúng |
| Full/baseline cùng điều kiện | Namespace/config isolation; baseline history API trả rỗng |
| PostgreSQL + pgvector | Migration bật extension; integration test thực thi vector distance |
| Ngày nghiệp vụ | Session.call_date lấy từ seed; không thay bằng ngày máy |
| Working mỗi lượt | Observation event persist ngay; get snapshot cho handoff |
| Profile/Episodic có nguồn | Fact projection theo scope/as_of; Episode giữ session/turn hoặc seed ref |
| Set/get/list/supersede | Repository có primitive, atomic revision/receipt/audit và retract |
| Contract-first fixtures | StructuredConversation/MemoryEvent/FactCommand/WriteAck, flow hai phiên, negative cases |
| BTC output schemas | Validate samples CallBrief/Handoff/trace bằng bản gốc; trace_writes chỉ xuất mutation thật |

Các đầu ra chính nằm tại [models.py](../src/memory/models.py),
[memory_record.schema.json](../schemas/memory_record.schema.json),
[seed_adapter.py](../src/memory/seed_adapter.py) và
[SQL migration](../migrations/0001_memory_identity.sql).

## Bảo toàn schema và dữ liệu nguồn

Các file BTC được giữ nguyên byte và kiểm tra bằng [SHA-256 manifest](../data/btc/SOURCE_MANIFEST.json).
Git attributes bảo toàn line endings của dữ liệu nguồn. Internal models/schema v1 được lưu riêng;
CallBrief schema mô tả output brief, không phải schema bảng database Memory.

`scenario_format.md` là tài liệu mô tả format; `tools.schema.json` là danh mục contract tool dạng mô tả.
Hai nguồn này không phải JSON Schema object tổng quát. Phạm vi kiểm chứng MEM-001 không bao gồm
validation toàn bộ tool/scenario runtime. Các schema CallBrief/Handoff/trace giữ nguyên bản BTC.

Database sử dụng **PostgreSQL + pgvector**. Kết quả ingest gồm **50 customers, 92 identity mappings
và 3 historical sessions**. Adapter giữ summary dưới dạng lịch sử có nguồn; số fact suy diễn bằng 0.

## Identity và ranh giới dữ liệu

Tests sử dụng seed synthetic của BTC. Repository chứa subset dữ liệu phục vụ MEM-001; audio,
policy corpus, public scenarios và reference evaluator đầy đủ chưa nằm trong subset này.

Raw identifiers phục vụ lookup local. CLI, model_view và báo cáo kiểm chứng không xuất raw identifiers,
lịch sử ứng viên hoặc DSN. Identity chưa rõ trả history rỗng; baseline lookup customer vẫn hoạt động
nhưng không nhận history xuyên phiên qua API seed_history.

Nhận diện seed phục vụ môi trường mô phỏng, chưa bao gồm authentication người dùng, OTP/voiceprint
hoặc session binding đầy đủ của lớp tích hợp.

## Kết quả kiểm chứng và phạm vi bàn giao

[Báo cáo MEM-001](../reports/mem001_verification.json) tại mốc 16/10/2026:

| Kiểm tra | Kết quả |
|---|---|
| Ruff lint và format | Pass |
| Pyright cho src/ | Pass |
| Schema drift | Pass |
| Unit và PostgreSQL integration tests | 71 pass, 0 failure/error/skip |
| Import lặp | Duplicate, không tăng số record |
| C034/C035 chung SĐT | Ambiguous, history count bằng 0 |
| pgvector | Extension hoạt động; vector distance test pass |

Các kết quả xác nhận model/schema, seed adapter và identity behavior trong phạm vi MEM-001.
PM-003/MEM-002 bổ sung ba lớp store, contracts, binding, transaction và fixtures. Evidence mới nằm
tại [PM-003](../reports/pm003_verification.json) và [MEM-002](../reports/mem002_verification.json),
gồm regression MEM-001 và PostgreSQL tests. Chi tiết: [contracts](contracts.md),
[repository](memory_repository.md). Review contract của Vinh/Phụng Đình và tích hợp NLP/harness thật
đang chờ xác nhận. Update policy tự động, Call Brief latency, MCP transport và KPI toàn hệ thống
thuộc các mốc tiếp theo.
