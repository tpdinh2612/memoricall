# R0–R4 rà soát tiếp ngày 03/11/2026

**Sau chặng A:** [STAGE_A.md](STAGE_A.md) và PROGRESS là bàn giao hiện tại,
policy bound-claims/3. Phần dưới là lịch sử trước A, không dùng số lỗi cũ hoặc
source-claims/2 thay cho candidate/build/report mới. R4 quality vẫn mở.

**Cập nhật 04/11:** xem [BTC_CLARIFICATIONS.md](BTC_CLARIFICATIONS.md) và PROGRESS.
COD scoring đã được Q&A câu 9 giải đáp; policy source-claims/2, 247 regression,
23 ca service + 4 smoke + 6 lỗi thật đã chạy lại. Nội dung bên dưới là snapshot
review trước bản sửa đó; các artifact lịch sử giữ nguyên. R4 quality vẫn mở:
15/40 development còn lỗi coverage/intent; chưa có provenance ngày nhận thực.

HEAD đầu `a6f2f0c69e25c4942d398bee4956bfbd6c452287`, nhánh feat/rag-pipeline;
chỉ debug.log untracked. Không đổi nhánh/commit/push, không sửa BTC/Memory.
Precheck mới chỉ đọc ở `artifacts/rag/r4-review-20261103/precheck.json`:
PostgreSQL hoạt động, 97 vector R4, checksum 0001..0005 giữ nguyên.

## Sửa có bằng chứng

- Worker ghim code/config và snapshot compiler lúc khởi tạo. Mỗi request kiểm
  lại bytes nguồn/metadata, code hash, DB snapshot/version đầy đủ; code đổi giữa
  request thì `SERVICE_PROCESS_RESTART_REQUIRED`. Không dùng manifest mới để
  hợp thức hóa instance đang chạy code cũ. Snapshot compiler được tái sử dụng
  sau các kiểm này, không cache result theo query bỏ qua ngày/quyền.
- Candidate đã chấp nhận nhưng bỏ khỏi tập cuối không còn làm `seen` chặn mất
  related evidence. Mọi related parent được phép đều phải có trong budget;
  không chỉ changelog. Related parent chia child chưa có đủ context thì abstain,
  không để một parent chiếm toàn bộ slot hoặc tuyên bố đủ evidence từ một phần.
- Intent thanh toán hỏi thời hạn phải có facet thời gian trong body bằng chứng.
  Đoạn chỉ liệt kê phương thức thanh toán không đủ làm answerable.

Contract knowledge/1.0 không đổi. Không migration mới. Manifest tiếp tục hash
mọi src/rag/*.py, reingest version mới có chủ đích; giữ bản cũ. Không dùng QID
hoặc expected answer trong runtime, không sửa rule theo các câu development.

## Gate thực tế

| Phạm vi | Kết luận |
|---|---|
| R0 môi trường/lock/model cache | Precheck và regression chạy lại; không tải model mới |
| R1 source/chunk/projection | Dùng compiler cũ, regression chạy; không sửa corpus/metadata để đổi nhãn |
| R2 migration/transaction/BM25 | Regression DB UUID, không đổi Memory/checksum |
| R3 model/DB | Demo tính lại 97 passage, không thay model; ranking chưa đạt chất lượng |
| R4 safety sửa trong lượt này | 227 regression tests và live 17 ca + 6 lỗi; không suy coverage tổng quát từ các ca này |
| R4 chất lượng | **Chưa đạt**: rule intent/scope quá hạn chế, multi-claim chưa đủ; development R5 đo được evidence Recall@5 chỉ 2,56% |
| Provenance ngày/SKU | **Mở**: không có nguồn ngày nhận thật/default order.status adapter đủ, giữ clarification |
| Provider/agent | Chưa nối, không dùng fake responder; thuộc tích hợp R7 |

Artifact live mới và checks ở `artifacts/rag/r4-review-20261103/`; PROGRESS ghi
file UUID và report test. Các ca metadata tổng hợp trong unit tests chỉ kiểm
cơ chế, không chứng minh quan hệ mới là chính sách BTC.

## Quyết định về nguồn ngày/SKU

Người dùng chưa có thông tin về adapter và cho phép giữ gate mở. Kiểm code:
`src/tools/adapters.py` có catalog/inventory/order.create, chưa có adapter
order.status/order.update/pricing mặc định. `eval/mock_tools.py::order_status`
đọc seed/runtime, không có received_on/delivered_on. Trạng thái delivered và
created_on không chứng minh ngày ký nhận; không sinh ngày nhận từ chúng.

Chọn tiếp tục knowledge/1.0, chưa thêm cờ verified do caller tự khai. Khi có hệ
thống thật, trusted adapter phải tra đơn sau xác minh quyền và giữ sidecar local
theo request_id: field, source kind/ref hoặc tool-call ID, observed_at, trạng thái
xác minh bởi adapter. Chỉ sau khi có nguồn và kiểm tích hợp thật mới cho phép
kết luận quyền lợi theo đơn. Nếu cần truyền provenance qua service, phải version
contract/generate schema/regression; chưa có lý do đổi contract ngay để chứa
dữ liệu không tồn tại. Không thêm business tool giả hoặc sửa phần Phụng.

`source-disputes.json` tái hiện **mock tham chiếu**, không gọi là tool thật:
hai quote public ở REF có tổng 10.135.000; không tạo đơn/ghi Memory, bỏ giá sàn.
Q57 vẫn cần quyết định semantics nguồn. COD source code chặn `> 10 triệu`, khác
cách diễn đạt “dưới” trong policy; không tự chọn bên thắng. Q43 vẫn thiếu ngày
nhận. Không đọc/sửa expected answers hay chạy validation để đóng tranh chấp.

R5 chỉ thực hiện phần đo phát triển độc lập mà prompt cho phép khi provenance/
provider còn thiếu. Không coi yêu cầu “hoàn chỉnh” đã đạt; giữ các gate trên mở.
