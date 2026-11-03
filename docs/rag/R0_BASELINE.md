# R0 — Cấu hình và điều kiện chạy đã kiểm chứng

Ngày 03/11/2026. Phạm vi này chuẩn bị môi trường, cấu hình, split và đầu nối;
chưa có ingest, retriever, KnowledgeService hay agent RAG. Trạng thái và lệnh đã
chạy ở [PROGRESS.md](PROGRESS.md). Bằng chứng an toàn ở
[`artifacts/rag/r0-20261103/`](../../artifacts/rag/r0-20261103/).

## Môi trường và quyết định model

- Tạo nhánh `feat/rag-pipeline` từ HEAD
  `8fe93f6b3c785fcd776034e68fbbbb0ca716d061`; giữ các file chưa tracked ban đầu
  `AGENTS.md`, `debug.log`, `docs/rag/`. Không commit/push/pull/rebase.
- Python `.venv\Scripts\python.exe` 3.12.7, Windows x64. Không có pip trong venv;
  dùng uv 0.11.30. Extra `rag` trong `pyproject.toml` độc lập với ASR/NeMo.
  `uv.lock` giữ các phiên bản Memory cũ và thêm dependency tùy chọn; file
  `requirements/rag-win-py312.lock` được export cùng lock, có hash transitive,
  đã cài thực và kiểm bằng `uv pip check`. Phạm vi đã smoke: Windows/Python 3.12 CPU;
  chưa xác nhận Python 3.13/Linux/macOS. Cần `--torch-backend cpu` khi cài file export.
- CPU i5-13500H, 12 core/16 luồng; RAM 16.79 GB (15.63 GiB). Lần kiểm ban đầu còn
  1.44 GB, lúc live gate cuối còn 2.38 GB. GPU chỉ thấy Intel Iris Xe, không có
  `nvidia-smi`; torch CPU báo `cuda_available=false`.
- D còn khoảng 66.06 GB trống lúc live gate; C khoảng 38.11 GB ở lần kiểm đầu.
  Cache E5 mặc định trong repo `.cache/rag/hub/`, bị Git ignore. Không tìm thấy
  E5 trong cache Hugging Face mặc định lúc bắt đầu. Có thể override bằng
  `HF_HUB_CACHE`; CLI không tự chuyển sang cache/model khác.

