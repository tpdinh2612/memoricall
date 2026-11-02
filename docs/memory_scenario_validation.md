# Memory — rà soát kịch bản, contract và kiểm chứng PostgreSQL

## Phạm vi và đầu ra

Schema máy đọc cho kịch bản full và contract Knowledge mới được bàn giao tại
[Schema kịch bản và phương án tích hợp RAG](scenario_schema_rag_handoff.md).
Các extension của authoring là annotation offline, chưa mở rộng FactKey runtime v1.

Đầu ra MEM03 gồm rà soát các trường hợp hội thoại, đề xuất cách lưu/truy xuất,
phản hồi yêu cầu viết kịch bản và JSON mẫu để review. Bộ bàn giao này bao phủ **20 scenario,
40 cuộc, 322 lượt** của nguồn synthetic tại commit `1e1f89a`.

- [Danh mục và khoảng trống từng scenario](../fixtures/mem003/scenario_catalog.json).
- [JSON mẫu bàn giao contract](../fixtures/mem003/memory_contract_examples.json).
- [Nguồn hội thoại](../fixtures/mem003/source_dialogues.json).
- [Đầu vào NLP giả lập và expected độc lập](../fixtures/mem003/dialogue_cases.json).
- [Kết quả kiểm chứng được lưu trong repo](../artifacts/mem003_verification.json).

JSON mẫu tách phần hợp contract runtime **v1.0**, trạng thái kỳ vọng chỉ dành evaluator và các
đề xuất mở rộng chưa có trong models. Đây là bản đề xuất review, chưa phải sign-off.

## Kết quả kiểm chứng local

Snapshot [mem003_verification.json](../artifacts/mem003_verification.json) ghi:

| Phạm vi | Kết quả |
|---|---|
| Dataset replay v1 | 20 scenario, 40 cuộc, 161 lượt khách; **548 checks đạt** |
| Core/supplemental sanity | 10 ca; **90 checks đạt** |
| Regression toàn thư mục tests | **201 passed, 0 failures/errors/skips** |
| Source accounting | Đủ 322 lượt; 24 lượt Advice lịch sử, 137 lời A chỉ giữ làm nguồn |
| Contract examples | Runtime v1 qua Pydantic; extension proposal và evaluator expectations tách riêng |

Lint/format các file bổ sung, schema drift và typecheck Memory/contracts/runner/tests đạt. Typecheck
không tham số trên toàn repo còn 27 lỗi ASR/tool có sẵn; snapshot này không xác nhận toàn repo typecheck sạch.

## Thiết kế lưu và truy xuất

| Dữ liệu | Nơi lưu / trường quan trọng | Quy tắc |
|---|---|---|
| Danh tính | Customer/IdentityMapping; local channel identity, verification/source | Resolve trước khi đọc hồ sơ; SĐT chung không xác định duy nhất một người |
| Phiên / nhu cầu | Session: namespace, session_id, channel, call_date, need_id | Cùng khách có thể có nhiều need; ngày nghiệp vụ tách giờ xử lý |
| Fact hiện hành | customer_id, scope_id, subject, key/value, validity, status, supersedes, source | Cùng binding mới supersede; giữ lịch sử và nguồn |
| Trạng thái cuộc gọi | Working: intent, pending, accepted facts, tool state, open items, revision | Cập nhật từng lượt; không đợi đóng phiên để handoff |
| Lịch sử | Episode: session/need, summary, outcome, fact refs, advice, open items | Không suy sự kiện thành công từ lời thoại agent |
| Lời tư vấn | Advice: SKU, giá lịch sử, ngày, session/turn | Không phải giá hiện hành, không tự trở thành sản phẩm khách đã chọn |
| Ràng buộc đề xuất | required/excluded features, budget operator, deadline, option components | Typed extensions; chưa gửi các key này vào CandidateFact v1 |
| Giá/đơn đề xuất | qty, price_type, attribution, tool reference, request vs result | Phân biệt đơn giá/tổng hàng/ship, lời khách/agent/tool và mong muốn/thành công |

