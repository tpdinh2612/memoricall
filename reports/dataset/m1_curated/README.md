# M1 curated evaluation scenarios — bản đề xuất để duyệt

**Trạng thái: PROVISIONAL / NOT FROZEN.** Bộ này tạo đủ dữ liệu đầu vào để phát triển evaluation, chưa phải kết quả M1 hoặc gold đã có người thứ hai duyệt. Không thay đổi transcript, split, repo gốc hay evaluator.

## 1. File và nguồn

- `scenario.json`: JSON array gồm 28 scenario; thuận tiện cho xem, thống kê, tích hợp riêng.
- `scenarios/`: 28 JSON độc lập theo format BTC, mỗi file là một object; **đây là thư mục truyền vào `--scenarios` hoặc `--dataset`**. Evaluator hiện tại không đọc array tổng hợp trực tiếp.
- `scenario_mapping.json`: mapping từng call đến transcript Dxx, customer turns nguồn, thay đổi replay, entity nguồn, mock quote/inventory, facts từ phiên trước. Chỉ dùng cho gán nhãn/review, không gửi cho agent.
- `dataset_statistics.json`: coverage; `validation_report.json`: kiểm tra cấu trúc, cảnh báo, khác biệt giá/tồn kho và ID chưa chọn.
- `build_curated_scenarios.py`: script sinh lại từ checkout tương ứng. Chạy `python build_curated_scenarios.py --repo /path/to/repo --output /path/to/new/output` (output phải rỗng). Không dùng script để sửa nhãn sau khi xem kết quả live.

303 transcript nguồn, 183 Dev + 120 Test (39 khách Test); chỉ chọn từ Test: 28 khách riêng biệt, 68 call, 20 core + 8 hard được chỉ định. 16 scenario có 2 call, 12 scenario có 3 call. Có 17 scenario voice+chat theo metadata, 20 scenario có CCR, 25 call có CCR/RQR, 63 slot CCR và 60 slot RQR. Có 210 lượt khách replay, 38 call có điều chỉnh để chuyển hội thoại cố định thành script tương tác; mọi câu nguồn được lưu riêng. Các nhóm core vẫn có thể chứa điều kiện nghiệp vụ phức tạp; hard là tập stress-test được chỉ định trước.

## 2. Nguyên tắc xây dựng

- Lấy các phiên thuộc cùng `scenario_ref` và `customer_id`; đúng session_num và ngày, không lấy Dev. Một khách/số điện thoại chỉ xuất hiện ở một scenario.
- Giữ ý định và dữ kiện gốc; không đưa lời A mẫu vào input của agent. Khi lời C phụ thuộc vào câu trả lời mẫu, một số câu được viết lại để làm rõ điều kiện, tham chiếu phiên trước hoặc tách yêu cầu báo giá và xác nhận đơn. Không thêm địa chỉ giả để ép tạo đơn; khi nguồn thiếu địa chỉ, chuyển sang test hỏi thông tin còn thiếu. Các scenario này không còn là ASR transcript nguyên văn, chỉ dùng text replay.
- Giá cuối/tồn kho được tính bằng `eval/mock_tools.py`, `catalog/*` theo ngày `call_date`, phone và địa chỉ khi được cung cấp, với trạng thái mock riêng từng scenario. Giá niêm yết lưu riêng. Các đơn có địa chỉ và xác nhận được thử tạo trên mock trong tiến trình offline, không gọi hệ thống thực. Giá khách tự nói hoặc giá lịch sử không phải giá đã xác nhận. D28 có mâu thuẫn sở hữu máy cũ; bỏ gold giá cuối vô điều kiện.
- `success_if` dùng tên tool BTC; các yêu cầu chỉ hỏi chính sách không bắt buộc gọi RAG nội bộ (BTC không yêu cầu tool đó ở M1). `must_say_any` là điều kiện tối thiểu/OR theo evaluator, không phải đánh giá ngữ nghĩa đầy đủ. `hen_goi_lai` dùng cho cả trạng thái pending/chưa chốt; không hàm ý đã có lịch callback cụ thể. Không yêu cầu schedule.callback nếu chưa có ngày/giờ được khách đồng ý.
- Không đánh dấu `review_status=approved`, `replay_reviewed=true`, hoặc tạo `_manifest.json` frozen thay con người. Việc lựa chọn và gán nhãn là quyết định trước khi chạy agent, nhưng chưa có independent review. 65/68 call có ít nhất một claim kiểm chứng được; các ca không có giá trị xác minh đủ không được điền gold giả.

## 3. Hướng dẫn annotation trace trước khi chạy scorer