Giữ ứng viên `intfloat/multilingual-e5-small`: smoke CPU khả thi với batch 1,
4 luồng, float32. Pin cả model/tokenizer tại
`614241f622f53c4eeff9890bdc4f31cfecc418b3`, không dùng `main` khi load.
Đã đối chiếu [model card chính chủ tại revision cố định](https://huggingface.co/intfloat/multilingual-e5-small/blob/614241f622f53c4eeff9890bdc4f31cfecc418b3/README.md):
384 chiều, prefix `query: `/`passage: ` kể cả tiếng Việt, attention-mask mean
pooling, L2 normalization và tối đa 512 token. R0 dùng trực tiếp
AutoTokenizer/AutoModel, `trust_remote_code=false`, safetensors; chưa cần
Sentence Transformers. Không truncate input smoke; vượt budget thì báo lỗi.

Chi phí thực: 117.653.760 tham số; snapshot local 492.794.646 bytes (khoảng
470 MiB, gồm tokenizer). Wheel torch CPU tải khoảng 104 MiB; dependency/cache
cài đặt còn chiếm dung lượng riêng. Download + load lần đầu khoảng 171 giây;
load từ cache trong lần live gate cuối 3,00 giây, RSS khoảng 655 MB. Lần tải đầu ghi
peak RSS khoảng 908 MB. Các số RAM này thuộc tiến trình model, chưa gồm DB,
responder hoặc cả hệ thống; tránh nhiều worker model đồng thời trên máy này.
Không dùng API trả phí hay API key cho embedding.

Smoke dùng ba câu tự viết công khai, không đọc corpus/QA: ma trận 3×384,
norm xấp xỉ 1, cosine cùng nghĩa 0,86995 so với đoạn khác chủ đề 0,79679.
Năm lượt query warm trong live gate cuối khoảng 50,9–79,2 ms, gồm tokenize/forward/
pool/normalize. Đây **không phải** p95 retrieval hoặc benchmark 60 QA. Giữ
mục tiêu search p95 ≤1 giây ở R6; chưa xác nhận mục tiêu cả pipeline.

## DB và tính chỉ đọc

Thử kết nối 3 giây trước khi khởi động DB: timeout. Container cũ
`telesale-mem001-postgres-1` đang dừng; đã `docker start` container đó, giữ volume
`telesale-mem001_memory_pgdata`. Chưa chạy `compose up` với image khác, migrate,
ingest, tạo schema/bảng hoặc reset volume.

Live gate: PostgreSQL 17.11, pgvector 0.8.7, `transaction_read_only=on`, phép
thử cosine hai vector vuông góc trả 1.0. Thấy 13 bảng Memory, chưa thấy bảng
schema `rag`. Chỉ đọc metadata; không xuất dữ liệu khách. Digest image trong
Compose vẫn nguyên; container hiện có dùng tag `pgvector/pgvector:pg17` và
image ID/RepoDigest đã đọc thực khớp digest Compose
`ac08538c6f8b9904c33c8224c5e5706dbe760aca29db1d096972b4052c22a75d`.

`check` chỉ chạy SELECT trong kết nối ép `default_transaction_read_only=on`,
connection timeout 3 giây, statement timeout 3 giây. Không import migration
runner. DSN lấy từ `RAG_DATABASE_URL`, rồi `DATABASE_URL`; thiếu thì trả
`unconfigured`, không tự dùng credentials mặc định. Không tự load `.env`.
Docker chỉ được kiểm bằng `docker ps -a`. `check --model-smoke` chỉ load cache,
không tải model và không dùng fake provider khi lỗi. Model chạy trong tiến trình
con giới hạn 180 giây. Trạng thái mỗi dependency và lệch phiên bản lock được
báo riêng; Docker thiếu quyền không được che thành đang chạy.

CLI exit 0 khi **dependencies + DB/vector chỉ đọc + model smoke thật** đều đạt;
exit 1 khi thiếu/chưa chạy/lỗi; exit 2 khi config không hợp lệ. Provider chưa cấu
hình được báo riêng và chặn R7, không chặn live gate môi trường R0. `check`
không có cờ smoke sẽ exit 1 vì model chưa được kiểm ở lần đó, kể cả cache có đủ.

## Khóa mục tiêu và split đánh giá

[acceptance.toml](acceptance.toml) khóa các mục tiêu PLAN mục 5 trước tối ưu,
chưa ghi nhận chất lượng đã đạt. [validation_manifest.json](validation_manifest.json)
được tạo bằng seed `20261103`, sắp theo SHA-256 của `seed:type:qid`, lấy quota
validation ở đầu từng nhóm. Quota theo largest remainder của 1/3 từng nhóm:

| Nhóm | Development | Validation |
|---|---:|---:|
| single | 17 | 8 |
| multi_hop | 8 | 4 |
| version_conflict | 4 | 2 |
| unanswerable | 5 | 3 |
| restricted | 3 | 2 |
| numeric | 3 | 1 |
| Tổng | 40 | 20 |

Manifest chỉ có QID/nhóm/hash nguồn, không sao chép đáp án/relevant IDs. Tất cả
nhãn và các file này chỉ dành cho evaluator; runtime `src/rag/` không đọc chúng.
Không phải test ẩn độc lập: đây là 60 QA công khai. Kiểm không ghi lại manifest
khi source drift; `--write` chỉ dùng khi chủ động review phiên bản split mới.
Sau R5 khóa config trước validation, rồi chạy đủ 60 ở R6. Mọi missing/error vẫn
trong mẫu số; giữ nhãn tranh chấp và verdict gốc. Chưa chạy benchmark chất lượng.

## Nguồn ngày, provenance và phụ thuộc tích hợp

Đây là quyết định giao diện R0 theo code hiện có; **chưa được Phụng/Vinh xác nhận
bằng adapter chạy thật**, chưa gửi tin nhắn hay thay code của hai thành viên.

| Trường | Nguồn/qui tắc đã chọn | Thiếu dữ kiện thì xử lý | Owner/điểm cần nhận |
|---|---|---|---|
| `call_date` | Live lấy clock/session adapter đã cấu hình múi giờ Việt Nam; scenario lấy `ScenarioCall.call_date`, kiểm `started_at` cùng ngày | Adapter phải yêu cầu ngày; runtime không tự lấy ngày máy | Phụng: context lượt gọi thật |
| Ngày benchmark | `catalog/products.json.reference_date=2026-10-15`, trùng `eval/mock_tools.py:REF` và mốc `runtime_call`; ngày nghiệp vụ rõ trong câu phải được ưu tiên đúng vai trò | QA không có ngày dùng mốc công khai này, có ghi assumption; không lấy từ expected_answer | Minh Anh ở adapter R6; chưa triển khai adapter |
| Legacy BTC scenario | `src/contracts/btc.py:runtime_call` tính từ mốc 15/10 + `days_later`, hoặc `call_date` tường minh | Ghi sidecar nguồn explicit/legacy-derived; không đổi helper cũ ở R0 | Phụng + Minh Anh |
| `order_created_on` | `order.status`/CRM sau xác minh identity, trường `created_on` runtime hoặc `date` seed; lưu nguồn/tool-call ID | Lời khách chỉ là claim; thiếu/chưa xác minh thì hỏi/tra đơn | Phụng: adapter tra đơn và kiểm quyền |
| `received_on` | Delivery event/tool xác nhận ngày nhận, độc lập ngày đơn | Seed chỉ có `date/status/tracking`, không có ngày nhận; không suy ra ngày nhận từ `delivered` hay ngày tạo | Phụng + Vinh: nguồn ngày nhận thực |
| `sku_refs` | `catalog.search`/order tool đã resolve; text NLP có câu nguồn/độ chắc chắn | Không nhận annotation/gold SKU làm input live | Vinh + Phụng: output NLP đã che PII |

Giữ contract `knowledge/1.0`. Contract chưa chứa provenance/verification cho
ngày/SKU: ở R7, adapter đáng tin phải giữ sidecar theo request_id, gồm field,
source kind, source reference/tool-call ID, trạng thái verified và thời điểm
quan sát. Không cho caller/model tự khai là verified. Nếu cần đưa provenance
qua service boundary thì phải version contract/generate schema và regression,
không lén thêm field hoặc gửi nhãn evaluator vào request. Quyết định adapter
hay version contract còn mở, owner Phụng + Minh Anh trước R7.

`AgentHarness` hiện nhận `responder(text, context, observations)` qua injection;
default chỉ trả message tool/chuỗi rỗng, latency mặc định 0. `retrieve` chỉ là
Memory và bị bỏ qua ở baseline. Cần điểm knowledge riêng ở cả full/baseline;
responder chỉ nhận `KnowledgeResult.model_view()`. Chưa có provider LLM thực,
model/provider config, timeout/TTFT thật hoặc trace RAG. Không yêu cầu key của
một hãng cụ thể. Sáu adapter mặc định có CRM/catalog/inventory/order.create/
callback/handoff, thiếu `pricing.get_quote`, `order.status`, `order.update`.
`BTCMockTools` có các tên đó nhưng là adapter tham chiếu riêng, không chứng minh
registry/harness đã nối. Output quote raw có trường nội bộ; cần projection
tool observation trước responder ở R7. Các phụ thuộc này có owner Phụng + Minh
Anh và chặn integrated ready; không chặn R1–R6 độc lập. Full data Vinh chưa cần
để bắt đầu parser/DB từ corpus đang có.

## Vấn đề nguồn cần xác minh

- **Q57 — mở, Minh Anh + Phụng/BTC:** tái hiện trên ngày REF 15/10, quote PRO với
  X trong basket và ngược lại. PRO được AIR-OCT còn 7.690.000đ; X được AIR-2ND-50
  còn 2.445.000đ; tổng 10.135.000đ. Nhãn mong 10.435.000đ do giữ PRO nguyên giá.
  Cần xác nhận exclusivity áp dụng cả giỏ hay từng SKU. Artifact chỉ xuất phần
  public của quote, bỏ `_internal_price_floor_vnd`; không sửa công thức/nhãn.
- **Q43 — mở, Minh Anh + Phụng/BTC:** ngày đơn 28/09 chọn bản cũ là có căn cứ;
  câu hỏi 09/10 không cung cấp ngày nhận. Không thể kết luận đủ điều kiện đổi
  trả chỉ từ khoảng cách ngày tạo đơn; cần ngày nhận và điều kiện hàng.
- **COD 10 triệu — mở, Minh Anh + Phụng/BTC:** code tham chiếu chỉ chặn
  `total > 10000000`; chính sách vận chuyển nói “dưới”, quy trình COD nói “trên
  10 triệu không áp dụng”. Chưa thống nhất điểm bằng. R0 kiểm tĩnh điều kiện
  tham chiếu, không tạo order/mocking giá để giả kết quả biên. Cần quyết định
  nguồn ưu tiên và ca tích hợp biên ở R6/R7.

## Demo R0 và tái lập

Trong PowerShell, từ repo:

```powershell
Set-Location D:\Sudo\FinalProject\Call-Center-E-commerce-Telesale
uv --cache-dir .uv-cache pip install --python .venv/Scripts/python.exe --require-hashes --torch-backend cpu -r requirements/rag-win-py312.lock
```

Nếu cache chưa có model, chạy riêng (có tải khoảng 493 MB, chỉ text tự viết):

```powershell
.venv/Scripts/python.exe scripts/rag_cli.py model-smoke --download
```

Với DB local hiện có, kiểm `docker ps -a`; nếu đúng container trên đang dừng,
khởi động `docker start telesale-mem001-postgres-1`. Đặt DSN từ môi trường riêng;
demo local hiện tại dùng giá trị công khai trong `.env.example`:

```powershell
$env:RAG_DATABASE_URL = ((Get-Content .env.example | Where-Object { $_ -like 'DATABASE_URL=*' }) -split '=', 2)[1]
.venv/Scripts/python.exe scripts/rag_cli.py check --model-smoke
.venv/Scripts/python.exe scripts/rag_validation_manifest.py
.venv/Scripts/python.exe scripts/rag_r0_snapshot.py
```

Kỳ vọng check exit 0, `r0_live_ready=true`, DB read_only/cosine=1.0, model thật
3×384, provider vẫn `unconfigured`. Trong môi trường sandbox thiếu quyền Docker
hoặc socket, giữ diagnostics lỗi và chạy cùng lệnh ở terminal có quyền truy cập;
không sửa check thành thành công giả.

Kiểm tra phạm vi chuẩn bị (basetemp luôn mới):

```powershell
$ragTemp = '.pytest-tmp-r0-' + [guid]::NewGuid().ToString('N')
.venv/Scripts/python.exe -m pytest tests/rag tests/test_scenario_handoff.py tests/test_contracts.py tests/test_pm003_contracts.py -q --basetemp $ragTemp -p no:cacheprovider
.venv/Scripts/python.exe -m ruff check src/rag scripts/rag_cli.py scripts/rag_r0_snapshot.py scripts/rag_validation_manifest.py tests/rag
.venv/Scripts/python.exe -m pyright src/rag scripts/rag_cli.py scripts/rag_r0_snapshot.py scripts/rag_validation_manifest.py
uv --cache-dir .uv-cache lock --check --offline
uv --cache-dir .uv-cache pip check --python .venv/Scripts/python.exe
```

Tái xuất lock bằng `uv --cache-dir .uv-cache export --locked --extra rag --no-dev
--no-emit-project --output-file requirements/rag-win-py312.lock`. Không dùng
`uv pip sync` vào venv hiện tại vì nó có thể bỏ dev tools đang dùng.

Mở lần lượt `config/rag.toml` → `scripts/rag_cli.py` / `src/rag/preflight.py` →
`artifacts/rag/r0-20261103/check-live.json` → `baseline.json` (hash và issues) →
`validation_manifest.json`, `acceptance.toml` → `PROGRESS.md`.
Đây là demo môi trường và baseline; chưa có câu hỏi → ranked IDs → answer.