Thứ tự retrieval: **namespace → identity resolved → customer → need/order → validity/freshness
→ episode/advice/open item liên quan**. Tra slot theo khóa có cấu trúc; vector nếu bổ sung vẫn cần
lọc quyền, customer/scope và hiệu lực. Index phục vụ identity `(namespace, kind, value)`, facts
`(namespace, customer_id, scope_id, subject, key, status)` và lịch sử theo customer/need/date cần
được đối chiếu migration hiện có trước khi bổ sung.

CandidateFact v1 hỗ trợ budget, room area, children, size, color, blocker, selected_product,
order_id và payment. Chỉ map SKU sang selected_product khi khách chọn rõ; phone đi identity local,
giá agent nói đi Advice. Customer order/payment bị held chờ chứng cứ nghiệp vụ. Phủ định/giả định
được giữ pending, chưa có nghĩa đã hỗ trợ typed exclusion. Không dùng `entities` tổng dialogue làm
snapshot khách vì có thể ghép giá món này với SKU món khác.

## Yêu cầu phản hồi cho bên viết kịch bản

1. Bổ sung metadata máy đọc: scenario/call/dialogue/date/channel, local identity reference,
   quan hệ cùng/khác khách và cùng/khác nhu cầu. Harness tạo ID/binding runtime; nhãn kỳ vọng không
   được dùng để thay bước identity/need resolution.
2. Mỗi thông tin có speaker/turn/source, certainty/polarity/subject; phân biệt mong muốn, lựa chọn,
   lời báo giá, lời khách khai và kết quả tool. Confidence trong fixture là minh họa, không phải
   điểm extraction đã đo. Không cần trường `update:true` hoặc `supersedes` từ NLP.
3. Tách script, annotation, input ASR thực và evaluator expectations. Không dùng câu A mẫu tương lai
   để sinh câu trả lời hoặc giả lập tool success. Cần sự kiện tool riêng cho race/đổi trạng thái.
4. Giữ ngày ngoại lệ: D27/D28 là 20→21/10; D29/D30 là 15→27/10; D11/D12 cùng 21/10 và cách 15 phút;
   D21/D22 và D43/D44 là 22→23/10. Giờ trong fixture này được đặt thủ công.
5. Kịch bản cần thêm sửa budget rõ cùng need, giả định/third-party, ba phiên và gọi+chat có identity.
   SC-11 là hai người dùng chung số, không tính như hai phiên cùng một khách; SC-04 là Zalo thoại,
   chưa thay được tập chat text. Split theo thread/scenario, không tách hai phiên vào train/test khác nhau.
6. Trước khi mở rộng full, chốt typed quantity/deadline/feature/options/request fields; không ép
   các thông tin đó thành blocker hoặc selected_product sai nghĩa. Đóng blocker cần mutation có nguồn,
   không chỉ bỏ khỏi summary.
7. SC-20 cần thống nhất basket và consent trade-in với bên tool: script báo tổng hàng 12.225.000
   cho ba AP-X, nhưng raw mock `qty=3` không basket trả 4.890.000/unit; với C031 tự chọn trade-in
   4.490.000/unit; truyền hai AP-X trong basket lại trả 2.445.000/unit. Nhân cả ba không ra ý nghĩa
   chỉ máy thứ hai giảm nửa giá. Giữ issue, không sửa nhãn/nguồn để làm test pass.

Audio HF revision `f4f9bdb` có 20 cuộc, 162 lượt và 5 cặp đủ hai phiên (~13 phút 18 giây).
Metadata có 8 lượt A/idx1 fail QC; QC chạy trước hiệu ứng/xuất file cuối. Cần final-audio ASR và
kiểm tra các từ khóa/SKU/mã đơn/phủ định; chưa suy lỗi thuộc TTS hay ASR nếu chưa nghe đối chiếu.
Các nhận xét này là phản hồi dữ liệu, không phải kết quả kiểm chứng audio của runner Memory.

## Cách đọc kết quả coverage

