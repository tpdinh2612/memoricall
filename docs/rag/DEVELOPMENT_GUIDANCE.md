# Evidence và readiness sau A/B — 07/11/2026

Phạm vi Minh Anh: RAG độc lập và các đầu nối A/B đã được cho phép. Đây là tiếp
R4/R5 trên 40 development, chưa freeze C, chưa validation/R6 hoặc nghiệm thu D.
Không sửa agent, tools, NLP/ASR, Memory, BTC, labels hay contract knowledge/1.0.
Kết quả mới nhất và paths kiểm cuối ở [PROGRESS.md](PROGRESS.md).

## Lỗi và cơ chế sửa

1. Trước đây quyết định cần tool trả về trước bước chọn evidence, nên bỏ cả lịch
   làm việc/ngày nghỉ, quy trình hết hàng và quy tắc combo công khai. Service nay
   chọn **hướng dẫn có điều kiện** bằng chính pipeline nguồn/version/disclosure
   hiện có. `required_tools` và decision vẫn được giữ; warnings
   `CONDITIONAL_GUIDANCE_ONLY`, `QUERY_CLAIMS_NOT_FULLY_VERIFIED` và
   `GUIDANCE_PARTIAL` (nếu cần) nói rõ giới hạn. Không tự thực hiện callback,
   báo giá, xác nhận còn hàng hoặc áp dụng khuyến mãi.
2. Câu tư vấn đa ý CADR + giá giữ cả formula/capacity evidence và yêu cầu quote.
   Chưa có chiều cao thì vẫn phải hỏi; không mặc định 2,7 m. Bảng diện tích chỉ
   chứng minh từng constraint của candidate, không chứng minh đồng thời thú cưng,
   CADR, giá thấp nhất hay inventory. `evidence_complete=false`; trace ghi
   `candidate_constraints_not_final_recommendation`. Ví dụ một hàng Xiaomi đủ
   diện tích chưa chứng minh phù hợp yêu cầu thú cưng. Chưa sinh recommendation.
3. Chọn máy lọc nước kiểm công nghệ, yêu cầu điện và nguồn nước trên **cùng một
   hàng**; lưu SKU/header/cell/hash. RO không được lấy thuộc tính không cần điện
   của UF. Nước giếng khoan không được mượn điều kiện nước máy. Unknown attribute,
   nguồn nước lạ hoặc negation chưa hiểu thì không kết luận. FAQ hướng dẫn chọn
   nguồn nước được giữ cùng bảng; vẫn cần catalog và xác minh điều kiện sử dụng.
4. BM25 audit chỉ có một child của mỗi parent. Lượt thử đầu phát hiện child đầu
   của bảng có thể không chứa hàng cần dùng, làm mất evidence dù parent đã tìm
   thấy. Service nay mở thêm child **cùng parent có nguồn trong manifest**, dùng
   chung tổng budget 60. Trace `source_parent_child` không chèn score/rank giả;
   ranking audit và retriever R3/BM25 giữ nguyên. Đây là selection sau retrieval.

Không có QID/nhãn trong runtime hoặc danh sách stop words mới để ép scope pass.
Policy `bound-claims/6`; dense 20/60, deadline 45000 ms; BM25 vẫn chọn tường minh.
Không bật hybrid/fuzzy/reranker/ANN, không tải thêm model. Migrations không đổi.
Manifest đổi có reingest và snapshot mới, giữ mọi run trước, kể cả trial chưa tốt.

## Bằng chứng và giới hạn

Baseline mới `development-ff9294216bd34289ad3415ce3be5a43b.json` đối chiếu final
`development-fec54e08ed4a40319d835dd4662d0fef.json` trong `artifacts/rag/r5-20261103/`.
Cùng source/embedding inputs/request context, raw ranking không đổi cho 40 câu
mỗi backend; 0 operational errors, 0 validation. Comparison
`comparison-6adbbb8020ee4791bfc2f60aab99602d.json` ở `artifacts/rag/stage-a-20261104/`.

| Chỉ số trên development | BM25 | Dense |
|---|---:|---:|
| Raw fraction Recall@3 | 71,79% | 73,08% |
| Raw fraction Recall@5 | 78,21% | 80,77% |
| Raw BTC any-hit@5 | 84,62% | 84,62% |
| Raw full multi-hop@5 | 62,50% | 75,00% |
| Evidence fraction Recall@5 trước → sau | 43,59 → 53,85% | 46,15 → 56,41% |
| Evidence full multi-hop trước → sau | 1/8 → 4/8 | 1/8 → 4/8 |
| Warm service p95 cuối | 390 ms | 672 ms |

