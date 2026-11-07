# Tiếp tục A/B: khuyến mãi, quote và ranking — 07/11/2026

RAG độc lập đã cải thiện bằng nguồn hiện có; **chưa đủ freeze C**. Không cần tạo
thêm corpus/nhãn để chạy phần này. Không chạy20validation/60QA, không provider
hoặc answer LLM, không đổi BTC/expected, không commit/push. Đọc gate hiện hành
ở [PROGRESS](PROGRESS.md) và [C_READINESS](C_READINESS.md).

## Đã triển khai

- Policy `bound-claims/7` cho phép hướng dẫn áp dụng khuyến mãi có điều kiện.
  `promotion_guidance` trong metadata là review parent từ nguồn, không ánh xạ
  query/QID. Quy tắc ngày tạo đơn, cộng dồn, quà, vùng/thẩm quyền tách khỏi việc
  xác nhận khách đủ điều kiện. Ví dụ có mã chương trình chỉ được xuất khi **mọi
  mã được nhắc** đang active tại ngày gọi; cả tương lai và đã hết hạn đều chặn.
  KM-02/FAQ-14 vẫn chặn vì chứa nội dung tương lai chưa có projection an toàn.
  Không dùng ngày báo giá thay ngày tạo đơn hoặc giữ giá cho đơn chưa tồn tại.
- `catalog/promotions.json` là nguồn phụ kiểm disclosure: hash được review trong
  metadata, ghi `auxiliary_sources` trong manifest, kiểm lại trước/sau export.
  Không ingest JSON thành evidence, không đưa danh sách future/expired vào model.
  Dữ liệu đổi phải review/reingest; hash đúng không tự chứng minh eligibility.
- Claim hạn mức COD phải gắn với chấp nhận/loại trừ COD. Ngưỡng tiền gọi xác nhận
  không chứng minh hạn mức. QT-01 liên kết VC-03/CL-03 từ cùng điều khoản và lịch
  sử. Tool quote cần theo claim, không phụ thuộc source nào đứng đầu ranking.
  Q&A9 đã giải quyết scoring tại10triệu; không tự xác nhận một giao dịch hợp lệ.
- Broker ghi `request_id`, backend hash, ngày, SKU, qty và basket context cho
  quote. Báo giá phụ thuộc giỏ/qty không được dùng làm fact báo giá đơn lẻ.
  `quote_basket(prepared, lines)` xác minh catalog, gọi đúng `pricing.get_quote`
  từng SKU với `basket_skus` đối ứng và tổng hợp phản hồi mới có linkage.
  Hiện chỉ hỗ trợ **1–2 SKU khác nhau, qty=1 mỗi SKU**, tường minh trong query.
  Qty khác, trùng SKU, source/request/date/basket sai, thiếu/error/duplicate receipt
  không có tổng. Không suy tên gần giống, order ownership hoặc receipt date.
- Tổng là `unit_quote_sum_vnd`: phép cộng báo giá đơn vị, **chưa là tổng checkout**.
  `all_query_claims_proven=false`, `decision_promoted=false`, không xác nhận tồn
  kho, ưu đãi cá nhân hoặc tạo đơn. Không sửa công thức/backend BTC để giải Q57.
  Các promo thực áp dụng trong tool chỉ xuất code/type/discount/gift SKU đã kiểm
  nguồn và active tại ngày gọi; giá sàn, expired/ineligible lists vẫn local.
- Thêm mode **thí nghiệm tường minh** `hybrid_rrf`: dùng lại DenseRetriever và
  BM25Snapshot, unique-parent trước RRF, không cộng score khác thang. Trace giữ
  nguyên cả hai component audits cùng config/budget; dense lỗi thì error, không
  fallback. Mỗi config có corpus riêng đúng manifest/input hashes. Mặc định vẫn
  dense20/60, deadline45000ms; fuzzy/reranker/ANN không bật.

## Số đo và quyết định

