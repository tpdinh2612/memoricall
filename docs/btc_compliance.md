# Đối chiếu BTC cho MEM-001

Nguồn: gói BTC local và project_plan_sudo_code_2026.xlsx, Master Task Plan dòng 16,
Member 2 dòng 5, Integration identity contract INT-002 (khác task vertical slice INT-002).

| Yêu cầu / chuẩn | Cách đáp ứng trong task này |
|---|---|
| Customer/identity/session/fact có nguồn/hiệu lực/status/supersedes | Models v1, schema, migration và tests |
| Seed CRM/channel IDs | Import nguyên nghĩa, không sửa data nguồn; checksum manifest |
| SĐT chung C034/C035 | Hai hồ sơ riêng, ambiguous candidates, không lộ history |
| CallBrief schema BTC | Copy nguyên byte và giữ required fields; generator thuộc MEM-004 |
| Tools tên/args/kết quả BTC | Raw mock không sửa, kiểm tra raw ambiguous; registry thuộc AGT-002 |
| Scenario / evaluator labels | Không nạp ground truth/must_not_ask/success_if vào Memory |
| Trace/Handoff schemas BTC | Copy nguyên byte; xuất trace/handoff runtime ở task sau |
| Local PII và model/export boundary | Lookup local dùng raw identifier; CLI/report/model_view không xuất chúng |
| Full/baseline cùng điều kiện | Namespace/config isolation; baseline history API trả rỗng |
| PostgreSQL + pgvector | Migration bật extension; integration test thực thi vector distance |
| Ngày nghiệp vụ | Session.call_date lấy từ seed; không thay bằng ngày máy |

`scenario_format.md` là mô tả; `tools.schema.json` là danh mục contract mô tả (không phải schema object
JSON Schema tổng quát). Không đưa các file này vào validator rồi khẳng định đã validate tool/scenario.
Schema JSON chính thức CallBrief/Handoff/trace giữ nguyên; internal models/schema v1 bổ sung riêng.

Tests chạy trên seed synthetic BTC. Chỉ public subset cần cho task được đưa vào repo; xem manifest.
Dataset nguồn local bên ngoài repo không bị sửa. Không coi module identity là cơ chế xác thực người
thật; OTP/voiceprint không được triển khai hoặc tuyên bố ở task này.

Acceptance MEM-001 là model/schema + seed adapter + identity behavior + tests/evidence local.
Integration với module thật của Vinh/Phụng và sign-off PM-003 còn phải thực hiện khi bàn giao nhóm.
