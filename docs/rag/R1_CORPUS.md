# R1 — Corpus, metadata, projection và dry-run

Thực hiện ngày 03/11/2026 trên `feat/rag-pipeline`, giữ HEAD/base R0
`8fe93f6b3c785fcd776034e68fbbbb0ca716d061`. Trạng thái nghiệm thu và kết quả
kiểm tra ở [PROGRESS.md](PROGRESS.md), bằng chứng ở
[`artifacts/rag/r1-20261103/`](../../artifacts/rag/r1-20261103/).

## Ranh giới và dữ liệu

`src/rag/corpus.py` chỉ đọc file trực tiếp `policy/*.md`, từ chối đường dẫn
ngoài allowlist, symlink, UTF-8 lỗi, heading thiếu mã và ID trùng trong/giữa file.
Không quét repo, catalog, QA, authoring fixtures hoặc snapshot Memory. Runtime
không nhận QID hay đáp án evaluator để chọn dữ liệu.

Mỗi heading BTC là một `Parent`. Header đầu file, heading và body giữ nguyên
Unicode, Markdown, CRLF, bảng và đơn vị; không chuẩn hóa lại raw text. Vị trí gồm
dòng một-based, cuối dòng inclusive, và offset byte UTF-8 `[start, end)` trên file
gốc. `source_hash` là SHA-256 bytes file gốc. Raw chỉ tồn tại trong đối tượng
local; manifest chia sẻ chỉ chứa IDs, metadata, hashes và vị trí. Không serialize
dataclass `Parent`/`Chunk` tùy tiện; dùng `DryRun.manifest()` hoặc `demo()`.

## Metadata có review và nguồn

`config/rag_metadata.json` là bản review gắn hash từng file nguồn, không phải
nguồn chính sách mới. Hash thay đổi, file bị thiếu/thêm hoặc dependency bị thiếu
đều yêu cầu review, không kế thừa quyền public từ tên file hay từ caller. Việc
cập nhật corpus hợp lệ không bị runtime chặn ở con số 99; cần cập nhật bản review
đúng nguồn và revision. Snapshot 99 chỉ cố định trong regression test.

Metadata lưu family, phiên bản, ngày hiệu lực, khoảng ngày đơn `[from, until)`,
ngày được phép công bố nếu có, quyền, related parents, temporal rules và ngoại lệ
ngày đơn có cấu trúc. Mỗi trường có provenance tới header/mục/changelog với
hash và vị trí; revision gồm nhãn review và SHA-256 file quy tắc.

- Đổi trả cũ/mới nối `CL-01`, ranh giới ngày đơn 01/10/2026. Bản cũ không được
  suy ra ngày bắt đầu chỉ từ nhãn phiên bản theo tháng. Ngày nhận vẫn cần riêng
  để tính cửa sổ đổi trả; R1 không xác nhận điều kiện đổi trả.
- `BH-01` nối `CL-04`, giữ hai ngoại lệ bảo hành thân máy RO Karofi/Kangaroo theo
  ngày đơn trước/từ 01/08. Giữ quy định catalog là nguồn ưu tiên.
- `KM-01/02` giữ quy tắc hiệu lực/chưa công bố và dependency nguồn. Không tự đặt
  ngày bắt đầu cho từng chương trình khi `policy/` không cung cấp; `publish_from`
  chưa biết là `null`, không phải chứng nhận chương trình có thể công bố ngay.
- Forecast của `NB-02` chỉ là ngày dự kiến; không suy ra còn hàng. Các ngày chỉ
  ghi ngày/tháng được giữ nguyên, không tự thêm năm. Mốc đã qua cần kiểm tool
  ở service R4, không tiếp tục hứa hàng từ ghi chú cũ.
- Xung đột COD tại đúng giới hạn vẫn được đánh dấu cần review, không tự sửa BTC.

Đây là metadata/đồ thị dependency cho R4, chưa phải query-time policy engine.

## Projection và ranh giới evidence

`projection.py` kiểm lại bytes/hash/parent và nguồn phụ thuộc khi project.
`NB-01/03/04` không có projection. Cả file hành chính `noi-quy-nhan-vien.md`
được giữ audit-only theo disclaimer đầu file; tổng audit-only là 8 parent.

`NB-02` dùng các fragment duy nhất đã review từ nguồn, chỉ giữ tên/SKU có sẵn
và ngày dự kiến/chưa có ngày. Không xuất số lượng, nhà cung cấp, trạng thái tồn
kho cũ hay raw header confidential. Header thay thế chỉ rõ giới hạn dự kiến.
`KM-06` giữ nguyên header công khai và disclaimer ưu tiên promotions của file,
thay tiêu đề chứa thông tin nội bộ; body chỉ giữ quy tắc không tự giảm và chuyển
quản lý. Phần tỷ lệ/giá sàn không đi vào retrieval input hoặc evidence.

