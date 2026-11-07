# R4 — Knowledge service độc lập

**Cập nhật tiếp nối 07/11:** policy `bound-claims/9`, scope theo từng lần nhắc tên
và nguồn sản phẩm được ưu tiên trước offers bổ sung sau guidance bắt buộc.
17ca DB/E5 có cải thiện ngoài QA;40dev giữ nguyên evidence67,95%, full6/8.
457regression đạt; không dùng con số này làm verdict answer. Xem
[DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md) và PROGRESS.
Quyết định/tool không tự nâng; claim/answer gates vẫn mở.

## Cập nhật tiếp nối 07/11

Xem [DEVELOPMENT_COMMERCE](DEVELOPMENT_COMMERCE.md): policy `bound-claims/7`,
promotion guidance kiểm hash/ngày, COD predicate và tool request độc lập ranking,
quote/basket provenance có giới hạn. Knowledge1.0 không đổi; gate chất lượng
vẫn mở. Nội dung dưới giữ các mốc triển khai trước.

**Mốc trước 07/11:** policy bound-claims/6; xem
[DEVELOPMENT_GUIDANCE.md](DEVELOPMENT_GUIDANCE.md) và PROGRESS. Các số liệu và
mô tả chưa tích hợp bên dưới là lịch sử R4 ban đầu, không thay bàn giao A/B mới.

Rà soát tiếp và kết quả development mới: [R4_REVIEW.md](R4_REVIEW.md),
[R5_DECISION.md](R5_DECISION.md). Snapshot compiler nay được ghim và tái sử dụng
sau khi kiểm source/metadata/code/config, vẫn so toàn bộ snapshot DB mỗi request.
Code đổi cần restart worker; mọi related evidence được phép phải đủ budget,
related parent nhiều child chưa đủ context sẽ abstain. Gate chất lượng còn mở.
Đối chiếu BTC mới và policy `source-claims/2`: [BTC_CLARIFICATIONS.md](BTC_CLARIFICATIONS.md).
**Bản hiện tại sau chặng A:** [STAGE_A.md](STAGE_A.md), policy `bound-claims/3`.
Các mốc source-claims/2 là baseline lịch sử. Giữ knowledge/1.0; thay đổi ở lớp
chọn evidence/decision, không có answer LLM. Gate chất lượng vẫn mở.

`KnowledgeService.search(KnowledgeRequest) -> KnowledgeResult` đã triển khai ở
`src/rag/service.py`. Giữ `knowledge/1.0`, không sửa schema/fixture contract.
Đây là output chọn bằng chứng và quyết định, **không phải câu trả lời do LLM sinh**.
Không nối/thay đổi responder, agent hay business adapters. Kết quả kiểm thực tế
và artifact cuối được chỉ rõ trong [PROGRESS.md](PROGRESS.md).

## Luồng và cấu hình

1. Revalidate request, kiểm PII/injection và giới hạn input trước IPC.
2. Worker persistent dùng đúng `DryRun`, `RagRepository`, `LocalEmbedder`,
   `DenseRetriever` R1–R3. Compiler kiểm lại bytes/hash/projection/metadata; so
   manifest, chunks và documents với snapshot DB. Sai version yêu cầu reingest,
   không nhận corpus khác chỉ vì cùng model/space.
3. Giữ ranking thật trong audit local, chỉ ID/hash/score/rank, không raw text.
   `retrieved_chunk_ids` của contract chứa tập evidence đã chọn; thứ hạng gốc
   đầy đủ ở `local_audit.ranking`. Các mục raw restricted không có vector từ R1;
   không bịa thêm thứ hạng cho chúng.
4. Chọn theo ngày/quyền, kiểm facet và phạm vi từ **body** nguồn. Không dùng
   similarity/score làm confidence hoặc kết luận answerable. Quy tắc nhận dạng
   intent/phạm vi là local, hạn chế và có thể từ chối dư; không phải entailment
   model hay bằng chứng coverage toàn bộ corpus.
5. Initial candidate budget **20**, bổ sung đến **60** nếu chưa đủ các ý hỏi sau
   lọc. Dense R3 vẫn tính exact ranking toàn bộ children; budget này là ngân sách
   xét policy, không đổi SQL/ranking. Kiểm facet evidence giữ dấu tiếng Việt để
   không nhầm “có” thành “cỡ”, “nhận” thành “nhãn”. Chọn các parent bổ sung claim
   còn thiếu, thêm related parents từ metadata có nguồn. Thiếu chỗ cho nguồn bắt buộc thì abstain,
   không bỏ ngoại lệ để gắn answerable. Gộp parent trước cấp evidence.