Suite `dataset` replay **161 lượt khách** ở đủ **40 cuộc**, kèm các lượt Advice biểu diễn được
bằng v1. Mọi lượt còn lại trong tổng 322 đều được ghi trong `turn_disposition`; lời A không được
dùng làm phản hồi agent chạy thật. Assert kiểm tra policy decisions, DB facts/history/pending,
intent cuối, episode, Advice theo nguồn, channel lưu trong DB và scoped retrieval.

Mỗi scenario có một trong ba trạng thái còn lại: `schema_extension_required`,
`external_integration_required`, `business_semantics_unresolved`. **Replay v1 đạt không phải
nghiệm thu toàn bộ tính năng của scenario.** Không có scenario nào được gắn nhãn full end-to-end
chỉ từ kết quả mock này. Chi tiết từng scenario nằm ở bảng và JSON bên dưới.

| Scenario | Cuộc | Nhận xét lưu/truy xuất | Yêu cầu chưa nghiệm thu |
|---|---|---|---|
| SC-01 | D05 / D06 | Giữ budget 5 triệu dù tư vấn máy 5,2 triệu; cần đóng blocker hỏi chồng. | blocker_resolution, required_features, callback_request, delivery_target, payment_request |
| SC-02 | D07 / D08 | Giữ mã đơn như lời khách chờ tool, không khẳng định đã chuyển máy. | verified_order_status, handoff_tool, receive_time_window, callback_tool |
| SC-03 | D09 / D10 | Size 42 chưa chắc chỉ pending; 43 được xác nhận; phí đổi khác chênh giá. | exchange_tool, fee_vs_variant_delta, cross_session_pending_resolution |
| SC-04 | D11 / D12 | Giữ phòng/children qua Zalo thoại → hotline; cần constraint khóa và xác minh kênh. | required_features, verified_channel_binding_workflow, payment_request, exact_address |
| SC-05 | D13 / D14 | Giá đối thủ không thành budget/quote shop; phụ thu khác phí cơ bản. | competitor_price_claim, policy_retrieval, shipping_surcharge, payment_request |
| SC-06 | D15 / D16 | Phone là identity local, không là profile fact; cần normalizer số đọc thiếu. | spoken_phone_normalizer, identity_confirmation_workflow, payment_request |
| SC-07 | D17 / D18 | Không đỏ không thành thích đỏ; scalar budget chưa giữ được toán tử dưới. | excluded_colors, budget_operator |
| SC-08 | D19 / D20 | Chưa rõ SKU phải held; xác nhận mới chọn; quantity còn thiếu. | quantity, payment_request |
| SC-09 | D21 / D22 | Không tự đặt khi giao trễ; deadline trước sáng 26/10 cần typed field. | delivery_deadline, purchase_request_status, delivery_tool |
| SC-10 | D23 / D24 | Không mua máy hâm khác hủy đơn máy hút sữa; hủy có điều kiện chờ tool. | conditional_cancellation, order_status_tool, handoff_tool |
| SC-11 | D25 / D26 | Hai người chung số: chưa resolve thì không đọc profile/seed history. | verified_shared_phone_disambiguation, channel_linking |
| SC-12 | D27 / D28 | Owned product khách khai khác lựa chọn mua mới; địa chỉ cũ cần freshness. | owned_product_claim, address_freshness, verified_exchange_history |
| SC-13 | D29 / D30 | Giữ size/màu; kiểm lại tồn kho/promo theo ngày 15→27/10. | variant_inventory_refresh, promotion_expiry_refresh |
| SC-14 | D31 / D32 | Thông tin người nhà đã dùng mã cần tool-state-change trước tạo đơn. | promo_race_event, duplicate_order_prevention |
| SC-15 | D33 / D34 | Claim 3.995.000 của khách khác niêm yết 7.990.000/sau giảm 7.690.000. | attributed_price_claim, quote_price_type, pricing_tool |
| SC-16 | D35 / D36 | Chọn hàng A nhưng địa chỉ B/chuyển khoản cần selection từng component. | option_components, delivery_target, payment_request |
| SC-17 | D37 / D38 | Budget 1 triệu FAN và 9 triệu GIFT cùng tồn tại; retrieval GIFT loại FAN. | budget_operator, recipient_and_purpose |
| SC-18 | D39 / D40 | Có trẻ chưa đủ biểu diễn bắt buộc khóa; đổi SKU vẫn cần kiểm constraint. | mandatory_feature_constraint, product_constraint_validation |
| SC-19 | D41 / D42 | 14/7/30 ngày thuộc phiên bản/loại quyền lợi khác nhau; không supersede chung. | policy_version_and_exception, restricted_content_guardrail |
| SC-20 | D43 / D44 | Tổng 3 máy khác đơn giá; không trade-in/tách đơn khi khách chưa đồng ý. | quantity, delivery_deadline, split_consent, trade_in_consent, basket_pricing_parity, quote_price_type |

