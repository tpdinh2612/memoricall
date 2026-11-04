# Đối chiếu hai tài liệu BTC bổ sung — 03/11/2026

Nguồn người dùng cung cấp: `data/btc/Q&A.md`, `data/btc/reference_eval (2).py`.
Giữ nguyên bytes, không thay `eval/reference_eval.py`, corpus policy hoặc nhãn QA.
Hash và probe tái lập bằng `python scripts/rag_btc_review.py`; kết quả ở
`artifacts/rag/btc-review-20261103/`. Đây là nguồn bổ sung để review thiết kế,
**không** ingest cả thư mục BTC vào retrieval hoặc đưa nội dung Q&A vào model.

## Quyết định từ nguồn mới

| Nội dung | Bằng chứng | Quyết định và giới hạn |
|---|---|---|
| COD đúng 10 triệu | Q&A câu 9: BTC chấp nhận cả `>` và `>=` | Đóng tranh chấp **chấm điểm ở biên**. Giữ công thức mock hiện có (`> 10 triệu` bị từ chối); `pricing.get_quote` là nguồn quyết định giao dịch. Không sửa wording BTC hoặc tự xác nhận COD bằng RAG. |
| Mã đơn do tool tạo | Q&A câu 10; `created_order_ids`, `args_match`, `task_success_rate` mới | Không bịa ID để khớp scenario. Khi làm R7 phải giữ `tool_calls[].result.order_id`, lấy từ cuộc trước cùng scenario. Không đổi agent/TSR trong R0–R5. |
| Tên tool/args | Q&A câu 2 | Giữ tên theo schema. Mentor đã góp ý nhưng chưa có quyết định cho phép đổi; không suy thành quyền rename. |
| Dữ liệu mô phỏng | Q&A Team 5 câu 3–5 | Mock là hợp lệ cho mô phỏng, nhưng phải ghi rõ mock; không cần tổng đài thật. Mock không có ngày ký nhận vẫn không chứng minh received_on. |
| PII dữ liệu giả | Q&A câu 6 | Vẫn che trước log/model ngoài. Không bỏ guard vì dữ liệu test là giả. |
| Entity ASR | Q&A câu 1; `wer_cer` mới | Có any-value và per-turn. Ghi handoff cho Vinh; không sửa dataset/ASR ở task RAG. |
| Q57/Q43 | Không có câu trả lời liên quan trong hai file | Giữ tranh chấp và provenance mở. Không lấy expected answer làm input. |

Đóng COD ở phạm vi scoring không đồng nghĩa mọi đoạn policy liên quan đã hết
khác biệt wording. Service trả `needs_clarification`, `pricing.get_quote` và
`COD_TRANSACTION_REQUIRES_TOOL` khi evidence mang điều kiện COD cần xác minh;
không ép `handoff_required` chỉ vì khác biệt biên BTC đã chấp nhận.

## Metric: tên giống nhau nhưng công thức khác nhau

AST của `rag_eval` trong hai phiên bản **giống nhau**. Các thay đổi nằm ở TSR
alias mã đơn và entity ASR, không phải một bản sửa RAG mới.

- BTC `recall@k`: tỷ lệ câu có **ít nhất một** relevant parent xuất hiện.
- Báo cáo R5 nội bộ `recall_at_k`: trung bình tỷ lệ relevant parents tìm được.
- `multi_hop_full_at_5`: phải đủ mọi relevant parent, không thay bằng any-hit.

R5 bổ sung `btc_any_hit_at_3/5`, giữ nguyên metric cũ, targets và báo cáo lịch sử.
Probe synthetic cho thấy tìm 1/2 mục = 100% any-hit nhưng 0% full multi-hop.
Script BTC bỏ câu thiếu result khỏi mẫu số retrieval: evaluator R5 giữ đủ
40 request, missing/error vẫn là thất bại. Chưa chạy 20 validation hoặc 60 QA.
Không đổi tên một chỉ số để hợp thức hóa gate cũ chưa đạt.

## Lỗi thật trong lượt triển khai này

