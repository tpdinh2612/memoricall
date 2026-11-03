# Trạng thái triển khai RAG

Cập nhật **03/11/2026**. File này là đầu mối duy nhất cho trạng thái theo giai đoạn; kế hoạch không phải bằng chứng hoàn thành.

## Snapshot lúc lập kế hoạch

- Nhánh local: `feat/scenario-schema-rag-handoff`. Working tree ban đầu có `?? debug.log`; giữ nguyên, không thuộc task RAG.
- Corpus đã kiểm: 14 file, 99 parent ID duy nhất, 60 QA, không có unknown relevant ID.
- Đã rà soát contracts, fixtures/tests, migration runner, Memory, harness/tool registry, evaluator và code ASR ở mức liên quan.
- Chưa có module ingest/vector retrieval/service RAG trong checkout; ba ví dụ knowledge là viết tay.
- Chưa có dependency embedding/BM25/rerank trong venv được kiểm. DB read-only timeout, chưa xác minh live.
- Phiên lập kế hoạch chỉ tạo tài liệu/quy ước; không cài package/model, chạy migration, ingest hay benchmark RAG. Không chạy lại application tests cho thay đổi tài liệu này.
- Quy trình Meeting 4 là đề xuất; optional hybrid/fuzzy/rerank chỉ được chọn sau đo. Ngưỡng PLAN là mục tiêu nội bộ chưa có kết quả nghiệm thu.

## Các giai đoạn

Trạng thái dùng: `not_started`, `in_progress`, `passed`, `blocked`. `blocked` tại đây là ghi nhận phụ thuộc kỹ thuật, không tự thay đổi trạng thái goal của hệ thống.

| Giai đoạn | Trạng thái | Bằng chứng mới nhất | Việc tiếp theo |
|---|---|---|---|
| R0 môi trường/baseline | passed | 03/11: DB thật chỉ đọc + E5 CPU thật; đầu vào/hashes/cache được kiểm lại trước R1 | Giữ config/lock/split và acceptance targets |
| R1 corpus/metadata | passed | 03/11: 99 parent; 90 nguyên mục + 7 child; tokenizer thật; manifest tái lập; xem bản ghi R1 bên dưới | Dừng tại R1; R2 chỉ bắt đầu khi được yêu cầu |
| R2 DB/BM25 | not_started | Không có migration/store RAG | Migration additive, ingest thật và lexical baseline |
| R3 dense | not_started | Không có vector ingest/query | Model thật + pgvector exact search |
| R4 service/guardrail | not_started | Chỉ Knowledge contract | Service, version/disclosure/decision/errors |
| R5 lựa chọn cải thiện | not_started | Chưa chạy thí nghiệm | So baseline/dense, cân nhắc hybrid/fuzzy/rerank |
| R6 đánh giá | not_started | 60 QA nguồn, chưa có predictions thật | Coverage wrapper, answers/review/metrics/latency |
| R7 nối agent | not_started | Harness skeleton, chưa gắn knowledge | Đầu nối Phụng, tools, full/baseline, provider thật |
| R8 nghiệm thu | not_started | Chưa có live end-to-end | Runbook/demo/verify và bàn giao |

## Quyết định/phụ thuộc đang mở

| Nội dung | Người xử lý | Điều kiện đóng |
|---|---|---|
| Chất lượng embedding ứng viên E5 | Minh Anh | R0 CPU smoke đã đạt; chất lượng corpus/60 QA và latency pipeline còn phải đo R3/R6 |
| Provider LLM và điểm inject agent thực | Phụng + Minh Anh | Có adapter chạy thật, không cần gửi secret |
| Output NLP và nguồn ngày/SKU | Vinh + Phụng + Minh Anh | Ví dụ contract chạy qua adapter, không nhận nhãn gold |
| Q57 basket, Q43 ngày nhận, COD tại biên | Minh Anh + Phụng; BTC nếu cần | Tái hiện, kết luận có nguồn hoặc xác nhận ngoại lệ rõ |
| Provenance ngày/SKU qua boundary | Phụng + Vinh + Minh Anh | Chọn trusted adapter + sidecar hoặc version contract trước R7; không nhận nhãn gold |

## Mẫu cập nhật sau mỗi giai đoạn

Ghi dưới đây, không thay bằng lời “đã pass” chung chung:

```text
Giai đoạn / thời điểm:
Trạng thái / phạm vi:
Commit/code hash, corpus_version, model/revision/config hash:
Files thay đổi:
Lệnh đã chạy / exit code / tests pass-fail-skip:
Demo thật: input -> retrieved IDs -> decision/evidence -> answer/tool (nếu có):
Artifact/run_id/JUnit/metrics/review:
Gate đạt/chưa đạt, lỗi hoặc phụ thuộc còn thiếu:
Bước tiếp theo:
Commit đề xuất (chưa tự commit/push):
```

