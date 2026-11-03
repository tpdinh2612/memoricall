# R3 — Embedding local và dense exact cosine

Phạm vi: mở rộng repository/compiler/CLI R2, chưa triển khai R4. Xem
[PROGRESS.md](PROGRESS.md) và [artifact R3](../../artifacts/rag/r3-20261103/).
Gate vận hành model + DB và chất lượng semantic được báo riêng. Có vector thật
không đồng nghĩa chọn đúng chính sách hoặc trả lời đúng.

## Model và identity

Dùng lại config/lock/cache R0/R2: `intfloat/multilingual-e5-small`, model và
tokenizer revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, CPU float32,
384 chiều, attention-mask mean pooling và L2 normalization. Theo
[model card tại revision đã pin](https://huggingface.co/intfloat/multilingual-e5-small/raw/614241f622f53c4eeff9890bdc4f31cfecc418b3/README.md),
query có `query: `, passage có `passage: ` kể cả tiếng Việt. Compiler R1 đã thêm
passage prefix vào `retrieval_text`; embedder không thêm lần hai. Tokenizer tính
cả special tokens; input vượt 512 token bị từ chối, không truncation.

`LocalEmbedder` không import torch/transformers hoặc load/download khi import,
khởi tạo hay collect test. Lần encode đầu kiểm SHA-256 sáu file cache đã xác minh
R0/R2 và phiên bản dependency trong lock, rồi load đúng snapshot với
`local_files_only=True`, safetensors, `trust_remote_code=False`. Cache hỏng/thiếu
là lỗi, không tải sửa tự động. LRU tối đa 256 input trong mỗi instance, khóa
`(space_id, embedding_input_hash)`; không ghi query cache xuống disk. Batch size
giữ cấu hình hiện có (1), không tự thay config để làm đẹp latency.

Space ID toán học giữ nguyên config R0. DB lưu thêm full encoding config,
model/tokenizer file hashes, encoder revision, torch/transformers version và hash
cấu hình này. Scheduling/cache location không đổi space. `embedding_input_hash`
dùng hàm `digest()` canonical hiện có của repo trên **toàn bộ chuỗi đã prefix**,
bằng `content_hash` của chunk; đây là SHA-256 canonical JSON string, không phải
SHA-256 raw UTF-8. `input_set_hash` khóa tập child ID → input hash.

Manifest vẫn hash **mọi `src/rag/*.py`**, không bỏ kiểm tra hay sửa manifest cũ.
Thêm/sửa code R3 tạo corpus version mới dù nguồn/chunk text không đổi. Artifact
live ghi code hashes chính xác; mỗi lần chạy demo tạo file UUID mới. Bản R3 trước
khi chỉnh guard type được giữ như lịch sử, bản cuối được chỉ rõ trong PROGRESS.

## Database và transaction

Migration additive `0005_rag_dense.sql` dùng runner/checksum hiện có. Không sửa
0001..0004. Theo [adapter Psycopg 3](https://github.com/pgvector/pgvector-python#psycopg-3),
dense connection đăng ký `pgvector.psycopg.register_vector` và bind `Vector`.

- `rag.embedding_spaces`: space, dimension, full config + config hash.
- `rag.embeddings`: corpus/child/space, dimension, vector, input hash. FK tới
  đúng content hash của child và `(space_id, dimension)`. CHECK so vector dimension
  với dimension và norm gần 1; pgvector tự chặn NaN/Infinity, CHECK chặn zero.
  Trigger chặn space khác manifest kể cả cùng dimension.
- `rag.dense_corpora`: readiness riêng cho từng `(corpus_version, space_id)`;
  trigger từ chối tập embeddings rỗng/thiếu hoặc sai space. `rag.corpora.status`
  tiếp tục là `staging`/`lexical_ready`, không đổi nghĩa trạng thái R2.

`ingest --dense` chạy trong transaction writer R2: staging lexical → encode →
ghi vector → đọc lại toàn bộ vectors/config/input hashes → kiểm nguồn lần cuối →
activate. Lỗi rollback, giữ active cũ. Duplicate ingest xác minh vectors đã lưu,
không gọi embedder/load model lần nữa. Lexical ingest/query vẫn hoạt động với
schema 0004; dense yêu cầu migrate tường minh, không tự migrate lúc query.

Dense read/query dùng read-only repeatable-read, ghim corpus active hoặc version
caller chỉ định. Kiểm lại full snapshot và toàn bộ vector readiness trước encode
query. Corpus trống/thiếu vector/sai space/model lỗi không fallback sang BM25.
BM25 vẫn là mode mặc định, dùng nguyên tokenizer/config/ranking R2.

## Exact ranking và audit

SQL dùng `<=> %s`, filter corpus/space và LIMIT đều bind parameters. Theo
[pgvector](https://github.com/pgvector/pgvector#querying), cosine distance đổi
thành score `1 - distance`; score không phải xác suất. Chưa có ANN/reranker.
Xếp distance tăng dần, hòa điểm theo child ID collation `C`. Với corpus nhỏ,
đọc toàn bộ child ranking rồi gộp parent, bảo đảm các child cùng parent không
chiếm hết top-k. `hits` có parent duy nhất; `child_hits` giữ rank/ID/score/hash/
source path của toàn bộ child, kể cả child bị gộp.

CLI chỉ xuất text an toàn khi có `--show-text`, dùng cho audit local trước R4;
luôn ghi `policy_filter_applied=false`, `answer_generated=false`. Có thể thấy
bản cũ và bản mới cùng lúc. Không dùng candidate đầu làm verdict hay gửi trực
tiếp cho responder. Quan hệ related parents thuộc metadata R1; R3 giữ ranking
thuần, chưa mở rộng evidence/policy (R4).

## Tái lập

Từ repo, dùng DB local đã được kiểm riêng và cache đã pin:

```powershell
$env:RAG_DATABASE_URL = ((Get-Content .env.example | Where-Object { $_ -like 'DATABASE_URL=*' }) -split '=', 2)[1]
# Read-only trước mọi migration/ingest; check có thể exit 1 vì chưa yêu cầu model smoke.
.venv/Scripts/python.exe scripts/rag_cli.py check
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense --dry-run
.venv/Scripts/python.exe scripts/rag_cli.py migrate
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dense
.venv/Scripts/python.exe scripts/rag_cli.py verify-dense --warm-query 'Áo chật muốn đổi cỡ khác có tốn tiền không?'
.venv/Scripts/python.exe scripts/rag_cli.py query 'Áo chật muốn đổi cỡ khác có tốn tiền không?' --mode dense --top-k 5 --show-text
.venv/Scripts/python.exe scripts/rag_cli.py query 'đổi size lần đầu'
.venv/Scripts/python.exe scripts/rag_cli.py query 'đổi cỡ áo' --mode dense --space-id ('f' * 64)
```

Lệnh cuối phải exit 1 với `EMBEDDING_SPACE_MISMATCH`. Các SQL xem dimension,
hash/source/norm ở [R3_DEMO.sql](R3_DEMO.sql). Chưa thao tác UI VS Code ở R3;
bằng chứng DB ở artifact là SELECT thực qua Psycopg.

```powershell
# Demo có read-only precheck, hai migrate/reingest, model thật từ cache,
# đọc lại/recompute đủ vectors ở process mới, query mới và negative demos.
.venv/Scripts/python.exe scripts/rag_r3_demo.py
$env:RAG_TEST_ADMIN_URL = $env:RAG_DATABASE_URL
.venv/Scripts/python.exe scripts/rag_r3_verify.py
```

Runner test chỉ tạo/drop DB UUID do chính nó sở hữu, kể cả regression Memory;
không đặt TEST_DATABASE_URL vào DB live. Basetemp/report directory UUID mới,
fail nếu required tests bị skip. Fake embedder trong `test_r3.py` chỉ kiểm
dimension/space/roundtrip/cosine/transaction/unique parent, không chứng minh
chất lượng semantic. `verify-dense` là kiểm **model thật**: đọc toàn bộ vectors
từ DB, encode lại toàn bộ passages và so sai số ≤1e-5. Demo còn so hash vector
ở process khác, query lặp và cache hit thực. Mỗi subprocess demo timeout 180 s;
DB connect timeout 3 s, statement timeout 3000 ms. In-process inference là
synchronous local, chưa có worker cancellation/deadline service của R4.

## Giới hạn đã quan sát

Smoke bốn câu độc lập, không đọc QA labels: có case tìm đúng chủ đề, có case
bản cũ đứng đầu hoặc lệch thanh toán → đổi trả; xem review/timing trong artifact
và PROGRESS. Không sửa corpus/expected labels, hard-code IDs hay tự bật hybrid để
che lỗi. Chưa đo benchmark 60 QA/p95, chưa chọn threshold, chưa generation/agent.
Provider/provenance và Q57/Q43/COD vẫn mở. R3 chứng minh đường vector thật; chất
lượng lựa chọn phiên bản/answer và tích hợp chưa đạt. Dừng trước R4.
