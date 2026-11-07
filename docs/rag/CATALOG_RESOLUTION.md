# Catalog subject resolution — phạm vi reference backend

**Cập nhật 07/11:** resolver dùng chung chuyển sang `src/rag/subjects.py`; broker vẫn xác minh bằng registry. Nguồn phụ products được hash trong manifest cho context có điều kiện; không thay attestation, order authorization hoặc quote. Xem [DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md).

Tiếp nối A/B, chưa freeze C. Không sửa catalog/BTC/gold. Dùng lại registry và
KnowledgeService; không thêm retriever, fuzzy, hybrid hoặc model khác.

Broker reference có thể đọc đầy đủ catalog đã pin bởi source_fingerprint, tránh
coi 20 items đầu từ tool là toàn bộ catalog. Chỉ tạo candidate từ full name,
SKU hoặc suffix bắt đầu tại brand có thật trong catalog. Giữ nguyên model/version.
Chỉ chấp nhận một SKU duy nhất sau loại prefix ngắn bị tên đầy đủ bao phủ tại
cùng span. Build9 xét mọi lần nhắc, không loại alias ở vế khác chỉ vì tên dài có
chứa nó. Loại sản phẩm được kiểm trong cụm danh từ hiện tại; không mang loại của
vế trước qua liên từ phối hợp để loại mất sản phẩm khác. Tên mơ hồ ở một lần nhắc
không được xác minh bằng tên đầy đủ của lần nhắc khác.
Không suy model từ một brand chung, không chọn một trong nhiều sản phẩm.

Sau candidate, vẫn gọi catalog.search bằng SKU qua registry để xác minh. Name
resolution lưu original_query_hash, catalog_snapshot_hash và canonical query;
nguồn sku_refs có tool-call ID, response hash, backend hash. Attestation ràng
buộc request canonical; MAC/TTL/replay không đổi. Không gọi snapshot hash là hash
phản hồi tool. Query chỉ thay đúng span tên, giữ phần phủ định, điều kiện, số và
đơn vị; không biến cả câu sang không dấu. Không echo query chưa kiểm PII/injection.

Ví dụ source-backed: “AirPure Y có khóa trẻ em không?” → query dùng SKU đã tra;
table guard kiểm row/header/value. Commerce facts cùng SKU/ngày có thể được bound
sau inventory/quote. Đây vẫn là evidence/tool output; không tự xác nhận giao dịch.

Các guard giữ clarification/unresolved khi:

- Brand thiếu model, tên gần giống hoặc nhiều sản phẩm được nhắc.
- Có qualifier model/version còn thừa so với alias nguồn.
- Mô tả loại sản phẩm trước tên xung đột với candidate, chẳng hạn màng lọc cho máy.
  Loại sản phẩm được lấy từ prefix catalog, không từ danh sách query/QID.
- Friendly name không đúng tên/suffix nguồn, chẳng hạn tên viết tắt chưa có alias
  được review. Không bỏ từ “Smart” để đoán Xiaomi Smart 4 Pro từ Xiaomi 4 Pro.
- Order context: không dùng catalog để chứng minh SKU thuộc đơn; vẫn cần quyền và
  order line. Production adapter không mặc định dùng snapshot reference để attested.

Resolver là chuẩn hóa hẹp trước service, không phải semantic parser mọi câu hỏi.
Giữ residual predicate ngoài tên để scope guard có thể từ chối attribute không
có nguồn. Post-tool `all_query_claims_proven=false`; answer/agent gate vẫn riêng.

Đo development standalone không tự dùng broker: request/context giữ nguyên để
so policy trước/sau. Demo broker đo riêng, không trộn nguồn context để quảng cáo
Recall tăng. Lệnh: `python scripts/rag_catalog_demo.py` với venv và DB cấu hình.

Claim COD bổ sung yêu cầu số lần gọi/khoảng thời gian liên lạc khi câu hỏi hỏi
không liên lạc được hoặc hủy sau bao lâu. Evidence có thể cần cả quy trình lẫn
chính sách vận chuyển; không thay thời hạn giữ đơn bằng thời hạn thanh toán,
không xác nhận đơn thực đã hủy chỉ từ chính sách. Labels chỉ dùng ở evaluator.

Các kết quả cụ thể, trial/failure và gate xem PROGRESS; code inject provider vẫn
chưa có cấu hình team, received_on/auth thực chưa có nguồn mới.