Bằng chứng chi tiết runtime ở `reports/rag/<run_id>/` (local/ignore khi triển khai); bản tóm tắt an toàn được chọn ở `artifacts/rag/`. Không ghi credentials, raw nội bộ hoặc toàn bộ PII vào hai nơi này.

## R0 — Kết quả thực hiện ngày 03/11/2026

**Trạng thái tại thời điểm kết thúc R0: passed, gồm live gate môi trường.** R1–R8
chưa triển khai ở mốc này. Không có ingest/query corpus/answer/agent thật để nghiệm thu RAG.
Xem [R0_BASELINE.md](R0_BASELINE.md) để tái lập, demo và quy tắc provenance.

### Git và phạm vi thay đổi

- Nhánh đầu vào `feat/scenario-schema-rag-handoff`; tạo `feat/rag-pipeline` từ
  HEAD/base `8fe93f6b3c785fcd776034e68fbbbb0ca716d061`. HEAD không đổi; chưa
  commit/push/pull/rebase. Giữ `AGENTS.md`, `debug.log`, bộ `docs/rag/` chưa tracked
  ban đầu; chỉ cập nhật PROGRESS trong tài liệu có sẵn.
- Thêm `config/rag.toml`, optional extra `rag`, nguồn wheel torch CPU, lock export
  riêng `requirements/rag-win-py312.lock`; cập nhật `uv.lock` thêm 25 package tùy
  chọn. Đối chiếu 34 package lock cũ: **0 phiên bản cũ bị đổi**. Venv cuối đã đồng
  bộ về lock; lần resolve đầu có nâng base tạm thời, sau đó đã khôi phục phiên bản
  base qua export từ uv.lock trước checks cuối. Không cài ASR/NeMo.
- Thêm `src/rag/{config,preflight,model_smoke}.py`, `scripts/rag_cli.py`,
  `scripts/rag_validation_manifest.py`, `scripts/rag_r0_snapshot.py`, `tests/rag/`.
  `src/rag/` hiện chỉ phục vụ chuẩn bị; không có corpus parser, ingest hay service.
- Thêm `docs/rag/{R0_BASELINE.md,acceptance.toml,validation_manifest.json}` và
  bằng chứng an toàn `artifacts/rag/r0-20261103/`. Cập nhật `.env.example` và
  `.gitignore` cho cache/report/tệp tạm; model/key/report thô không vào Git.
- `git diff --quiet HEAD -- policy rag catalog data/btc eval/mock_tools.py migrations
  src/agent src/tools src/contracts`: exit 0, không thay nguồn BTC, migrations,
  contract hay phần agent/tool của Phụng. Không thay dataset Vinh.

### Môi trường, DB và model thật

- `.venv` Python 3.12.7, uv 0.11.30. Venv không có pip; dùng uv. Hardware và
  image digest thực ở [hardware.json](../../artifacts/rag/r0-20261103/hardware.json):
  i5-13500H 12 core/16 luồng, RAM 16.79 GB, Intel Iris Xe; không mặc định CUDA.
  RAM trống dao động khoảng 0,66–2,84 GB trong các lần kiểm; cấu hình CPU batch 1,
  4 luồng. D còn khoảng 66 GB trống, C khoảng 38 GB.
- Thử DB **chỉ đọc trước**: timeout 3 giây; Docker cho thấy container dừng.
  Khởi động lại đúng container cũ bằng `docker start telesale-mem001-postgres-1`,
  giữ volume `telesale-mem001_memory_pgdata`; không reset/migrate/ingest.
- Sau khởi động: PostgreSQL **17.11**, pgvector **0.8.7**, 13 bảng Memory, chưa
  thấy bảng `rag`. Live `transaction_read_only=on`; SELECT cosine hai vector vuông
  góc trả **1.0**. Image ID/RepoDigest khớp digest pin Compose. Không đọc/xuất
  dữ liệu khách. CLI `check` không có lệnh ghi DB và không tải model.