Mẫu số retrieval39, multi-hop8, thực thi40 mỗi mode. Evidence Recall chỉ đo các
parent đã cung cấp; conditional guidance/candidate constraints **không** là
verdict đủ claim, quyết định đúng hoặc answer đúng. Decision counts giữ nguyên:
dense13 answerable/20 clarification/6 abstain/1 handoff; BM25 14/19/6/1.
Chưa có LLM answer. Latency phụ thuộc tải máy; không gọi thay policy là speedup.
Các câu thay evidence: Q30/Q33/Q34/Q36/Q37/Q59, chỉ dùng IDs trong evaluator.

Lượt trung gian `development-61682f348d654b199421a1a9ca01476f.json` giữ lỗi BM25
Q30 (claim_missing); bản cuối khôi phục bằng same-parent children. Unit đầu có
lỗi fixture chưa đưa capacity row vào fake ranking, rồi lỗi paraphrase combo
chưa nhận diện quà. Giữ log/unit reports; không sửa expected QA.

`guidance-live-efefb4152ccb48e6bc74021cb466187e.json` trong
`artifacts/rag/improvement-20261107/`: 13 paraphrase/negative requests DB/E5 thật,
request→result→model_view, kiểm source projection, không provider/QA/mutation.
Review nguồn tự động/Codex không là human answer grading độc lập.

## Chạy phần RAG độc lập

Trong repo, dùng `.venv` và `RAG_DATABASE_URL` từ cấu hình local đã được phép.
Không lấy key LLM môi trường chưa được xác nhận. Docker cần chạy container
PostgreSQL hiện có; không dùng down -v/reset/factory reset để phục hồi môi trường.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.venv/Scripts/python.exe scripts/rag_cli.py check
# Chỉ ingest khi code/config/source manifest thay đổi; luôn giữ snapshots.
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense --dry-run
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_guidance_demo.py
.venv/Scripts/python.exe scripts/rag_cli.py search docs/rag/R4_DEMO.request.json --audit
```

`check` có thể exit1 khi provider unconfigured; xem từng diagnostic, không bỏ qua
DB/model error. CLI `search` trả service output, không phải answer LLM. Python
API giữ `KnowledgeService.search(KnowledgeRequest) -> KnowledgeResult`; chỉ
`result.model_view()` được vào responder ngoài, audit local. Tool/context seam ở
[STAGE_B.md](STAGE_B.md), catalog binding ở [CATALOG_RESOLUTION.md](CATALOG_RESOLUTION.md).

## Phần còn lại và điều kiện sang C

| Gate | Thuộc phần nào | Việc còn thiếu |
|---|---|---|
| Retrieval | Minh Anh | Raw R@3/5 và full multi-hop dưới targets80/90/80; thử ranking riêng nếu có giả thuyết, giữ nhãn/split |
| Service coverage | Minh Anh | Mới4/8 multi-hop có đủ labelled parents; claim entailment, alias có nguồn, promotion/date và numeric/basket còn hạn chế |
| Context | RAG seam có; backend/channel cần tích hợp | received_on có nguồn, authorization thật; không suy ngày nhận từ delivered |
| Tools | Adapter reference đã chạy | Tool success chưa chứng minh mọi query claim; Q57 basket và Q43 eligibility giữ tranh chấp |
| Answer | Phụng cung cấp provider/model; Minh Anh kiểm grounding | User đã xác nhận chưa có; không fake LLM, chưa chấm answer |
| Agent/ASR | Phụng/Vinh với seam RAG | Full/baseline Memory thật, kịch bản/telemetry, không thuộc live RAG standalone |

RAG service chạy độc lập không cần chờ provider, nhưng **chưa đủ freeze C**.
Có thể tiếp tục evaluator/rubric/context protocol trên40dev. Chưa mở20validation,
chưa chạy60 QA, chưa nghiệm thu R7/R8. Không gán mọi việc còn thiếu cho Phụng/Vinh:
ranking, source claim coverage và kiểm numeric vẫn là công việc RAG cần làm tiếp.