Projection có hash/revision và mapping từng fragment về byte nguồn. Public
projection giữ nguyên nội dung cùng header; raw và bản an toàn có identity riêng.
`model_evidence()` tính lại projection/chunk/metadata từ nguồn, không tin cờ
`public`, hash do caller khai hay `SafeEvidence` tự tạo. Nó kiểm cả child text,
parent, version/quyền, vị trí và token budget trước khi tạo contract evidence.
API `KnowledgeRequest -> KnowledgeResult` và schema không đổi. Đây là cổng xuất
evidence tĩnh; chưa có service nhận request hoặc LLM thực sự sử dụng evidence.

## Chunk và tokenizer

`PinnedTokenizer` lazy-load **tokenizer thật**, offline, từ cache/revision R0:
`intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3`.
Không tải model, không chạy forward, không fallback tokenizer giả. Thiếu
dependency/cache là lỗi; manifest ghi hashes của bốn file tokenizer thực.

Input gồm `passage: ` + header + heading + body + special tokens. Mục vừa giới
hạn model 512 token giữ nguyên, kể cả khi dài hơn mục tiêu child 256. Chỉ mục
vượt 512 mới chia, dùng mục tiêu 256/overlap tối đa 32 token cho body. Overlap
giữ nguyên đơn vị cấu trúc; có thể bằng 0 giữa hàng bảng dài, còn header bảng
luôn lặp lại. Không cắt hay decode token IDs để dựng lại Unicode.

Bảng lặp header/đơn vị, giữ hàng nguyên vẹn. Hàng vượt 256 nhưng vừa 512 được
giữ và ghi `target_exceptions`; hàng vượt 512 hoặc context quá lớn bị báo lỗi
cần review. Không bỏ disclaimer để làm vừa budget. Kiểm coverage của toàn body
sau chia, lưu character ranges trên projected body và byte spans nguồn cho từng
child. Prefix/header/body được đếm lại với `truncation=False` trước xuất.

Snapshot thực: 99 parent, 91 parent được project, 8 audit-only. 90 parent giữ
nguyên; `SP-AIR-01` dài 516 token được chia thành 7 child, mỗi child 216–224
token. Tổng **97 retrieval chunks = 90 nguyên mục + 7 child**, không phải 97
parent. Không có child vượt mục tiêu 256 trong snapshot này. Fixture tổng hợp
kiểm riêng hàng vượt 256 nhưng vừa 512, và hàng vượt cả giới hạn model.

## Dry-run, manifest và demo

Từ thư mục repo, dùng lại venv/cache R0, không cần DB hay API key:

```powershell
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dry-run --output reports/rag/r1-demo/manifest.json
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dry-run --demo KM-06 --output reports/rag/r1-demo/demo.json
```

CLI exit 0 khi compile hoàn chỉnh; lỗi nguồn/metadata/tokenizer/budget là exit 1;
config hoặc cú pháp CLI lỗi là exit 2. Không có chế độ ingest DB trong R1. File
output chỉ được ghi dưới `artifacts/rag` hoặc `reports/rag`. Không có raw text
trong manifest; `--demo` chỉ thêm evidence đã kiểm, audit-only trả `null`.

Corpus version là hash manifest canonical gồm source files, code/parser/chunker/
projection revision, metadata rules, config, tokenizer identity, parent/chunk
hashes và vị trí. Không chứa timestamp hay đường dẫn tuyệt đối máy trong identity.
Cùng bytes/config/code/tokenizer cho manifest giống từng byte qua tiến trình mới.
Tokens của parent an toàn, child đã chia, nguyên mục và toàn bộ retrieval inputs
được thống kê riêng; toàn bộ retrieval inputs: 59–286 token, tổng 14.191 token.

Demo cụ thể: `policy/dieu-khoan-khuyen-mai.md` mục `KM-06` → nguồn/hash/offset →
metadata quyền `policy_projection`, hiệu lực 01/10 và dependency `CL-02` → một
chunk 148 token → evidence không chứa phần giá sàn. Bản an toàn xem
[`demo-km06.json`](../../artifacts/rag/r1-20261103/demo-km06.json).

Kiểm đúng/sai của demo bằng tokenizer thật:

```powershell
$ragTemp = '.pytest-tmp-r1-' + [guid]::NewGuid().ToString('N')
.venv/Scripts/python.exe -m pytest tests/rag/test_r1.py -q -k 'projections_remove_secrets or forged_public_projection' --basetemp $ragTemp -p no:cacheprovider
```

Test đúng kiểm fragment nguồn và nội dung cho phép; test sai cố gán public,
thay body raw, đổi parent hoặc metadata mà giữ hash cũ và phải bị từ chối.
Lệnh test đầy đủ, kết quả thực và giới hạn nghiệm thu ở PROGRESS. Không dùng số
test pass này để kết luận retrieval/answer/agent đúng; R2 chưa bắt đầu.