Baseline mới `development-d36d3a1ae4d646139eea6c89f9f4c7cf.json`, final
`development-2a80d6794202480e89b4479ff97fbe26.json` trong `artifacts/rag/r5-20261103/`.
40dev/mode, denominator39retrieval/8multi-hop; không bỏ câu lỗi khỏi mẫu số.
Cùng query/context/source/embedding inputs; policy so BM25/dense trước–sau,
ranking trial so dense/RRF trên **cùng policy7**. Mọi mode có0operational errors.

| Chỉ số | BM25 | Dense mặc định | RRF trial k30, lexical0,5 |
|---|---:|---:|---:|
| Raw fraction Recall@3 |71,79%|73,08%|75,64%|
| Raw fraction Recall@5 |78,21%|80,77%|87,18%|
| BTC any-hit@5 |84,62%|84,62%|92,31%|
| Raw full multi-hop@5 |62,50%|75,00%|75,00%|
| Evidence Recall@5 |64,10%|64,10%|64,10%|
| Evidence full multi-hop |5/8|5/8|5/8|
| Warm service p95 |172ms|360ms|422ms|
| Cold first service call |5500ms|6906ms|7000ms|
| Peak RSS evaluator + children |1,56GB|2,03GB|2,00GB|

Dense evidence R@5 trước56,41→64,10%; BM25 trước53,85→64,10%; full evidence
multi-hop4/8→5/8. Cả ba cuối13answerable/20clarification/6abstain/1handoff.
Evidence hits, conditional guidance và số decisions không phải answer accuracy.
RSS bao gồm cả embedder của runner; cold gồm worker/compiler/model load, không
phải TTFT agent. Máy chỉ còn khoảng0,76GB RAM available lúc precheck; không tải
reranker lớn. Không tuyên bố speedup từ các lượt khác tải máy.

**RRF là best measured ranking, chưa chọn mặc định:** R@3/5 và full multi-hop
vẫn dưới80/90/80; evidence coverage cuối bằng dense. Q04: DT-04 từ ngoài top5
lên rank4; Q36 thêm FAQ-17 vào top5. Q57 vẫn thiếu multi-hop/giá có căn cứ.
`ranking-demo-c4b36061a1f64675b840801c026da0b6.json` là trích nguyên các row đã chạy
live, không gọi replay là một lần chạy mới. Lịch sử trial đầu được giữ:
`development-a3105368dbb14835b5e74bea9d5b735f.json` bộc lộ quyết định COD phụ thuộc
nguồn đứng trước, đã sửa trên cả modes cùng regression. Không lấy Recall để
đóng R4. Các kỹ thuật khác vẫn off/not_run, không gọi là đo thất bại.

## Bằng chứng và phạm vi

Trong `artifacts/rag/policy-commerce-20261107/`:

- `precheck-d04dc3aea96141f8be58382e3cc675ca.json`: Git/bytes/Memory trước sửa.
- `live-8b3067792a444335908717a60d1c7be0.json`:10paraphrase DB/E5 thật,2giỏ tool
  reference,4failure probes. Timeout1ms trả sau khoảng11,75ms ở service và9,81ms ở reference worker, kể cả
  cleanup; corpus/config mismatch trả operational error. Không mutation đơn thật.
- `development-review-3d8b16b479594eda8c004ca7bfc6e691.json`: review40query/output
  mỗi mode,120rows; source roundtrip được kiểm. Reviewer Codex, kế thừa note
  trước với ca không đổi và review lại ca đổi; chưa human answer grading độc lập.
- `checks-8a9e3f4ab4124d198fa50d6d2c146b26.json`:418tests,0skip/error/failure,
  127,27s; DB UUID do runner sở hữu. Unit fake ranking/service/auth được ghi rõ.
  Memory/protected files/migrations0001..0005 giữ nguyên; snapshot cũ còn,
 97vectors/input set giữ nguyên. Không gọi kiểm stored data là fresh recompute.
- `dry-run-final.json`: compiler chạy được với DSN cố ý không hợp lệ, không DB
  mutation/model forward. Manifest có hash catalog phụ, không raw catalog text.