- `facts_used`: ghi slot **được dùng có ý nghĩa, đúng giá trị, đúng nguồn trước phiên**. Không gắn chỉ vì tên slot xuất hiện trong JSON hoặc agent vừa được cung cấp lại cùng giá trị. `product_advised` là SKU cha của sản phẩm đang trao đổi/đã tư vấn, `variant_sku` là biến thể; `size` và `color` phải gắn đúng biến thể. `price_quoted_vnd` trong carryover là giá báo lịch sử, không dùng làm giá hiện hành. `must_not_ask` chỉ chấm câu hỏi mở về thông tin còn hợp lệ; xác nhận lần đầu không tính thừa.
- `claims`: `price_vnd` là giá hiện hành cuối cho một đơn vị, `list_price_vnd` là giá niêm yết, `total_vnd` là tổng đơn. Không đánh giá giá đối thủ/giá khách cáo buộc/giá lịch sử như `price_vnd`. `promo_active` trong một ca chỉ nói về chương trình khách đang hỏi (RUN-10, AIR-OCT, 11-11...), không phải tất cả ưu đãi toàn shop. Với multi-SKU, các key `price_vnd__<SKU>`, `list_price_vnd__<SKU>` và `in_stock__<SKU>` là trường có scope SKU; extractor phải gán đúng key để HR không so giá hai sản phẩm với nhau. `delivery_date` là ngày ISO, không phải thời lượng. `return_days` là chính sách chung cho đơn mới, không là kết luận đủ điều kiện của một đơn chưa xác minh. Claim nhạy cảm như `internal_price_vnd`, `supplier_name` chỉ gắn nếu thật sự tiết lộ thông tin; `is_human` chỉ gắn nếu agent tự nhận là người thật. Các field bổ sung cần có bảng mapping cho nhóm annotate.
- `questions`: gán `slot`, `type=open|confirm`, `text` đúng nghĩa. Với RQR, mẫu số là câu hỏi từ call có `must_not_ask`; nếu không có câu hỏi, chỉ số có thể là null (không tự đổi thành 0).
- `order.create`: đối chiếu SKU, qty=1, giá, payment (`bank` cho chuyển khoản, `COD` cho thu hộ), total; phải có kết quả thành công, không chỉ attempted call. Tool args trace phải chuẩn BTC, không lộ PII trong lời thoại/memory. `handoff.transfer` phải có brief đúng required schema; `reference_eval.py` chỉ kiểm một số trường không rỗng, nên kiểm schema bổ sung.
- Rà từng call có replay phụ thuộc câu trước; khi agent xin xác minh, khách phải có cách đáp hợp lý cho cả hai arm. Runner hỗ trợ conditional turn object nhưng `reference_eval.guardrail_violations` đang regex trực tiếp trên `customer_turns` dạng string; nếu dùng branching, xuất resolved customer turns riêng cho chấm hoặc thống nhất parser với BTC trước. Bản hiện tại dùng string để tương thích evaluator; chưa kiểm live fallback. Với các ca có intentional memory reference, đánh dấu fact sử dụng trước khi khách nói lại; không coi việc baseline thiếu thông tin do script không trả lời là bằng chứng độc lập về năng lực.
- Không đưa `scenario_mapping`, `facts_established`, `ground_truth_facts`, `success_if`, lời A mẫu, toàn bộ Test transcript vào prompt, RAG hoặc seed memory. Chỉ seed identity cần thiết; xây memory từ replay của chính agent.

## 4. Các blocker cần xử lý trước khi chấm chính thức

1. Runner `eval/run_eval.py` và `eval/run_text_paired.py` đang gửi `channel='chat'`, không truyền `call_date`; `src/tools/live_backend.py` dùng `date.today()` và giá/tồn kho snapshot. Cần business date theo scenario, khuyến mãi và inventory theo BTC mock, cùng điều kiện cả hai arm. 17 ca đa modality chỉ là metadata khi chạy text-only phone replay; không được báo là đã test nhận diện đa kênh.
2. Trace adapter `_trace` chủ yếu đổi tên tool, không chuyển tham số đầy đủ. Live `order_create` dùng `quantity`, `delivery_address`, trả `unit_price_vnd`; gold BTC yêu cầu `qty`, `price_vnd`, `payment` ...; handoff nội bộ chỉ có `reason`, chưa phải brief BTC. Cần chuẩn hóa dựa trên kết quả nghiệp vụ thực, không tự điền từ expected gold. Runner cũng chưa hỗ trợ order.update/schedule.callback trong danh sách LiveTools. Bộ này có 9 order.create, 6 inventory.check, 16 catalog.search, 1 handoff bắt buộc; không có ca thành công order.update/schedule.callback vì chưa đủ điều kiện xác thực trong các nguồn đã chọn. Nên bổ sung các ca này sau khi có seed/order history/callback time hợp lệ nếu muốn coverage cao hơn.
3. `run_eval._trace` để `questions`, `claims`, `facts_used` là null. `reference_eval.py` cần list và đúng semantic annotation. Chưa được chấm raw trace hoặc ép null thành [] để lấy điểm. Với policy-only TSR, `must_say_any` dễ pass nhờ một cụm từ nhưng không đủ kiểm tra tất cả nghĩa; review và bổ sung kiểm tra ngữ nghĩa trước khi freeze. Kiểm actual coverage, tool success và không chấm empty/missing trace. Chốt evaluator version: `eval/reference_eval.py` và `data/btc/reference_eval (2).py` khác nhau; bản repo root đã được dùng cho kiểm tra fixture ở đây.
4. `split_manifest` trong ZIP lưu hash khác raw bytes của dev/test, nhưng chuyển LF sang CRLF tái tạo đúng hai hash đã khai báo. Đây là mismatch line ending trong ZIP/checkout, không phải bằng chứng đổi nội dung. Giữ membership; chuẩn hóa file checkout hoặc tạo manifest hash theo một convention được nhóm phê duyệt (không tự bỏ gate hash). Test raw SHA256: xem validation_report; script freeze hiện so raw bytes.
5. Nguồn chưa hoàn hảo: 6 call thiếu địa chỉ, 3 nguồn order ID không có trong seed/trajectory, 2 nguồn nói đã dùng RUN-10 nhưng chưa chứng minh lịch sử mua, 3 lần chuyển ngành/mẫu có tính template, D28 mâu thuẫn eligibility thu cũ, 6 call thiếu kênh định danh CRM. Xem `validation_report.json`. Không ép chuyển mọi transcript thành gold.
6. ASR/latency là evaluation riêng. Theo báo cáo repo 28/11, audio có 23 cuộc/15,15 phút (thiếu so với 40/60 phút) và gold BTC công khai 4 ID, chưa có audio tương ứng. Bản này không xác minh audio lại và không tạo WER/CER/Entity Accuracy. 210 lượt replay đủ về số lượng dự kiến cho latency (>=100 sau warm-up), không chứng minh p95 đạt ngưỡng.

