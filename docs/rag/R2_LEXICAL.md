# R2 — PostgreSQL ingest và baseline BM25

Ngày 03/11/2026, nhánh `feat/rag-pipeline`, HEAD bắt đầu
`93d8c4537328a2a1f2b7ceb772969f303aed7c2d` (đã có R0/R1 của người dùng).
Không commit/push/đổi nhánh/reset DB, volume hay Memory. R0/R1 và artifact lịch sử
được giữ nguyên. Kết quả thực ở [PROGRESS.md](PROGRESS.md) và
[live-demo.json](../../artifacts/rag/r2-20261103/live-demo.json).

## Dữ liệu và transaction

Migration additive `0004_rag_lexical.sql` dùng runner
`src.memory.database.migrate`, sổ checksum `memory.schema_migrations`. Không sửa
bytes/checksum `0001..0003`. Migration chạy trong transaction có advisory lock
của runner; CLI `migrate` phải gọi tường minh, `check`/`query`/dry-run không migrate.

- `rag.corpora`: manifest an toàn đầy đủ, cấu hình lexical/hash, trạng thái
  `staging` hoặc `lexical_ready` và thời điểm tạo.
- `rag.documents`: đường dẫn/hash file theo corpus version. Không lưu tiêu đề
  hay header raw vì một file có thể chứa nội dung nội bộ.
- `rag.chunks`: **text an toàn thực**, có prefix/header/heading từ R1, content hash,
  projection hash, parent/child, ordinal, số token, metadata/revision/provenance
  và source spans. Không có cột raw nội bộ. Parent audit-only chỉ có ID/hash/
  metadata/vị trí trong manifest, không có text trong BM25.
- `rag.active_corpus`: con trỏ singleton; FK và trigger từ chối trỏ staging.

`DryRun.database_snapshot()` mở rộng chính compiler R1. Mỗi chunk phải qua lại
`model_evidence()` để tính projection/chunk từ nguồn đã review và tokenizer cache
thật; manifest chỉ chứa hash không được dùng thay text. Nguồn/metadata drift,
quyền sai, hash sai hay vượt budget gây lỗi trước khi nhập.

Repository khóa các writer bằng `pg_advisory_xact_lock(16002002)` rồi ghi staging,
đọc lại **toàn bộ** documents/chunks, kiểm manifest identity, tập ID, hashes,
text, metadata, spans và so sánh với payload đã compile. Kiểm nguồn/metadata
lần cuối trong transaction, đánh dấu lexical-ready rồi đổi con trỏ. Lỗi ở bất kỳ
bước nào rollback cả dữ liệu/con trỏ. Đối chiếu thứ tự bằng Python Unicode để
không phụ thuộc collation PostgreSQL. SQL dùng bind parameters; tên bảng cố định.

Ingest lại cùng version kiểm toàn bộ snapshot rồi trả `duplicate`, không thêm
rows; có thể activate lại version cũ đã kiểm. Nguồn thêm/đổi/xóa cần review metadata
hash/revision tương ứng, tạo version mới, giữ snapshot cũ để audit. Không chặn
runtime bằng số 99/97. Corpus R2 hiện tại có identity mới
`043709d4013d0f65a8b150c8a7c5eacfe4ca32922f1268d77cea5d5eb7729535`
vì manifest R1 hash cả code `src/rag/*.py`, nay có mở rộng R2. Nguồn chính sách,
metadata review, cấu hình embedding và tokenizer vẫn nguyên; không sửa manifest R1.

## Lexical-ready và dense-ready

**Lexical-ready** nghĩa là snapshot có đủ nội dung an toàn đã kiểm, được activate
trong PostgreSQL và đọc lại để tìm BM25. Không đồng nghĩa đủ bằng chứng trả lời.
**Dense-ready** còn cần đầy đủ embeddings cùng space/revision/dimension và kiểm
dense search thực ở R3. R2 không tạo vector giả hoặc đánh dấu dense-ready;
`snapshot(dense=True)` báo `DENSE_NOT_READY_R2`, không fallback.

BM25 dùng `rank-bm25==0.2.2` trong lock đã pin, BM25Okapi `k1=1.5, b=0.75,
epsilon=0.25`. Tokenizer lexical `vi-nfc-lower-syllable/1`: NFC, lowercase,
tách âm tiết theo Unicode, giữ chuỗi SKU/số/ngày có `-./`, không stemming hay
stopword. Đây là tokenizer lexical riêng; tokenizer model R1 vẫn dùng để kiểm
budget. Cấu hình gồm regex, Unicode version và SHA-256 code tokenizer/ranking;
hash cấu hình lưu cùng corpus. Khác cấu hình/package là lỗi yêu cầu reingest.

`snapshot()` dùng repeatable-read/read-only, ghim version active rồi chỉ lấy rows
cùng version. Tiến trình query không đọc policy/QA/tokenizer model. Index BM25
trong bộ nhớ thuộc đối tượng snapshot, khóa `(corpus_version, lexical_config_hash)`;
không có cache toàn cục/disk hoặc reuse index qua version. Mỗi CLI mới đọc DB và
build index lại. Xếp score giảm dần, hòa score theo chunk ID, bỏ score ≤0, gộp
child theo parent bằng child có score cao nhất. Output chỉ có IDs/score/nguồn/hash.