Stage B đã kiểm lại20lượt full/baseline và3context negatives,7tool probes; gate
kỹ thuật `stage-b-20261104/checks-304251e256db4c76a2fea2066e837949.json`. Reference
mock, auth fixture và Memory=None trong demo; không gọi là agent/Memory acceptance.
Regression ban đầu416pass/1fail do test R0 phụ thuộc thứ tự import torch; sửa test
để chặn import mới trong call thay vì đòi process chưa có torch. Lượt cuối418pass.
Giữ reports lỗi cũ; không sửa labels hoặc xóa lịch sử để làm đẹp kết quả.

Default config hash `1e11cee4c035f9907c6e54308432c9ce59d376b07a23f7660253697ee332d9ee`;
dense corpus `03a524ee50b885969823e2825a383c7bba6970674ca8124f89c16bfeef46dab0`.
Model/revision/space/cache/lock giữ nguyên. HEAD vẫn
`d35ebb50bc5191296b37b071ce65b3306db88d98`; các thay đổi chưa commit.

## Cần thêm gì, ai cung cấp?

| Phần | Có thể tự làm từ repo | Dependency còn thiếu |
|---|---|---|
| Ranking, evidence, claim/entity | Có; đã sửa/đo, vẫn còn join đa sản phẩm, alias có nguồn và claim coverage | Chưa cần bạn tự tạo corpus/nhãn; ASR thật hữu ích cho trial typo sau này |
| Khuyến mãi/ngày | Có; catalog + policy đủ kiểm disclosure/guidance có điều kiện | Xác minh ưu đãi cá nhân cần identity/order/địa chỉ hợp lệ qua tool |
| Nhiều sản phẩm | Có cho tổng quote trong phạm vi typed hẹp nêu trên | Basket checkout API/semantics số lượng phức tạp và BTC xác nhận Q57 |
| Ngày nhận/quyền truy cập | Boundary RAG đã có | Backend phải có received_on thật; Phụng nối authorizer của kênh, không lấy delivered làm receipt |
| Answer/agent | Adapter độc lập đã có | Phụng cung cấp provider/model được xác nhận và telemetry; không gửi key qua tài liệu |
| NLP/ASR | Không chặn service độc lập | Vinh cung cấp output chuẩn hóa có source span/uncertainty khi tích hợp |

Q57 tái hiện **10.135.000** từ backend gốc, tài liệu expected **10.435.000**;
giữ cả hai và dispute, không chốt expected sai hoặc đổi mock. Q43 vẫn thiếu
receipt để kết luận quyền lợi. Không cần thu thập/gán thêm dữ liệu giả để lấp hai
phần này; nguồn có thẩm quyền phải giải quyết ý nghĩa hoặc bổ sung field thật.

## Chạy lại

Trong repo, cấu hình `RAG_DATABASE_URL`/`RAG_TEST_ADMIN_URL` của DB local hợp lệ
qua môi trường; không dùng API key chưa được xác nhận. Không reset DB/volume.

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:PYTHONIOENCODING = 'utf-8'
.venv/Scripts/python.exe scripts/rag_cli.py check
# Khi manifest đổi: dry-run, rồi ingest có chủ đích; giữ snapshot cũ.
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense --dry-run
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_commerce_demo.py
.venv/Scripts/python.exe scripts/rag_r5_development.py --hybrid-trial
.venv/Scripts/python.exe scripts/rag_stage_b_verify.py
.venv/Scripts/python.exe -m scripts.generate_schemas --check
```

Runner trial tự giữ các corpus riêng và restore default dense qua compiler/
repository. `check` exit1 khi provider unconfigured phải đọc diagnostic từng mục.
Các lệnh trên không chạy validation. Không stage `reports/`, cache/model/secrets
hoặc `debug.log`. Chia commit code policy/commerce, trial/evidence, docs khi người
dùng muốn commit; không gọi config trial là đã được nghiệm thu.
