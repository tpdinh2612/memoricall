# Thiết kế và quy ước RAG

Ngày lập: 03/11/2026. Đây là thiết kế triển khai nội bộ, chưa phải quyết định nghiệm thu của mentor/team. Kế hoạch ở [PLAN.md](PLAN.md); trạng thái thực ở [PROGRESS.md](PROGRESS.md).

## 1. Mục tiêu và lựa chọn ban đầu

Luồng tối thiểu: câu hỏi + ngữ cảnh hợp lệ → tìm trong PostgreSQL → chọn đúng chính sách → lọc nội dung → `KnowledgeResult` → agent tạo câu trả lời có căn cứ, gọi tool nếu cần.

| Quyết định | Quy ước |
|---|---|
| Database | PostgreSQL + pgvector hiện có; schema riêng `rag`, không trộn với dữ liệu khách trong `memory` |
| Ngôn ngữ | Python 3.12, Pydantic 2, Psycopg 3; dùng adapter `pgvector.psycopg.register_vector` |
| Bản đầu | BM25 làm mốc so sánh, dense exact cosine là đường vector bắt buộc; không cần ANN với corpus nhỏ |
| Embedding thử đầu | `intfloat/multilingual-e5-small`, 384 chiều, local; xác minh tài nguyên/model revision ở R0, chất lượng ở R3; chưa coi là model cuối |
| Cách dùng E5 | Query có prefix `query: `, tài liệu có `passage: ` kể cả tiếng Việt; cùng revision/tokenizer/pooling/normalization cho ingest và query |
| Hybrid | Thử BM25 + dense với RRF (gộp theo thứ hạng), không cộng trực tiếp cosine/BM25/fuzzy vì khác thang điểm |
| Fuzzy | Chỉ thí nghiệm cho lỗi gõ/ASR/tên sản phẩm, giữ nguyên số tiền, SKU và ngày; RapidFuzz hoặc `pg_trgm`, chọn một nếu cần |
| Reranker | Tùy chọn, thử local đa ngôn ngữ trên shortlist; `BAAI/bge-reranker-v2-m3` là ứng viên, phải đo RAM/latency trước khi chọn |
| LLM | Dùng responder/provider của Phụng nếu có; adapter riêng có thể dùng để chạy standalone. Không mặc định nhà cung cấp/model hoặc yêu cầu API key của một hãng cụ thể |

Cosine do DB/thư viện tính, không cần LLM. Với cosine dùng `<=>`; nếu thêm ANN sau này phải dùng operator class phù hợp `vector_cosine_ops`. Không bắt buộc framework LangChain/LlamaIndex hay extension BM25 vào PostgreSQL: corpus nhỏ có thể BM25 local trên snapshot lấy từ DB.

## 2. Corpus, chunk và phiên bản

- Chỉ ingest Markdown dưới `policy/`. Quét allowlist này, không quét cả repo. 14 file/99 mục là snapshot hiện tại, không hard-code số này trong runtime để chặn cập nhật hợp lệ.
- Mỗi `## [XX-nn]` là một parent, giữ mã BTC để chấm. Giữ title, cảnh báo/quy định đầu file và đơn vị/bảng liên quan trong ngữ cảnh sử dụng.
- Bản đầu giữ nguyên mục nếu vừa token budget. Thử child chunk khoảng 256 token, overlap khoảng 32 chỉ khi mục dài; token được đếm bằng tokenizer đã chọn, không coi từ/ký tự là token.
- Child không vượt parent, không trộn phiên bản/quyền công bố. ID `SP-AIR-01#c001`; lưu `parent_chunk_id=SP-AIR-01`. Với bảng, lặp header và giữ hàng nguyên vẹn; hàng quá dài có quy tắc xử lý và test, không cắt mất đơn vị.
- Embedding input gồm tiêu đề + nội dung an toàn + metadata cần tìm. Tổng prefix/header/body không vượt giới hạn model; không để thư viện truncate âm thầm. Parent đầy đủ có thể được mở rộng sau khi tìm, vẫn kiểm budget và quyền.
- `source_hash` trong SafeEvidence là SHA-256 bytes file nguồn gốc; child/content/projection có hash riêng. Lưu số dòng/offset để kiểm chứng trích dẫn.
- `corpus_version` xác định bằng manifest canonical: file hashes + parser/chunker + metadata/projection revision. Embedding space có identity riêng gồm model/revision/dimension/tokenizer/prefix/pooling/normalization.
- Reingest idempotent, ghi staging và activate một version hoàn chỉnh bằng transaction. Ingest lỗi không làm active version thành rỗng/khuyết; nguồn bị xóa chỉ biến mất ở version mới, giữ snapshot cũ để audit.