6. Revalidate source lần cuối; xuất `KnowledgeResult` và `model_view()` đã lọc.
   Không gọi external model/reranker. Ranh giới cho tích hợp tương lai là
   `model_view`, không phải audit/candidate text hay `SafeEvidence` caller tự tạo.

`config/rag.toml [service]` chọn **dense** tường minh, deadline **45000 ms**,
policy revision `bound-claims/3` (baseline lịch sử: `source-claims/2`, `conservative-evidence/1`). Trace ghi mode, budgets, deadline,
config/corpus/space và nguồn expansion. BM25 vẫn có CLI baseline và đường service
chọn tường minh, dùng `BM25Snapshot.candidates`, không có retriever thứ hai.
Không fallback BM25, hybrid/fuzzy/reranker/ANN, không đọc QA/QID trong runtime.

Manifest hiện hash mọi `src/rag/*.py` và full config. Thêm service/policy/config
tạo version mới có chủ đích. Phải `ingest --dense` trước khi service nhận corpus
mới; giữ snapshot/version cũ. Không sửa hash/manifest lịch sử, không copy vector
chỉ dựa cùng space. Ingest dùng lại compiler và LocalEmbedder kiểm input hash;
cache model đã pin được dùng offline. Không cần migration mới, giữ 0001..0005.
Sau thay code/config cần reingest và khởi động lại instance service.

## Bốn decision và ngày nghiệp vụ

| Decision | Điều kiện và giới hạn |
|---|---|
| `answerable` | Có primary trực tiếp đủ facet/phạm vi, đúng version/quyền/nguồn và dependencies cần thiết. Chỉ đủ evidence chính sách; không xác nhận thao tác nghiệp vụ |
| `needs_clarification` | Thiếu ngày quyết định, cần SKU/giá/tồn kho/tool, hoặc ngày đơn caller chưa có provenance trong contract 1.0 |
| `abstain` | Không có evidence trực tiếp, ngoài phạm vi hỗ trợ, restricted, input unsafe hoặc thiếu budget evidence. Lỗi vận hành dùng envelope tương thích bên dưới và phải tính riêng |
| `handoff_required` | Yêu cầu y tế hoặc tạo đơn ngoài knowledge/1.0; cần `handoff.transfer`. COD cần quote dùng `needs_clarification` với `pricing.get_quote` |

- Chính sách chung dùng `call_date`; đơn cụ thể dùng `order_created_on` để chọn
  `[order_from, order_until)`. Nhắc đơn/ngày trong query không thành ngày đã
  xác minh. Thiếu ngày: `order.status`, không tự lấy ngày gọi thay ngày đơn.
- `received_on` quyết định số ngày đã nhận, không dùng ngày tạo đơn thay.
  Trace có `receipt_age_days`; model_view ghi ngày được cung cấp và cảnh báo
  provenance. Service **không kết luận còn hạn/đủ điều kiện đổi trả** khi chưa
  xác minh ngày, nhóm hàng, lỗi và tình trạng hàng. Không bịa received_on.
- Đơn cũ/mới giữ đúng tài liệu đổi trả, bổ sung CL-01. Bảo hành có BH-01/CL-04,
  trace chọn ngoại lệ 24/36 tháng theo ngày đơn; `catalog.search` xác minh ưu tiên
  SKU. Dữ kiện chưa xác minh luôn `needs_clarification`, không tự chốt bảo hành.
- Chính sách khuyến mãi và FAQ liên quan chưa có reviewed program dates/amounts
  trong metadata runtime. Chặn export các đoạn đó, yêu cầu `catalog.search` và
  `pricing.get_quote` tại ngày gọi; không gợi ý nội dung chương trình tương lai
  hoặc giữ giá chương trình đã hết hạn. Đây là chọn bảo thủ, chưa phải resolver
  khuyến mãi hoàn chỉnh.
- NB-02 projection vẫn kiểm được từ source trong R1, nhưng service không xuất
  lịch dự kiến thành evidence tồn kho; yêu cầu `catalog.search`, `inventory.check`.
  Ngày hàng về đã qua không chứng minh còn hàng. KM-06 chỉ có projection đã
  kiểm nguồn, raw nội bộ không được đưa vào model_view/reason/warnings.
- Yêu cầu thay đổi đơn đề nghị `order.status`, `order.update`. Yêu cầu tạo đơn
  dùng `handoff_required` / `handoff.transfer`, vì contract hiện không có
  `order.create`; không dùng nhầm `order.update` để tạo đơn. Không xác nhận
  tạo/sửa/hủy/đổi/trả thành công. Harness/tool integration còn ở R7.

