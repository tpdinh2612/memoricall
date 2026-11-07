# A/B: liên kết sản phẩm với nguồn — 07/11/2026

Tiếp tục phần RAG độc lập của Minh Anh, không chạy C/D hoặc validation. Giữ
knowledge/1.0, bốn decisions, dense 20/60 và deadline 45000ms. Provider thật chưa
có; mọi output trong đợt này là evidence/tool output, không phải answer LLM.
Trạng thái và artifact cuối xem [PROGRESS](PROGRESS.md).

## Cơ chế đã sửa

`subjects.py` dùng chung bộ giải tên/SKU vốn có ở broker; broker vẫn gọi
`catalog.search` và attestation khi cần context tool. Compiler kiểm bytes/hash
`catalog/products.json` như nguồn phụ có version. JSON catalog không được ingest
thành evidence hoặc đưa nguyên bản vào model. Tên giống nhau giữa máy và phụ kiện
vẫn mơ hồ; không tự chọn máy, bỏ version hoặc đoán tên viết tắt.

Liên kết sản phẩm với đoạn nguồn có hai dạng: SKU ở cột đầu bảng, hoặc metadata
được review cho bảng không có SKU. Sáu liên kết thuộc bảng size giày/áo dùng tên
RunLite 1/2 Pro, Urban Classic, HikePro, Windbreak, Warmly có trong cả nguồn và
catalog. Anchor phải tồn tại nguyên văn; nguồn/hash thay đổi thì compiler fail.
Đây là quan hệ sản phẩm–mục tài liệu, **không chứng minh một ô bất kỳ trả lời đúng
claim**, không là quan hệ query/QID–đáp án. Metadata và schema contract giữ riêng.

Khi kết quả còn cần quote/inventory, service có thể bổ sung context từ những
liên kết này trong budget. Chương trình được nối bằng `applies_to` SKU/category
thật rồi tìm parent đã được review; mọi chương trình được nhắc trong parent phải
đang hiệu lực. Không tự kết luận sở hữu máy cũ, đủ số lượng, đủ điều kiện quà hoặc
đã áp khuyến mãi. Ngày tạo đơn vẫn quyết định quyền giữ giá; ngày gọi chỉ cho phép
công bố hướng dẫn hiện tại. Rule tương lai/hết hạn và raw nội bộ vẫn bị chặn.

Ranking/audit và request/context không bị viết lại. Khi bổ sung sau lọc, đếm ID
đã xét duy nhất; ngừng quét thêm khi đã đủ claim của hướng dẫn để dành budget cho
nguồn liên quan. Không tăng candidate 20/expanded 60 hoặc thay top_k. Thiếu slot
chứa cả mục và ngoại lệ thì không thêm một phần nhóm đó.

Giữ tối đa một child cho mỗi parent ở đường lựa chọn hiện có. Một child chứa SKU
này không chứng minh child của SKU khác đã được cung cấp: trace và warnings ghi
`PRODUCT_CONTEXT_PARTIAL`. `all_query_claims_proven=false`; quyết định và
`required_tools` không được nâng chỉ vì đã thêm được context.

Với thông số bảng đã bind SKU, kiểm scope bằng đúng hàng và những cột đang hỏi,
không dùng tất cả ô trong chunk để làm chứng cho số/thuộc tính của sản phẩm đó.
Ví dụ con số thuộc hàng AP-X không chứng minh độ ồn của AP-Y. Matcher vẫn hữu hạn,
không phải bộ suy luận phủ định/so sánh tổng quát; ca ngoài phạm vi giữ abstain hoặc
clarification. Không tăng stop words để ép câu development qua scope.

## Ranh giới đã giữ

- Catalog nhận diện sản phẩm công khai, không xác minh SKU của đơn hoặc quyền
  truy cập đơn. `sku_refs` do caller gửi không trở thành field đã xác minh.
- `GroundedResponder` vẫn chặn generation khi decision chưa answerable. Không
  dùng giá ví dụ trong policy để thay một quote thực; không có fake LLM demo.
- Giỏ quote vẫn là 1–2 SKU tường minh, qty=1 mỗi SKU. Tổng quan sát từ các quote
  có linkage không được gọi là checkout hoặc bằng chứng đủ mọi claim.
- Source/context mismatch, error và timeout vẫn là lỗi vận hành, không tính là
  một refusal đúng. Migration 0001..0005, Memory, BTC/catalog/labels không sửa.