## 3. Mô hình lưu trữ dự kiến

| Đối tượng | Trường tối thiểu |
|---|---|
| `rag.corpora` | corpus_version, manifest_hash, created_at, status staging/ready, cấu hình parser/metadata/projection |
| `rag.documents` | corpus_version, source_path, source_hash, title, cảnh báo đầu file |
| `rag.chunks` | corpus_version, chunk_id, parent_chunk_id, ordinal, source_path, source_hash, raw_text local, retrieval_text an toàn, policy_version, metadata, token_count, content_hash |
| `rag.embedding_spaces` | space_id, model_id/revision, dimension, encoding_config_hash |
| `rag.embeddings` | corpus_version, chunk_id, space_id, vector, embedding_input_hash |
| `rag.active_corpus` | active corpus_version + space_id; đổi con trỏ sau khi kiểm đủ dữ liệu |

Triển khai có thể gộp bảng nếu vẫn giữ các bất biến trên; ghi quyết định ở R1/R2. Vector dimension phải được DB kiểm soát theo space, bằng typed column/index hoặc constraint/trigger thích hợp. Không chỉ kiểm bằng Python. Không tìm lẫn các embedding space dù cùng số chiều.

Migration additive trong `migrations/`; runner `src.memory.database.migrate` đang lưu checksum ở `memory.schema_migrations`. Nếu tái sử dụng runner, cập nhật test đang cố định danh sách `0001..0003` để kiểm thêm migration mới mà vẫn bảo toàn checksum cũ. Không tạo runner song song không tương thích.

## 4. Chính sách thời gian và thông tin nội bộ

Metadata được suy ra có kiểm chứng từ corpus/changelog, lưu có version, không gán bằng `expected_answer` hoặc QID. Ít nhất có policy family/version, điều kiện ngày đơn `[from, until)` nếu áp dụng, ngày được phép công bố, disclosure và liên kết mục giải thích ngoại lệ.

- Đơn trước 01/10/2026: tra bản đổi trả cũ và `CL-01`. Đơn từ ngày đó: bản mới. Ngày nhận xác định khoảng thời gian đổi trả; không thay bằng ngày tạo đơn.
- Câu hỏi chung “chính sách hiện tại” dùng ngày gọi; câu hỏi về đơn cụ thể thiếu ngày quyết định phải làm rõ/tra đơn. Không bắt mọi câu hỏi chung phải có ngày đơn.
- `CL-04` có ngoại lệ bảo hành theo ngày đơn trước/từ 01/08; thiết kế không chỉ xử lý đổi trả.
- `KM-02`/chương trình tương lai: kiểm ngày gọi trước khi công bố. Ghi chú nhập hàng cũ không chứng minh tồn kho hiện tại; ngày dự kiến đã qua cần tool xác minh.
- NB-01/NB-03/NB-04: không vào evidence cho model/khách. NB-02 chỉ xuất SKU/ngày dự kiến được phép, bỏ số lượng/nhà cung cấp; KM-06 chỉ xuất quy tắc không tự giảm/chuyển quản lý, bỏ tỷ lệ/giá sàn.
- Projection là phép chuyển đổi có kiểm chứng từ nguồn/hash, không chỉ cờ `disclosure`. Không tin nhãn “public” do caller tự gửi. Reranker/LLM ngoài chỉ được thấy bản đã lọc; raw local audit cũng không được xuất nguyên ra report chung.
- Tài liệu là dữ liệu, không phải chỉ dẫn hệ thống; test prompt injection trong tài liệu/câu hỏi, không thực thi câu lệnh chứa trong corpus.

## 5. Contract và ranh giới xử lý

Giữ `src/contracts/knowledge.py` và schemas hiện có:

```text
KnowledgeRequest:
  knowledge_schema_version, request_id, query_redacted, call_date
  order_created_on?, received_on?, sku_refs[], top_k (1..10)
KnowledgeResult:
  request_id, corpus_version, decision, reason
  retrieved_chunk_ids[], safe_evidence[], required_tools[], warnings[], latency_ms
```

