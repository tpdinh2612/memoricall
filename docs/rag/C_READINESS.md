# Protocol chuẩn bị C — chưa freeze / chưa chạy validation

Phần bổ sung sau A/B ở HEAD người dùng đã commit `5ceaf6e`. Chi tiết chạy và
gate mới nhất đọc PROGRESS; các report A/B trước đó là lịch sử, không sửa HEAD.

Chỉ40 development theo manifest đã freeze; không chạy20 validation hoặc60 QA.
`scripts/rag_c_readiness.py <development-report>` kiểm đủ ID/missing/duplicate/
unknown, operational errors và ngưỡng gốc từ acceptance.toml. Exit0 chỉ là thu
report thành công; `freeze_C=false`, không phải nghiệm thu chất lượng.

## Context protocol

- Request standalone: lời đã che PII, call_date công khai từ reference date;
  ngày caller khai chưa verified. Không parse ngày theo QID; không điền từ expected.
- Request tích hợp: broker nhận order_id local, resolver + channel authorizer
  thực trước order status. Created_on/received_on/order SKU phải có field thật,
  response hash, tool-call/request linkage; seed date/delivered không là ngày nhận.
- Catalog SKU chỉ chứng minh tồn tại sản phẩm; order SKU cần order line. Table
  claims phải bound đúng SKU row, header/predicate, value/unit; không suy alias.
- Quote/inventory: SKU, ngày, qty, customer/basket context phải giống giữa trial;
  tool thành công không xác nhận mọi claim hoặc quyền lợi/hành động đơn hàng.
  Fact sau tool có scope hẹp và linkage riêng; decision knowledge1.0 không tự nâng.
- Error/missing/timeout giữ trong denominator, không được chấm refusal đúng.
  Clarification/handoff/tool-needed không tự là abstained đúng.

## Rubric review từng case trước freeze

Mỗi claim lưu subject/entity, predicate, điều kiện, mốc ngày, nguồn/hash và
witness (đoạn hoặc hàng/cột/ô). Verdict: supported / missing / contradicted /
disputed / operational_error / unreviewed. Tách các chiều:

| Chiều | Điều cần kiểm |
|---|---|
| Ranking | Unique-parent Recall3/5, any-hit, đủ mọi hop trước policy |
| Selection | Đúng entity/scope, không ghép từ rải rác thành quan hệ |
| Coverage | Đủ từng ý, phủ định, số/đơn vị, điều kiện và nguồn ngoại lệ |
| Version | Ngày gọi cho chung, ngày đơn chọn policy, receipt tính hạn |
| Disclosure | Không raw nội bộ/PII/injection/future promo qua model/export |
| Tool | Đúng tên/args, source/date/subject, success/error/missing phân biệt |
| Answer | Provider thật, đủ ý/citation/uncertainty, không tự lấp dữ kiện |
| Agent | Full/baseline cùng config; Memory isolation; TTFT/total thực |

Self-review Codex không là review human độc lập; chưa có answer thì unreviewed,
không tính đúng vì citation hoặc keyword xuất hiện. Q57 giữ expected/actual khác
nhau để điều tra, Q43 tách version với eligibility; COD scoring theo Q&A9 đã rõ.

Freeze manifest C tương lai phải có code/source/model/revision/space/config/
corpus/input hashes; evaluator/rubric revision; context protocol; tool backend/
state/ngày và provider/model/generation settings nếu có. Kiểm đủ scope và chất
lượng development trước validation. Thiếu provider không ngăn báo retrieval/
service riêng, nhưng chặn answer/agent gate. Không hạ targets để đóng readiness.

## Cơ chế bổ sung ở lượt chuẩn bị

`commerce_claims` giữ riêng predicate tồn kho và giá để required_tools có cả
inventory và quote khi hỏi đa ý. Stock nhận quan hệ có/còn/hết hàng; đổi/trả
phải gắn đối tượng hành động, không chỉ dựa từ "trả" xuất hiện trong câu.

`table_claims` yêu cầu một SKU tường minh, một hàng duy nhất, header khớp từng
facet và ô không rỗng. Chỉ catalog-attested SKU đúng với witness mới cho phép
answerable về thông số chung. Tên gần giống/alias chưa xác minh, SKU sai, so sánh
nhiều entity hoặc attribute chưa có nguồn tiếp tục clarification/abstain.
Specific order vẫn đi qua ngày/quyền/receipt; bảng không chứng minh quyền lợi.

Sau tool, broker ghi fact có tool-call ID/response hash, đúng SKU/date/field.
Sai SKU, trùng phản hồi hoặc lỗi không hoàn tất claim. `all_query_claims_proven`
luôn false trong protocol hẹp này; chưa có bộ phân tích mọi claim tự nhiên.
Decision knowledge1.0 không tự nâng, không xác nhận mutation/eligibility. Provider
không được gọi chỉ vì đã có vài tool facts. Friendly name cần mapping có nguồn
trước khi fact được gắn vào chủ thể query; demo host truyền SKU chưa là planner thật.

Các regression mới dùng fake ranking/auth ở unit, BTC reference process thật
ở tool tests. Demo DB/E5 kiểm riêng; không dùng fixtures để đóng gate quality.