SC-17 kiểm tra cả hai budget còn tồn tại khi audit và khi chỉ đọc scope quà tặng thì không trả
budget/episode quạt. SC-11 giữ cùng namespace giữa hai cuộc nhưng identity vẫn ambiguous: kiểm tra
chặn đọc/ghi nhầm, chưa chứng minh workflow xác minh Loan/Dung đã hoàn tất. Các case khác dùng
CRM identity có kiểm soát để cô lập policy; không tuyên bố runtime tự resolve được tác giả kịch bản.

## Chạy tái lập

Yêu cầu Python 3.12 theo `pyproject.toml`, môi trường Memory/dev (`uv sync --group dev`) và
PostgreSQL theo compose. Không cần model/dependency ASR để chạy suite này. Trong terminal tại root repo:

```powershell
docker compose up -d --wait
.\.venv\Scripts\python.exe -m scripts.run_mem003_sanity --suite dataset
.\.venv\Scripts\python.exe -m scripts.run_mem003_sanity --suite core
```

Output chi tiết mặc định: `reports/mem003_dataset.json` và `reports/mem003_core.json`; có thể
đổi đích bằng `--out`. Namespace mỗi case/run là UUID riêng, giữ giữa các phiên và lưu lại để audit;
runner không xóa/reset dữ liệu cũ. Các expected chỉ dùng so sánh sau xử lý, không cấp cho policy.

Regression với PostgreSQL (DSN dưới đây chỉ là cấu hình compose local):

```powershell
$env:TEST_DATABASE_URL = 'postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --junitxml reports/mem003_regression.xml
.\.venv\Scripts\python.exe -m ruff check --no-cache scripts/run_mem003_sanity.py scripts/summarize_mem003_validation.py tests/test_mem003_sanity.py
.\.venv\Scripts\python.exe -m scripts.generate_schemas --check
.\.venv\Scripts\python.exe -m pyright src/memory src/contracts scripts/run_mem003_sanity.py scripts/summarize_mem003_validation.py tests/test_mem003_sanity.py
.\.venv\Scripts\python.exe -m scripts.summarize_mem003_validation
```

Thiếu TEST_DATABASE_URL thì tests DB sẽ skip và không được tính là nghiệm thu PostgreSQL. Lỗi/failed
assertions xem trong report theo từng case/check. Raw reports thuộc output local được ignore;
`artifacts/mem003_verification.json` là snapshot tổng hợp chọn lọc để reviewer xem kết quả đã chạy,
không tự cập nhật khi chạy lẻ một lệnh.

## Trạng thái bàn giao

Đã có review đủ dataset, đề xuất lưu/truy xuất, phản hồi yêu cầu kịch bản, JSON mẫu trong repo và
bằng chứng chạy các phần v1 bằng PostgreSQL. Đây là gói đầu ra kỹ thuật của task meeting, sẵn sàng
cho provider/consumer review. Chưa có bằng chứng các thành viên đã xác nhận hoặc nhận phản hồi.

Các typed extensions, extractor thật, agent/harness/MCP, policy retrieval, business tools/race và
KPI full-baseline cần được triển khai/nghiệm thu theo phạm vi tương ứng. Review này không đổi
FactKey v1, không triển khai các extension bằng cách nhét key lạ vào model hoặc tự suy tool success.