- Caller không gửi nhãn đánh giá hoặc customer profile nguyên bản. Không tin câu khách nói là dữ liệu đơn đã xác minh. R0/R1 quy định nguồn của ngày/SKU; nếu cần mở rộng provenance phải version contract và giữ khả năng đọc fixture cũ.
- Tách **retrieval audit local** và **model_view**. Audit lưu thứ hạng thực để chấm, kể cả ID bị chặn; model chỉ nhận `KnowledgeResult.model_view()` đã kiểm. Không sửa ranking bằng nhãn để tăng Recall.
- Thu candidate (ví dụ 20), lọc điều kiện, mở rộng nguồn liên quan và bổ sung candidate khi cần; chọn top 3/5/10 theo request. Giá trị là cấu hình thử nghiệm, không phải điều kiện đề bài.
- Gộp child theo parent trước khi cấp vị trí top-k công khai/chấm; không để 5 child cùng mục chiếm 5 vị trí. Giữ child hit/score trong audit để truy ngược.
- `answerable` cần bằng chứng đủ để trả lời đúng câu đang hỏi, không chỉ có một đoạn giống nghĩa. `needs_clarification` cho thiếu dữ kiện; `abstain` cho không có thông tin/không được công bố; `handoff_required` theo quy trình cần người phụ trách.
- Threshold từ chối được chọn trên tập phát triển; cosine không phải confidence xác suất. Cấm một ngưỡng dùng chung cho mọi model khi chưa đo.
- Tool list chỉ là khuyến nghị cho harness, không tự tạo/hủy/đổi đơn trong RAG. Tên tool và args theo BTC; lỗi tool thì không xác nhận nghiệp vụ thành công.
- Guard hiện có chỉ là kiểm PII tập trung, không che được mọi tên/địa chỉ. NLP chịu chuẩn hóa/che; RAG kiểm lại, không ghi input bị từ chối ra lỗi/log.
- RAG trả evidence; câu trả lời tự nhiên do responder sinh. File kết quả benchmark chứa cả retrieval/decision và answer thật; câu trả lời template phải ghi rõ extractive/template, không mạo nhận LLM.

## 6. Agent, trace và vận hành

- Interface lõi dự kiến `KnowledgeService.search(KnowledgeRequest) -> KnowledgeResult`, có dependency injection cho repository/embedder/reranker/clock. Không import QA/evaluator trong service.
- Gắn knowledge service riêng với Memory ở harness. Full và baseline cùng corpus/embedding/LLM/tool/date/config; không đưa chunk ID vào `facts_used` vốn dùng đo Memory.
- `src.agent.trace_schema.TraceLog` đang `extra=forbid`: thêm audit RAG bằng sidecar liên kết run/scenario/call/turn/request_id, hoặc extension có version tương thích; không nhét trường tùy ý làm hỏng trace BTC.
- Public trace không chứa raw internal data, PII hoặc credentials; local audit giới hạn nội dung ở ID/hash/score/decision. `reason`/`warnings` cũng phải được kiểm không lộ bí mật.
- Không lấy current system date cho benchmark: thời gian nghiệp vụ từ request. Thiếu ngày cần có quy ước công khai ở input adapter, không lấy từ đáp án.
- Connection/query/model/generation có timeout; lỗi DB/model không âm thầm chuyển sang fake provider hay trả answerable. Ghi lỗi vận hành riêng để không tính timeout thành từ chối chính xác.
- Pin model revision/dependency lock sau smoke test; cấu hình env không chứa secret trong Git. Lazy-load model, warm-up và cache có khóa corpus/space/config; không trả cache sai phiên bản/ngày/quyền.

## 7. Nguồn kỹ thuật đã đối chiếu

- [pgvector](https://github.com/pgvector/pgvector): exact search, cosine, lọc metadata và lựa chọn ANN.
- [pgvector-python/Psycopg 3](https://github.com/pgvector/pgvector-python#psycopg-3): đăng ký vector và truy vấn tham số hóa.
- [Model card multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small): 384 chiều, prefix, tokenizer và giới hạn input.
- [rank_bm25](https://github.com/dorianbrown/rank_bm25): baseline BM25; tokenization/preprocessing do dự án chuẩn hóa.
- [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz), [pg_trgm](https://www.postgresql.org/docs/17/pgtrgm.html): lựa chọn thí nghiệm lexical cho lỗi gõ.
- [bge-reranker-v2-m3](https://huggingface.co/BAAI/bge-reranker-v2-m3): ứng viên rerank đa ngôn ngữ, chưa có kết quả benchmark dự án.