Đây là baseline ranking trước policy engine R4: chưa lọc ngày hiệu lực/publish
date tại query, nên có thể thấy cả bản cũ/mới. Không đưa text candidate thẳng tới
model/responder; CLI ghi `policy_filter_applied=false`, `answer_generated=false`.
Không đọc QA để ranking, không sửa BTC để giải quyết Q57/Q43/COD.

## Chạy lại và demo

Từ repo, dùng `.venv/Scripts/python.exe` và cache R0, không tải lại model:

```powershell
$env:RAG_DATABASE_URL = ((Get-Content .env.example | Where-Object { $_ -like 'DATABASE_URL=*' }) -split '=', 2)[1]
# DSN example chỉ dành DB local đã kiểm; môi trường khác đặt DSN riêng.
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dry-run --output reports/rag/r2/manifest.json
.venv/Scripts/python.exe scripts/rag_cli.py migrate
.venv/Scripts/python.exe scripts/rag_cli.py ingest
.venv/Scripts/python.exe scripts/rag_cli.py ingest
.venv/Scripts/python.exe scripts/rag_cli.py query 'đổi size lần đầu' --top-k 5
.venv/Scripts/python.exe scripts/rag_cli.py query 'đổi size lần đầu' --top-k 3
```

Kiểm DB chỉ đọc trước bằng `database_check(load_config())`, như
`scripts/rag_r2_demo.py`; không dùng exit code `check` thiếu model smoke để kết
luận DB hỏng. Script demo **có migrate/ingest thực**, không khởi động/reset DB,
chạy fingerprint Memory trước/sau và các CLI trên bằng tiến trình độc lập:

```powershell
.venv/Scripts/python.exe scripts/rag_r2_demo.py
```

Mở [R2_DEMO.sql](R2_DEMO.sql) trong VS Code, chọn server local/database
`telesale_memory` đã lưu, chạy SELECT để xem `rag.documents` và `rag.chunks` active.
Không mở raw nội bộ hoặc SELECT dữ liệu khách để demo. Đối chiếu
[live-demo.json](../../artifacts/rag/r2-20261103/live-demo.json): 14 documents,
97 chunks từ 91 projected parent, 8 audit-only; `DT-03` score **9.265008** đứng đầu,
nguồn `policy/chinh-sach-doi-tra.md`; tiếp theo `CL-01`, `DT-OLD-03`.
Việc xuất hiện bản cũ là giới hạn ranking trước R4, không phải verdict chính sách.
Một query có search_ms khoảng 1,64 ms, process khoảng 573 ms trên máy R0;
không dùng hai lượt demo để kết luận p95 hay chất lượng QA.

Mở `tests/rag/test_r2.py::test_reingest_versions_deletion_rollback_restart_and_memory`:
nhập corpus thật hai lần → hai corpus fixture nguồn đổi/xóa → kiểm lịch sử →
tiêm lỗi **sau ghi và đọc staging** → active vẫn bản trước, không còn rows version
lỗi → tiến trình CLI mới đọc lại corpus đầu cho cùng IDs/scores. Test riêng
`test_partial_staging_readback_rolls_back` xóa một chunk staging do test tạo,
kiểm phát hiện thiếu và rollback cả transaction. Chỉ synthetic sources thuộc
`tmp_path` được sửa/xóa; không sửa corpus BTC thật.

## Kiểm thử và ownership DB

```powershell
$env:RAG_TEST_ADMIN_URL = $env:RAG_DATABASE_URL
.venv/Scripts/python.exe scripts/rag_r2_verify.py
```

`RAG_TEST_ADMIN_URL` chỉ dùng tạo DB `test_rag_r2_<UUID>`; mọi migrate/ghi test ở
DB đó, cleanup đúng tên vừa tạo bằng Identifier, không reset schema/database
người dùng. Runner `rag_r2_verify.py` tạo thêm DB UUID làm TEST_DATABASE_URL cho
regression Memory, luôn dùng basetemp UUID mới và cleanup DB của chính nó.
Cần quyền CREATE DATABASE. Runner thiếu biến thì exit 2; khi gọi pytest trực
tiếp thiếu biến thì test DB skip có lý do,
không tính live gate. Có biến nhưng kết nối/quyền sai thì fail, không skip.
Test upgrade từ 0003 có sentinel Memory không rỗng, checksum so với R0;
regression `tests/test_memory_migrations.py` kiểm cả clean và upgrade từ 0001,
phải đặt `TEST_DATABASE_URL` vào DB test riêng do người chạy sở hữu. Không đặt
biến này vào DB live vì fixture cũ sẽ migrate DB được chỉ định.

Lượt nghiệm thu chạy cả hai nhóm trên DB UUID riêng, **71 passed, 0 skipped**;
JUnit/log local `reports/rag/r2/final-tests.*`, tóm tắt/hash ở artifact checks.
Fake cursor chỉ kiểm SQL bind ở unit test; fixture corpus tổng hợp kiểm negative
cases; corpus thật dùng tokenizer cache thật; PostgreSQL thật kiểm transaction/
restart/upgrade. Không fake embedder/model/agent và không chạy model forward.

Giữ nguyên split 40/20, acceptance targets và các phụ thuộc mở của R0. R2 đã
đạt gate lexical trong môi trường hiện tại; chưa đạt retrieval dense/service/
integrated/toàn bộ RAG. Dừng trước R3 theo yêu cầu.