- Code/config đổi làm corpus_version đổi có chủ đích; snapshots cũ giữ lại.
  Cùng model/space không cho phép dùng lẫn corpus. Embedding input được so hash.

## Phần còn thiếu và readiness

### Lượt tiếp nối: phạm vi từng lần nhắc sản phẩm

Policy `bound-claims/9` sửa resolver dùng chung theo span xuất hiện: xét mọi lần
nhắc, chỉ bỏ alias ngắn nếu bị tên dài bao phủ ngay tại cùng vị trí. Mỗi cụm danh
từ sau dấu phân cách hoặc liên từ phối hợp có phạm vi loại sản phẩm riêng. Vì vậy
“máy lọc không khí AirPure X và áo Warmly” không mất áo chỉ vì đầu câu có máy.
“AirPure Pro và màng lọc thay thế AirPure Pro” vẫn mơ hồ ở lần nhắc đầu; tên đầy
đủ ở vế sau không được dùng để xác minh vế trước. Quan hệ “màng lọc cho AirPure Y”
vẫn không chứng minh khách đang hỏi về chính máy AirPure Y.

Không tăng danh sách từ bỏ qua, không đổi ranking hay suy claim từ việc giải tên.
Giữ nguyên decision/tools, cảnh báo partial context, `all_query_claims_proven=false`.
Demo draft build9 phát hiện các gợi ý khuyến mãi chiếm budget trước nguồn của
sản phẩm thứ hai. Bản sửa giữ guidance bắt buộc đã chọn, sau đó ưu tiên nguồn
của các chủ thể khách đã nêu, cuối cùng mới bổ sung offers có liên kết nguồn.
Không nới top_k/candidate budget, không bỏ nhóm related parents để nhét thêm.
Regression có fake ranking; demo DB/E5 mới có cả các câu đa sản phẩm ngoài QA.
Lỗi format regex ở build8 đã được sửa; code/config đổi phải tạo corpus mới,
không dùng kết quả build8 làm bằng chứng cho bytes hiện tại. Xem bản ghi build9
và artifact cuối trong PROGRESS.

### Gate còn mở

Các liên kết mới giảm thiếu context, chưa giải quyết ranking dưới target. Tên
mơ hồ giữa sản phẩm/phụ kiện, multi-entity có cấu trúc chưa hỗ trợ, các điều kiện
cá nhân và phần arithmetic checkout vẫn phải được xử lý rõ. Q27/Q57 chưa có đủ
liên kết/diễn giải standalone; Q57 vẫn giữ bất nhất tổng tham chiếu. Q43 không có
ngày nhận để kết luận thời hạn. Không sửa expected hoặc lấy nhãn điền context.

Không cần người dùng tạo corpus hay labels mới cho những phần code này. Backend
phải cung cấp `received_on` thật; Phụng nối authorization/provider được xác nhận;
Vinh cung cấp output NLP với source span/uncertainty khi tích hợp. Những đầu nối
đó không thay trách nhiệm tiếp tục cải thiện ranking/claim của RAG.

Chỉ đề nghị freeze C sau khi pin build/context/evaluator/rubric, không còn lỗi
an toàn đã biết trong phạm vi, cấu hình có bằng chứng đạt targets hoặc có quyết
định phạm vi đánh giá rõ. Không hạ targets; không tự mở validation để tìm cách sửa.
Thiếu provider không chặn đo retrieval/service riêng, nhưng answer/agent vẫn mở.

## Tái chạy

Trong repo, dùng DB local đã cấu hình qua `RAG_DATABASE_URL`; dùng
`RAG_TEST_ADMIN_URL` cho runner tạo DB UUID riêng. Không dùng API key chưa xác nhận.

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:PYTHONIOENCODING = 'utf-8'
.venv/Scripts/python.exe scripts/rag_cli.py check
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense --dry-run
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_product_context_demo.py
.venv/Scripts/python.exe scripts/rag_commerce_demo.py
.venv/Scripts/python.exe scripts/rag_stage_b_verify.py
# Chỉ40development; RRF là trial đã có, không tự đổi default:
.venv/Scripts/python.exe scripts/rag_r5_development.py --hybrid-trial
.venv/Scripts/python.exe -m scripts.generate_schemas --check
```

Runner development tạo corpus riêng cho từng full config rồi restore dense qua
compiler/repository hiện có. Không dùng output tests hoặc self-review Codex để
gọi là đã chấm answer độc lập. Không stage reports thô, model/cache hoặc secrets.