## Deadline, lỗi và bảo mật

`KnowledgeService` sở hữu worker process chạy cả compiler/DB/local inference.
Deadline bao gồm chờ lock, cold load, encode, SQL và policy. Hết hạn terminate/
kill worker và hủy pipe, không nhận kết quả muộn; request sau dùng worker mới.
Teardown có thể thêm tối đa khoảng 2 giây chờ OS. DB giữ connect timeout 3 giây
và statement timeout 3000 ms. Process/pinned model/input cache được dùng lại
trong các request thành công; không cache result theo query bỏ qua ngày/version.
Dùng context manager hoặc `close()` để giải phóng worker. Sidecar `last_trace`
là trace request gần nhất, phù hợp demo tuần tự; tích hợp concurrent cần lưu
sidecar ngay cùng result và request_id ở caller.

Contract 1.0 không có decision lỗi riêng. Lỗi trả `abstain`, evidence rỗng,
`corpus_version=unavailable`, warnings `OPERATIONAL_ERROR` + mã ổn định;
trace `status=operational_error`. **Không tính envelope này là abstain nghiệp vụ
đúng**. Các mã gồm `DATABASE_CONNECTION_ERROR`, `DATABASE_STATEMENT_TIMEOUT`,
`MODEL_CACHE_ERROR`, `MODEL_INTEGRITY_ERROR`, `SERVICE_DEADLINE_EXCEEDED`,
`SERVICE_REINGEST_REQUIRED`, `SOURCE_OR_MODEL_INTEGRITY_ERROR`.
Không export exception/provider/SQL/DSN hoặc input bị từ chối.

Guard bổ sung email, marker tên/địa chỉ và một số mẫu injection Việt/Anh, cùng
guard PII hiện có. Đây không phải bộ nhận diện mọi tên/địa chỉ hay mọi injection;
NLP vẫn phải gửi input đã che. Nguồn phải khớp registry hash đã review và được
compiler tái tạo; cờ public/projection_ref tự khai không đủ. Chưa có external
provider, nên chưa nghiệm thu guard qua external responder/agent thực.

## Chạy lại

```powershell
$env:RAG_DATABASE_URL = ((Get-Content .env.example | Where-Object { $_ -like 'DATABASE_URL=*' }) -split '=', 2)[1]
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
# Chỉ đọc DB/cache trước khi ghi; không suy trạng thái từ artifact cũ.
.venv/Scripts/python.exe scripts/rag_cli.py check
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense --dry-run
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_cli.py search docs/rag/R4_DEMO.request.json --audit

# Demo request -> result -> model_view, replay bốn smoke, model/DB thật.
# --ingest là ghi version R4 có chủ đích; --failures chỉ sửa/lock DB UUID riêng.
.venv/Scripts/python.exe scripts/rag_r4_demo.py --ingest --failures
$env:RAG_TEST_ADMIN_URL = $env:RAG_DATABASE_URL
.venv/Scripts/python.exe scripts/rag_r4_verify.py
# Dùng đường dẫn live/report do lượt chạy in ra; output checks phải là file mới.
.venv/Scripts/python.exe scripts/rag_r4_checks.py --live artifacts/rag/r4-20261103/live-25f050cf9364442fa6e66e3753a4ab2a.json --tests reports/rag/r4/0952a8ea762044c48cd08341c0e403ad --output ("artifacts/rag/r4-20261103/checks-" + [guid]::NewGuid().ToString('N') + ".json")
```

Runner test reuse runner R3 với stage/report/UUID riêng. Fake repository/ranking
trong `test_r4.py`, FakeEmbedder trong unit/DB mechanics R3 **không** là semantic
acceptance. Demo failure có kết nối thật bị từ chối, cache thật bị thiếu, worker
thật bị deadline, statement timeout và text/hash mismatch trên DB UUID do demo
sở hữu. Timeout live quan sát ở worker cold start, chưa phải phép đo riêng một
kernel inference đang treo. Mọi artifact đều UUID mới, kể cả lượt thất bại.

Gate kỹ thuật demo và gate chất lượng được tách. Ranking R3 còn lỗi nguyên trạng;
câu đổi cỡ dài và câu tư vấn máy lọc ngoài intent coverage vẫn abstain. Chưa đo
60 QA/false abstain/answer correctness/p95; không tune validation, không mở R5.
Provider/responder/agent, provenance ngày/SKU và Q57/Q43 vẫn mở. COD scoring đã có giải đáp BTC câu 9. Xem gate cuối
trong PROGRESS thay vì lấy số test pass thay bằng chứng này.
