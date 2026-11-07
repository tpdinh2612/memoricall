# Protocol chuẩn bị C — chưa freeze / chưa chạy validation

**Lượt tiếp nối 07/11, policy9:** đã sửa phạm vi các lần nhắc sản phẩm và ưu tiên
nguồn chủ thể trước offers bổ sung;17ca DB/E5 có bằng chứng cải thiện ngoài QA.
`development-ef6b17a6d39148e1b1a49824a84df8e4.json`:40dev/mode,0errors, toàn bộ
model_view bằng build8 sau kiểm nguồn lại. Evidence Recall@5=67,95%, full6/8,
best raw RRF87,18% vẫn dưới target. Không nhận diện được tên mơ hồ thành claim đủ.
Readiness `readiness-b07857602752477e882c11ef39344999.json` giữ freeze_C=false.
Regression/tool evidence cuối và hashes ở PROGRESS. Answer/provider/auth/receipt
thật còn mở; chưa chạy validation/C/D. Các mốc dưới là lịch sử.

**Build8 07/11:** [DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md): evidence Recall@5=67,95%, full evidence6/8; ranking giữ nguyên, best RRF87,18% vẫn dưới target.446regression, DB/E5/tools và source checks đã chạy; freeze_C=false. Readiness `readiness-0718aaca58c04cc3b419526a6539ea2c.json`. Các số64,10%/5/8 bên dưới là mốc trước.

**Mốc mới nhất 07/11:** [DEVELOPMENT_COMMERCE](DEVELOPMENT_COMMERCE.md). Đã kiểm
promotion/date, quote linkage và live RRF. Dense evidence R@5=64,10%, full5/8;
best raw RRF75,64/87,18/75 dưới targets80/90/80. Default vẫn dense. Collector
`readiness-66f5fb50a46f420cbc5b4186a5012ab1.json` và checks kỹ thuật mới giữ
freeze_C=false.418tests không thay review semantic/answer. Mốc dưới là lịch sử.

Điều kiện đề nghị freeze C theo phạm vi:

| Scope | Sẵn sàng hiện tại | Điều kiện còn lại |
|---|---|---|
| Retrieval | Chạy/replay được; chưa freeze | Config được chọn đạt targets hoặc có quyết định phạm vi đánh giá rõ; không hạ target, không tune validation |
| Service | Guardrails đã kiểm trong ca có bằng chứng | Review đủ claim/entity/multi-hop và conditional decisions; context protocol ổn định, không lỗi an toàn đã biết |
| Answer | Chưa có provider | Provider/model/config thật và rubric/citation/uncertainty; không gọi evidence-only là answer |
| Agent | Đầu nối có, chưa nghiệm thu | Authorization, receipt nguồn thật khi cần, full/baseline Memory và telemetry thực |

Trước validation phải pin code/source/auxiliary sources/corpus/model/config/tool
backend/context/evaluator/rubric. Thiếu provider không bắt dừng phát triển hoặc
đo retrieval/service, nhưng không được lấp answer gate. Chưa tự mở validation
chỉ vì đã có adapter hoặc số tests cao; cần lệnh C và readiness đúng phạm vi.

**Cập nhật 07/11:** [DEVELOPMENT_GUIDANCE.md](DEVELOPMENT_GUIDANCE.md): raw ranking
chưa đạt targets, evidence full multi-hop4/8; conditional guidance không là đủ
mọi claim. Readiness `readiness-25a49a0352944679982f5b446f8c036e.json` vẫn
freeze_C=false. Provider/auth/receipt thiếu nguồn thật; không mở20validation.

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