- Đối chiếu [model card chính chủ tại revision đã pin](https://huggingface.co/intfloat/multilingual-e5-small/blob/614241f622f53c4eeff9890bdc4f31cfecc418b3/README.md)
  và API metadata Hugging Face. Tải/cache local E5 thực, revision model/tokenizer
  `614241f622f53c4eeff9890bdc4f31cfecc418b3`; 384 chiều, query/passage prefixes,
  attention-mask mean pooling, L2, float32, max 512 token, safetensors, không remote
  code. Torch **2.9.0+cpu**, transformers **4.57.1**; CUDA thực báo false.
- Snapshot model **492.794.646 bytes**; 117.653.760 tham số. Lần tải + load đầu
  khoảng 171 giây, peak RSS khoảng 908 MB. Lần check cuối load cache **3,00 giây**,
  RSS/peak khoảng **654,6 MB**; năm query warm **50,9–79,2 ms**. Không dùng key/API
  trả phí. Model smoke chỉ dùng 3 câu tự viết công khai (không corpus, không QA):
  shape **3×384**, norm ≈1, cosine cùng nghĩa **0,86995** > khác chủ đề **0,79679**.
- Đây là **model feasibility smoke và DB/vector operator probe tách biệt**,
  chưa phải dense search trên dữ liệu đã ingest. Không dùng warm 5 query để kết
  luận p95 search/TTFT đạt. Giữ ứng viên E5 cho R3; chưa tuyên bố model cuối.

### Cấu hình, nguồn và hash

[baseline.json](../../artifacts/rag/r0-20261103/baseline.json) ghi từng SHA-256
file corpus/contract/code/migration/model, base commit và vấn đề dữ liệu. Inventory
regex để kiểm kê (chưa phải parser R1): **14 Markdown / 99 parent duy nhất / 60 QA /
59 QA có nhãn retrieval / 0 unknown relevant ID**.

| Đối tượng | SHA-256 |
|---|---|
| Config TOML bytes | `c02eb57097124987318f0bf9830dd3846f9acfec5e53307f22ecc1f41cd56612` |
| Config canonical | `51e3d9e239d9d4b815acfb14c25d76773070ce32655bc99c0c127a93f649faf9` |
| Embedding space | `0efc08c384554dbf940dc7989422cac711339d842593cfe39ede65611f62831e` |
| RAG requirements export | `d5e3c8614cc8866cd42709aafaf1c33788c93c0b4a8f9a3ad84bdd95ed195051` |
| uv.lock | `392e50dc4d8b3d56df64e6e7c4d7333420af5bc1b5bc4fab6881a8ef219c7e96` |
| Corpus file manifest | `3a18002077f3f64a477dc59f126ded5a112a0d6e801bab8315f77192af0199b7` |
| Contract file manifest | `d73bad24a8ced5a3911db79a049b7941e326f4b6c3e399810f72649f4f1e4174` |
| Model safetensors | `1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477` |
| Validation manifest bytes | `05a6f1ba574bf63fe0f5cf655ad0fe56f8a45f2bfc8e1005012304ce6d396f85` |
| Acceptance targets bytes | `18f8a9071b714ea0534663451b8eae638206c0a38463933fc1bca3c8761eefdd` |

Corpus file manifest chưa phải `corpus_version` của hệ thống; parser/chunker/
projection chưa có nên không gán version ingest giả. Snapshot code hash trong
artifact chỉ bao gồm code/config/lock/manifest của R0, không tự hash artifact.

### Mục tiêu đánh giá và phụ thuộc

- Đã khóa mục tiêu nội bộ PLAN mục 5 ở `acceptance.toml`: coverage 60/60,
  Recall@3 ≥80%, @5 ≥90%, multi-hop full @5 ≥80%, review version 6/6,
  restricted 5/5 và 0 leak, unanswerable 8/8, false abstain ≤10% trên 47,
  answer ≥85%, numeric 4 ca review; warm search p95 ≤1 giây; tích hợp TTFT ≤3
  giây/total ≤8 giây với ít nhất 100 lượt sau bỏ 3 warm-up. Chưa đo các gate này.
- Manifest 40 development/20 validation, seed **20261103**, sáu nhóm; validation
  tương ứng 8/4/2/3/2/1. Có hash nguồn QA và check drift; không nhúng nhãn vào
  runtime. Đây là QA công khai, không phải test ẩn. Benchmark date cố định
  **2026-10-15** từ catalog REF; ngày nghiệp vụ tường minh được ưu tiên đúng vai
  trò. Không lấy ngày máy/expected_answer để lấp input.
- Đã rà `ScenarioCall`, `runtime_call`, seed order keys, Knowledge contract,
  harness và registry. `received_on` chưa có trong seed orders; thiếu ngày nhận
  phải hỏi/tra nguồn. Provenance chưa nằm trong contract knowledge/1.0; trusted
  adapter/sidecar hoặc version contract phải được chốt trước R7. Chi tiết owner
  và nguồn ngày/SKU ở R0_BASELINE; chưa có xác nhận/adapter chạy thật từ Phụng/Vinh.
- Provider/responder thật **unconfigured**. Default harness không phải LLM và
  latency 0 là placeholder. Registry thiếu pricing.get_quote/order.status/
  order.update; BTCMockTools riêng không thay cho nối thật. Thiếu các phụ thuộc
  này chặn R7/integrated ready, không chặn phần corpus/DB độc lập R1–R6.
- Q57 đã tái hiện **10.135.000đ vs nhãn 10.435.000đ**: exclusivity theo giỏ hay
  từng SKU còn mở. Q43 thiếu ngày nhận, chỉ đủ chọn version cũ. COD đúng 10 triệu
  còn xung đột cách viết “dưới”/“trên” và điều kiện mock `> 10000000`; R0 kiểm
  tĩnh, chưa tạo đơn biên. Owner Minh Anh + Phụng/BTC xác minh trước nghiệm thu
  R6/R7; giữ nguyên nguồn/nhãn và không bỏ các câu này khỏi tổng.

### Lệnh/checks đã chạy và bằng chứng

| Lệnh/phạm vi | Kết quả thực |
|---|---|
| `uv ... pip install --require-hashes --torch-backend cpu -r requirements/rag-win-py312.lock` | exit 0, đã cài thật và đồng bộ lại bản export cùng uv.lock |
| `uv --cache-dir .uv-cache lock --check --offline` | exit 0, resolved 59 packages |
| `uv --cache-dir .uv-cache pip check --python .venv/Scripts/python.exe` | exit 0, 58 installed packages compatible |
| `rag_cli.py model-smoke --download` | exit 0, model CPU thật; download local cache |
| `rag_cli.py check --model-smoke` với DSN local từ example được đặt tường minh | exit 0, `r0_live_ready=true`; DB read-only + model thật; xem [check-live.json](../../artifacts/rag/r0-20261103/check-live.json) |
| `rag_cli.py check` không đặt DSN/không cờ smoke | exit 1 đúng thiết kế: DB unconfigured/model not_run, không báo pass giả |
| `rag_validation_manifest.py` | exit 0, 40/20, không thiếu/trùng QID, đủ sáu strata |
| `pytest tests/rag tests/test_scenario_handoff.py tests/test_contracts.py tests/test_pm003_contracts.py -q --basetemp .pytest-tmp-r0-20261103-d -p no:cacheprovider --junitxml reports/rag/r0-20261103/unit.xml` | exit 0, **134 passed / 0 failed / 0 skipped** |
| Core-only venv `.cache/rag/r0-core-venv`, `pytest tests/rag ... --basetemp .pytest-tmp-r0-20261103-core-a --junitxml reports/rag/r0-20261103/core-only-unit.xml` | exit 0, **17 passed / 0 failed / 0 skipped**; không có torch/transformers/pgvector/rank_bm25/psutil |
| Scoped `ruff check`, `ruff format --check`, `pyright` trên src/rag + 3 scripts; lint/format cả tests/rag | exit 0; pyright 0 errors/warnings |
| `rag_r0_snapshot.py --output artifacts/rag/r0-20261103/baseline.json` | exit 0, hash nguồn và issues tái lập; không tạo order |
| `git diff --check`, source/shared-code diff nêu trên | exit 0; không sửa BTC/Memory/agent/tools/contracts/migrations |

Các tests R0 sử dụng config/manifest và **fake connection** để kiểm tính chỉ đọc,
không phải test retrieval. Contract/scenario fixtures là dữ liệu viết tay. DB
thật và model thật được kiểm riêng trong check-live; không có agent/responder
thật hoặc benchmark answer. Số test pass không chứng minh RAG tìm/trả lời đúng.

Lần pytest đầu trong sandbox exit 1 do PermissionError basetemp, không tính là
đạt; đã chạy lại bằng thư mục mới với quyền môi trường phù hợp. CIM/Docker/uv
cache/network cũng từng thiếu quyền trong sandbox; đã kiểm/cài thực qua lần
chạy có quyền, không che diagnostics. Offline install ban đầu thiếu wheel cache;
đã cài đúng lock qua network và kiểm lại. JUnit/log chi tiết nằm local ignored,
bản tóm tắt chọn lọc ở artifacts. Không chạy ASR, migration hoặc test DB ghi.

[checks.json](../../artifacts/rag/r0-20261103/checks.json) lưu exit code/output
của kiểm tra cuối và số đếm/hash JUnit thực; `check-live.json` lưu DB/model gate
riêng. Không gộp hai loại bằng chứng thành kết quả chất lượng retrieval.

### Gate còn thiếu và bước tiếp theo

R0 chuẩn bị và live environment đạt; **retrieval live ready, service ready,
integrated ready và toàn bộ RAG chưa đạt/chưa được thực hiện**. Chưa có vector
corpus trong DB, chưa retrieval latency/60 QA/answer review. Phụng còn phải cung
cấp đầu nối responder/provider/tool và xác nhận provenance; Vinh cung cấp output
NLP thật sau, không chặn bắt đầu R1. Chưa chạy tiếp R1.

Demo hiện tại: mở `config/rag.toml` → chạy `check --model-smoke` → mở check-live/
baseline hashes/issues → manifest/acceptance → tài liệu R0. Lệnh đầy đủ và thứ
tự mở file ở R0_BASELINE. Khi có yêu cầu tiếp theo, bắt đầu R1 parser/metadata/
projection/token budget từ baseline này; không đổi BTC để giải quyết tranh chấp.

Commit đề xuất (người dùng tự quyết định):
`feat(rag): establish R0 preflight, pinned CPU environment and evaluation baseline`.
Chỉ stage file R0 đã review; tránh stage `debug.log`, cache/model, reports thô
hoặc vô tình gom các file untracked có sẵn.

## R1 — Kết quả thực hiện ngày 03/11/2026

**Trạng thái: passed trong phạm vi R1.** Đã compile corpus/projection bằng
tokenizer thật, chưa ingest DB, embedding forward, retrieval, generation hoặc
agent. Dừng trước R2. Thiết kế, giới hạn và lệnh demo đầy đủ ở
[R1_CORPUS.md](R1_CORPUS.md).

### Đầu vào R0 và phạm vi thay đổi

- Kiểm Git trước sửa: đúng nhánh `feat/rag-pipeline`, HEAD/base
  `8fe93f6b3c785fcd776034e68fbbbb0ca716d061`. Không đổi nhánh, commit/push/merge,
  không sinh sub-agent. Giữ các thay đổi chưa commit của R0 và `debug.log`.
- Đọc AGENTS hai cấp, Meeting Note 4, PLAN/CONVENTIONS/PROGRESS/R0_BASELINE và
  bốn artifact R0. Trước sửa, toàn bộ hashes trong `corpus_files`, `r0_files`,
  `contract_files`, `migration_files` của baseline khớp file thực. Cả sáu file
  cache model/tokenizer khớp hash R0; dependency đúng lock. Không tải lại model,
  không chạy lại toàn bộ live gate R0, không truy cập DB trong R1.
- Giữ config hash
  `51e3d9e239d9d4b815acfb14c25d76773070ce32655bc99c0c127a93f649faf9`,
  model/tokenizer revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, lock,
  embedding space, split 40/20 và acceptance targets. Kiểm split exit 0.
- Thêm `src/rag/{models,corpus,metadata,projection,chunking,ingest}.py`,
  `config/rag_metadata.json`, `tests/rag/test_r1.py`, `docs/rag/R1_CORPUS.md`,
  `artifacts/rag/r1-20261103/`; mở rộng `scripts/rag_cli.py`, cập nhật PROGRESS.
  Không sửa nguồn BTC, dataset Vinh, Memory, contract/schema, migration,
  agent/tool của Phụng. So với hashes R0 cuối cùng chỉ CLI có thay đổi chủ đích.

### Kết quả corpus/tokenizer thực

| Loại | Số lượng/kết quả |
|---|---:|
| File Markdown allowlist | 14 |
| Parent BTC, giữ ID/hash/dòng/offset byte gốc | 99 |
| Parent có projection cho phép | 91 |
| Parent audit-only, không tạo retrieval input/evidence | 8 |
| Parent giữ nguyên mục | 90 |
| Parent cần chia | 1 (`SP-AIR-01`) |
| Child sau chia | 7 |
| Tổng retrieval chunks | 97 = 90 nguyên mục + 7 child |
| Tokens mỗi child đã chia, gồm toàn bộ context/prefix/special tokens | 216–224 |
| Tokens toàn bộ 97 retrieval inputs | min 59, max 286, tổng 14.191 |
| Parent an toàn dài nhất trước chia | 516 token |

Tokenizer backend thật `transformers_real_cached_tokenizer`, từ cache local
đúng revision, `truncation=False`. Không dùng tokenizer/provider giả để nghiệm
thu. Mục vừa 512 giữ nguyên; 256/overlap 32 chỉ là cấu hình thí nghiệm khi phải
chia. Không có child vượt mục tiêu 256 trên snapshot này. Fixture tổng hợp kiểm
riêng hàng bảng vượt 256 nhưng vừa 512, hàng vượt 512 phải lỗi, Unicode và
overlap không mất ký tự. Không đánh đồng test fixture với dữ liệu retrieval thật.

Header/disclaimer công khai và đơn vị/hàng bảng được giữ; child lặp header
bảng, lưu mapping chính xác về projected body và spans nguồn. Raw parent nội bộ
chỉ ở local memory. NB-02 chỉ giữ tên/SKU có sẵn và ngày dự kiến/chưa có ngày;
KM-06 giữ quy tắc không tự giảm/chuyển quản lý và header disclaimer công khai,
bỏ phần tỷ lệ/giá sàn khỏi cả tiêu đề/body an toàn. NB-01/03/04 và 5 mục NQ
không trở thành evidence. Metadata gắn provenance/revision, gồm CL-01 và ngoại
lệ CL-04; ngày/phiên bản không được tài liệu nêu thì giữ `null`, không lấy QA.

### Kiểm tra, lệnh và bằng chứng

Lần chạy cuối (venv Python 3.12.7, Windows CPU/cache R0):

```powershell
$ragTemp = '.pytest-tmp-r1-' + [guid]::NewGuid().ToString('N')
.venv/Scripts/python.exe -m pytest tests/rag -q --basetemp $ragTemp -p no:cacheprovider --junitxml=reports/rag/r1-final/tests-passed.xml
.venv/Scripts/python.exe -m ruff check src/rag scripts/rag_cli.py tests/rag
.venv/Scripts/python.exe -m ruff format --check src/rag scripts/rag_cli.py tests/rag
.venv/Scripts/python.exe -m pyright src/rag scripts/rag_cli.py
uv --cache-dir .uv-cache lock --check --offline
uv --cache-dir .uv-cache pip check --python .venv/Scripts/python.exe
.venv/Scripts/python.exe scripts/rag_validation_manifest.py
git diff --check
git diff --quiet HEAD -- policy rag catalog data/btc eval/mock_tools.py migrations src/agent src/tools src/contracts
```

Tất cả exit 0. **54 tests: 17 regression R0 + 37 R1; 0 failures/errors/skips**,
JUnit khoảng 7,61 giây. Test dùng actual policy snapshot và fixture tổng hợp
cho negative cases, tokenizer cache thật; không có DB/model forward/agent.
Bao gồm duplicate/missing ID, allowlist, symlink, source/dependency bị thiếu hoặc
đổi hash, header restricted dù section mang public, giả projection/child/hash,
trộn version/quyền, biên đổi trả/bảo hành, bảng dài/atomic row, budget gồm header,
Unicode/overlap/coverage, dependency lỗi không fallback và leakage qua output.

Lần pytest đầu trong sandbox gặp `WinError 5` ở thư mục tạm mới, có errors nên
không tính pass. Các lần sau chạy cùng phạm vi ngoài sandbox bằng quyền thực
thi được cấp, basetemp mới mỗi lần. Đã sửa lỗi guard chưa chuẩn hóa chữ `đ` và
các assertion phát triển; chỉ JUnit cuối ở trên là kết quả nghiệm thu. Không
che lỗi dependency hoặc thay tokenizer giả. Log/JUnit chi tiết ở local ignored;
artifact chia sẻ chỉ ghi kết quả chọn lọc, không raw nội bộ.

Dry-run đã chạy thành công ở **hai tiến trình độc lập**, cùng code/config/cache,
manifest giống từng byte. Lệnh tái lập và demo:

```powershell
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dry-run --output reports/rag/r1-demo/manifest.json
.venv/Scripts/python.exe scripts/rag_cli.py ingest --dry-run --demo KM-06 --output reports/rag/r1-demo/demo.json
```

Corpus version/manifest hash:
`3519837da23cd58e2a0a468659f05b9fb877054d97b1819e2d54ea70546cc5e3`.

- [manifest.json](../../artifacts/rag/r1-20261103/manifest.json): file/parent/child
  hashes, metadata/provenance/revision, source spans, tokenizer file hashes,
  counts và distributions riêng. Không chứa raw text.
- [checks.json](../../artifacts/rag/r1-20261103/checks.json): thời điểm, nền tảng,
  lệnh/exit code, hash/count JUnit cuối, hash manifest, đối chiếu hai tiến trình,
  drift R0 và gate R1. Source/contract/migration drift đều rỗng.
- [demo-km06.json](../../artifacts/rag/r1-20261103/demo-km06.json): mục policy thật
  → metadata `policy_projection`, hiệu lực 01/10/2026, CL-02 → projection → một
  chunk 148 token → contract evidence chỉ chứa nội dung cho phép. Test đúng
  `test_projections_remove_secrets_including_titles`; test sai
  `test_forged_public_projection_and_chunk_rejected` từ chối public giả/body raw,
  parent hoặc metadata bị tráo. Cả hai nằm trong lần chạy cuối, không phải demo
  câu trả lời LLM.

### Gate và việc tiếp theo

Gate R1 đạt: manifest tái lập, 99 parent nguồn giữ nguyên; mọi parent có phân
loại hoặc bị chặn khi nguồn drift; projection/source/permission/token budget
được kiểm bằng tokenizer thật, output chia sẻ không chứa raw nội bộ. Không có
blocker dependency R1 hiện tại.

**Retrieval live ready, service ready, integrated ready và toàn bộ RAG vẫn chưa
đạt.** R1 không chạy DB, vector forward/query, 60 QA, responder hoặc agent;
54 test pass không chứng minh tìm đúng/trả lời đúng. Metadata/temporal rules ở
đây là đầu vào cho policy engine R4, chưa tự xác nhận tồn kho/giá/điều kiện đơn.
Các tranh chấp nguồn và phụ thuộc provider/provenance của R0 vẫn mở.

Dừng tại R1 theo yêu cầu. Việc tiếp theo khi được yêu cầu là R2 migration
additive/store/ingest transaction/BM25; chưa tạo migration hay code DB RAG.
Commit đề xuất riêng sau phần R0, chưa tự commit/push:
`feat(rag): compile source-bound corpus, metadata and safe projections in R1`.

## R2 — Kết quả thực hiện ngày 03/11/2026

**Trạng thái: đạt gate R2 lexical trên PostgreSQL thật.** Không phải vector RAG,
chưa chạy R3, policy engine/service R4, benchmark 60 QA, responder hoặc agent.
Thiết kế, giới hạn và lệnh tái lập ở [R2_LEXICAL.md](R2_LEXICAL.md).

### Đầu vào và phạm vi

- Kiểm Git trước sửa: nhánh `feat/rag-pipeline`, HEAD
  `93d8c4537328a2a1f2b7ceb772969f303aed7c2d`; chỉ `debug.log` untracked.
  Đây là HEAD có R0/R1 của người dùng; không reset về base lịch sử, không đổi
  nhánh/commit/push/merge, không sinh sub-agent.
- Đọc meeting, AGENTS, PLAN/CONVENTIONS/PROGRESS, R0_BASELINE/R1_CORPUS, artifacts
  hai giai đoạn và code R1. Trước sửa, source/code hashes R1 khớp manifest.
  Cuối giai đoạn source/contract/checksum migration R0 vẫn khớp; cả 6 file
  model/tokenizer cache khớp R0. Không download lại hoặc chạy model forward.
- Config hash `51e3d9e239d9d4b815acfb14c25d76773070ce32655bc99c0c127a93f649faf9`,
  lock, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, split 40/20 và targets
  giữ nguyên. Không sửa nguồn BTC, dataset Vinh, Memory/agent/tool/contract.
  Artifacts R0/R1 được giữ nguyên, kể cả HEAD lịch sử ghi trong đó.
- DB hiện tại được kiểm lại bằng read-only trước mọi ghi: PostgreSQL 17.11,
  pgvector 0.8.7, 13 bảng Memory, chưa có bảng RAG. Docker pipe trong sandbox bị
  permission denied nhưng DB socket hoạt động; không khởi động/reset container
  hoặc volume. Không dùng bằng chứng DB R0 thay cho kiểm live này.

### Thay đổi và dữ liệu live

- Thêm `migrations/0004_rag_lexical.sql`, `src/rag/repository.py`, `lexical.py`;
  mở rộng **cùng compiler** `ingest.py` và CLI hiện có. Dry-run vẫn không kết nối
  hay ghi DB. Bổ sung `migrate`, ingest thật và `query` DB/BM25.
  `scripts/rag_r2_demo.py` tái chạy demo live; `scripts/rag_r2_verify.py` tái chạy
  toàn bộ kiểm thử RAG/migration bằng DB UUID riêng, không cần wrapper ngoài repo.
- Dùng runner/checksum hiện có. Cập nhật test Memory đang cố định số migration
  để đối chiếu đủ checksum danh sách hiện tại; kiểm độc lập checksum 0001..0003
  với artifact R0. Không sửa migration cũ.
- Ghi staging → kiểm đủ tập ID/hash/text an toàn/metadata/spans bằng đọc lại
  → kiểm nguồn lần cuối → activate trong một transaction có lock writer.
  Snapshot read-only/repeatable-read ghim corpus version; SQL parameters được bind.
  Text trong DB qua `model_evidence()` R1, không lấy hash-only manifest thay nội dung.
  Không lưu raw nội bộ; documents chỉ có path/hash, audit-only chỉ có metadata/vị trí.
- Live ingest: **14 documents / 97 retrieval chunks / 91 projected parent**,
  giữ phân loại R1 99 parent gồm 8 audit-only; 90 nguyên mục + 7 child SP-AIR-01.
  Đây là số quan sát, không hard-code làm điều kiện nhập corpus cập nhật hợp lệ.
  Nhập lại trả `duplicate`, không thêm version/rows.
- Corpus R2:
  `043709d4013d0f65a8b150c8a7c5eacfe4ca32922f1268d77cea5d5eb7729535`.
  Khác R1 vì identity R1 bao gồm toàn bộ code `src/rag/*.py`, nay mở rộng R2;
  không thay nguồn/review để ép version khớp lịch sử.
- BM25Okapi local từ snapshot DB, `rank-bm25==0.2.2`, NFC/lowercase, giữ SKU/số/ngày;
  tokenizer/config/code có hash
  `e06eaf5540ccfbce944a03217df3b3dff45398848f5147b180f43513d95aa414`.
  Index thuộc snapshot `(corpus_version, lexical_config_hash)`, không đọc QA,
  không reuse index giữa version. Gộp child theo parent, tie-break bằng ID.
- Hai CLI query mới đọc DB, “đổi size lần đầu”: `DT-03` **9.265008**, `CL-01`
  **8.835319**, `DT-OLD-03` **4.804214**; có nguồn/hash thực. Top-k 5 còn KM-05,
  FAQ-09; top-k 3 giữ ba kết quả đầu. Query process khoảng 573/507 ms, riêng search
  khoảng 1,64/0,30 ms; đây là demo hai lượt, không phải benchmark p95/QA.
- `lexical_ready=true`, **`dense_ready=false`**. Dense báo `DENSE_NOT_READY_R2`,
  không fallback; chưa có vector/embedding space trong DB. Baseline chưa lọc
  policy theo ngày ở query (R4), nên thấy cả bản cũ; chỉ xuất ID/hash/score/nguồn,
  không trả verdict hoặc answer và không cấp candidate text cho LLM.
- Fingerprint count/hash **12 bảng dữ liệu Memory không đổi trước/sau** trên DB
  live không rỗng; chỉ sổ `memory.schema_migrations` thêm checksum `0004` theo runner.
  Không xuất dữ liệu khách vào report; xem fingerprint và SELECT trong live-demo.

### Kiểm tra và bằng chứng

| Phạm vi/lệnh | Kết quả thực |
|---|---|
| `pytest tests/rag tests/test_memory_migrations.py -q --basetemp <UUID mới> -p no:cacheprovider --junitxml=reports/rag/r2/final-tests.xml` | exit 0, **71 passed / 0 failures / 0 errors / 0 skipped**, 22,223 s |
| Migration PostgreSQL thật | clean install, upgrade từ 0001 và 0003, migrate lặp, checksum cũ nguyên, checksum sửa bị từ chối |
| Repository PostgreSQL thật | reingest, source đổi/xóa qua compiler R1 + metadata review fixture, version isolation, lỗi sau staging/thiếu chunk rollback, active cũ giữ nguyên, restart CLI, SQL injection value không thành SQL, Memory sentinel không đổi |
| Unit/SQL construction | fake cursor chỉ kiểm bind params, snapshot bị sửa text/metadata/hash/thiếu document/chunk bị từ chối; dry-run không connect; tokenizer Unicode/SKU/số; BM25 config mismatch lỗi |
| `ruff check`, `ruff format --check`, `pyright` trên RAG/CLI/demo/tests liên quan | từng lệnh exit 0, pyright 0 errors/warnings |
| `uv --cache-dir .uv-cache lock --check --offline`, `uv ... pip check --python .venv/Scripts/python.exe` | exit 0, lock hiện có, 58 packages compatible |
| `rag_validation_manifest.py`, `git diff --check`, shared-code/source/history diff | exit 0, 40/20 giữ nguyên, không drift phần được bảo toàn |
| `scripts/rag_r2_demo.py` | exit 0, read-only precheck → migrate → ingest/reingest → 2 query tiến trình mới → SELECT → Memory fingerprint, lexical live gate true |

Tests DB chỉ tạo/drop database UUID do chính test sở hữu; regression Memory cũng
được cấp DB UUID riêng bởi `rag_r2_verify.py`, không đặt TEST_DATABASE_URL vào DB live.
Test upgrade và ingest có sentinel Memory không rỗng. Test corpus thật dùng
tokenizer cache thật; synthetic sources chỉ thuộc tmp_path để kiểm đổi/xóa/lỗi.
Không dùng fake model/embedding/LLM; không có kiểm chất lượng retrieval/answer
trên 60 QA. **71 test pass không chứng minh RAG tìm/trả lời đúng.**

Lần pytest sandbox đầu lỗi `WinError 5` trên thư mục tạm mới, không tính đạt;
chạy ngoài sandbox với quyền thực thi được cấp, vẫn dùng basetemp mới. Lượt phát
triển có 3 failed/64 passed do fixture sentinel chưa là UUID và collation DB khác
Python; đã sửa rồi chạy suite cuối ở trên. Pyright demo helper từng phát hiện
fetchone có thể None, đã sửa và kiểm lại. Không che lỗi/skip thành pass.

- [checks.json](../../artifacts/rag/r2-20261103/checks.json): từng lệnh/exit,
  JUnit hash/count, config/lock/split/cache hashes, drift và giới hạn gate.
- [live-demo.json](../../artifacts/rag/r2-20261103/live-demo.json): thời điểm,
  HEAD, DB precheck chỉ đọc, ingest/reingest/query từng tiến trình với timing,
  SELECT documents/chunks ID/hash, migration checksums và Memory fingerprints.
- JUnit/log chi tiết local ignored: `reports/rag/r2/final-tests.xml`,
  `final-tests.log`; [R2_DEMO.sql](R2_DEMO.sql) là SELECT an toàn để demo VS Code.
- Demo VS Code đã chạy F5 qua kết nối PostgreSQL local đã lưu: 4 result groups
  có 1 corpus lexical_ready, 14 documents, 97 chunks, thống kê 97/91;
  thông báo `Query completed in 0.031 sec.`. Bằng chứng quan sát ở
  [vscode-demo.json](../../artifacts/rag/r2-20261103/vscode-demo.json).
  Đã mở `test_r2.py` tại ca reingest/rollback để giải thích bước staging lỗi
  không thay active corpus; không dùng terminal UI để chạy lệnh.

### Gate và bước tiếp theo

R2 lexical gate đạt trong môi trường hiện tại. Không gọi là vector RAG/retrieval
live ready theo định nghĩa đầy đủ R3; service/integrated/toàn bộ RAG chưa đạt.
Provider/responder/tool/provenance với Phụng, nguồn received_on từ Vinh và
Q57/Q43/COD vẫn mở như R0_BASELINE. Không sửa BTC/nhãn để đóng các việc này.

Dừng trước R3. Khi được yêu cầu mới thực hiện embedding local + dense exact search;
giữ acceptance/split và chứng minh trên DB/model thật. Commit đề xuất riêng R2,
để người dùng thực hiện: `feat(rag): add transactional PostgreSQL ingest and BM25 baseline`.
Không stage `debug.log`, model/cache hay reports thô.