Demo `live-46b6e658810c4a38b98e00be6e1f2f7c.json` đã dừng **exit 1** khi câu
“Thanh toán bao lâu?” lấy claim thời gian từ đoạn giữ đơn 3 ngày (VC-05), ghép
với đoạn phương thức thanh toán. Không trả answerable nhưng đã xuất evidence
sai phạm vi kèm yêu cầu tool, nên vẫn coi là lỗi service, không phải refusal đúng.
Giữ nguyên artifact thất bại. Bản sửa tiếp ràng buộc `payment_window`,
`refund_window`, `window` đổi trả theo đúng nghiệp vụ. Regression thêm candidate
giữ đơn/hoàn tiền đứng đầu để chặn việc mượn thời hạn của nghiệp vụ khác.
Kết quả chạy lại được ghi ở PROGRESS, không ghi đè run thất bại này.

## Sửa service theo nguồn, tách khỏi thay ranking

Policy `source-claims/2` vẫn dùng compiler/repository/retriever cũ. Hash code/config
đổi thì reingest corpus mới có chủ đích; model/space/tokenizer/lock không đổi.
Baseline dense 20/60, deadline 45000 ms giữ nguyên. Không migration mới.

- Phân biệt câu hướng dẫn chung có từ “đơn” với đơn cụ thể: dữ kiện caller vẫn
  chưa có provenance; câu hỏi đơn cụ thể thiếu ngày phải hỏi/tra tool.
- Kiểm các ý hỏi trong **body** đã kiểm nguồn; title mục chỉ giúp xác định phạm
  vi, không thay body làm bằng chứng claim. Chỉ chọn candidate bổ sung ý còn thiếu.
- Thời hạn hoàn tiền phải có claim hoàn tiền, không dùng bất kỳ chữ “ngày” nào.
  Có thể giữ nhiều parent để đủ ý hỏi rồi thêm related parents từ metadata.
- Scope còn kiểm từ nội dung ngoài từ giao tiếp; product/thuộc tính không có
  nguồn thì abstain. Không ánh xạ QID → source, không dùng nhãn trong runtime.
- Bổ sung các facet từ corpus cho vận chuyển, trả góp, giờ làm việc, bảo trì,
  quy trình xóa dữ liệu và một số thông số sản phẩm. Đây vẫn là matcher có giới
  hạn, **không** semantic entailment tổng quát hoặc bằng chứng toàn bộ coverage.
- Trace ghi policy revision, intent, required/covered claims và nguyên nhân thiếu
  coverage bằng mã cố định. Audit giữ ranking gốc; chỉ model_view an toàn là output
  cho provider tương lai. Không có responder hoặc answer LLM trong lần này.

## Các ranh giới không thay đổi

`knowledge/1.0` và bốn decisions giữ nguyên. Không thêm cờ caller tự xác nhận
provenance. Tạo đơn tiếp tục handoff theo contract; không dùng order.update thay
order.create. Tool trả lỗi/timeout không được xác nhận nghiệp vụ. Ngày hàng về
dự kiến dù đã qua vẫn không phải tồn kho. R4 service deadline và error path giữ.

Một adapter order có nguồn ký nhận và adapter catalog là điểm nối đúng cho R7.
Nguồn mới xác nhận được dùng mock, nhưng không bổ sung trường ngày nhận vào mock.
Vì vậy chưa có dữ kiện để đóng gate đó; không dựng business tool hoặc provider giả.

## Lệnh tái lập trong repo

```powershell
.venv/Scripts/python.exe scripts/rag_btc_review.py
.venv/Scripts/python.exe scripts/rag_r4_verify.py
.venv/Scripts/python.exe scripts/rag_r4_demo.py --ingest --failures --output-dir artifacts/rag/btc-review-20261103
.venv/Scripts/python.exe scripts/rag_r5_development.py
```

DB cần `RAG_DATABASE_URL`; runner test dùng `RAG_TEST_ADMIN_URL` cho DB UUID riêng.
Không reset DB/volume hoặc Memory. Model dùng cache đã pin, offline. Trạng thái và
run ID thực sau chạy xem PROGRESS; không coi lệnh được ghi ở đây là đã đạt.