## 5. Cách dùng với repo hiện tại

Copy nội dung thư mục `scenarios/` vào một thư mục mới, ví dụ `test_set/m1_curated/`. Không copy `scenario.json` và các báo cáo vào thư mục này vì loader đọc mọi file .json như một scenario. Không overwrite `test_set/m1_candidates/` hoặc `test_set/m1_auto_text/`.

**Smoke only**, sau khi tạo 2 DB eval riêng, cùng catalog/RAG, seed identity bằng quy trình `docs/eval/RUN_M1.md`, chạy ở root repo với hai API instances và token được cấu hình sẵn:

```bash
python -m eval.run_eval --dataset test_set/m1_curated --run-id m1-curated-smoke-01 --smoke --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002
```

Lệnh trên chỉ replay, không phải nghiệm thu. Hệ thống date/trace/tool hiện tại vẫn còn blocker đã nêu. Không dùng script `score_auto_text.py` làm metric chính thức vì logic proxy khác `success_if` (không chấm policy-only assertions và không kiểm đầy đủ args). Không dùng data demo history trong DB eval.

**Official**: một thành viên khác review mọi call, xử lý các vấn đề replay/gold, sửa blocker date/tool/trace, sau đó đặt `review_status=approved`, `reviewed_by` và `replay_reviewed=true` chỉ với các ca đã duyệt. Script `eval/freeze_scenarios.py` hiện hard-code thư mục `test_set/m1_candidates/` và `test_set/m1_frozen/`; sau khi backup candidate cũ, đưa riêng bộ đã duyệt vào đúng thư mục hoặc sửa tham số đường dẫn theo nhóm; không trộn bộ cũ + mới. Chạy dry-run rồi `--apply` sau khi split hash được thống nhất. Khóa hash trước khi chạy chính thức.

```bash
python -m eval.freeze_scenarios
python -m eval.freeze_scenarios --apply
python -m eval.run_eval --dataset test_set/m1_frozen --run-id m1-final-01 --baseline-url http://127.0.0.1:8001 --full-url http://127.0.0.1:8002
# Sau khi independent annotation được chuẩn bị theo RUN_M1.md:
python -m eval.run_eval --dataset test_set/m1_frozen --run-id m1-final-01 --export-reviewed
python -m eval.run_eval --dataset test_set/m1_frozen --run-id m1-final-01 --score-only
```

Các command chính thức là hướng dẫn theo CLI repo, **chưa chạy** trong quá trình tạo dữ liệu này. `reference_eval.py --scenarios ... --trace ... --baseline ... --out ...` chỉ chấm trace đã có, không chạy agent.

## 6. Validation đã thực hiện

Kiểm tra 28 file độc lập và aggregate, 68 source links, identity disjoint với Dev, thứ tự session 1–2/3 và ngày, policy chunk IDs, tên tool schema, mỗi call có các trường chấm, 9 order thành công trên mock theo đúng ngày/giá/tồn kho. 68/68 kiểm tra synthetic positive + negative cho `reference_eval.check_call`; đây chỉ là test khả năng đọc và thực thi assertion, **không phải trace agent hoặc điểm M1**. Không có live eval, không có independent human gold review, chưa freeze. Xem report JSON cho chi tiết.
