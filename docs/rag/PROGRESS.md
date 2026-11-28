# Trạng thái triển khai RAG

Cập nhật **07/11/2026**. File này là đầu mối duy nhất cho trạng thái theo giai đoạn; kế hoạch không phải bằng chứng hoàn thành. Bản mới: [DEVELOPMENT_PRODUCT_CONTEXT.md](DEVELOPMENT_PRODUCT_CONTEXT.md); các mục bên dưới giữ lịch sử theo ngày.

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
| R1 corpus/metadata | passed | 03/11: 99 parent; 90 nguyên mục + 7 child; tokenizer thật; manifest tái lập; xem bản ghi R1 bên dưới | Giữ source/projection/metadata đã tích hợp R2/R3 |
| R2 DB/BM25 | passed | Gate lexical R2 và corpus lịch sử được giữ; xem bản ghi R2 | Giữ BM25 và checksum 0001..0004 |
| R3 dense | passed (live kỹ thuật) | 97 vector thật; recompute đạt; R4 tái kiểm thấy ranking giữ nguyên, còn lỗi | Giữ baseline; chuyển lỗi ranking sang thí nghiệm R5 khi được yêu cầu |
| R4 service/guardrail | in_progress (live kỹ thuật) | 07/11: bound-claims/9; scope từng lần nhắc sản phẩm, budget ưu tiên nguồn chủ thể;457regression +17ca DB/E5 + tools reference | Claim coverage và provenance còn mở; không có LLM answer |
| R5 lựa chọn cải thiện | in_progress (chất lượng chưa đạt) | 40dev/mode cùng input/context; evidence R@5 67,95%, full evidence multi-hop6/8; live RRF best raw87,18% | RRF raw75,64/87,18/75 vẫn dưới target; default dense, chưa freeze C |
| R6 đánh giá | not_started (validation) | Evaluator/readiness/rubric chuẩn bị; development đã đo,20validation chưa chạy | Khóa build/context sau readiness rồi mới chấm validation/answer |
| R7 nối agent | in_progress (A/B seam) | Optional knowledge/responder injection, broker/trust và tools reference đã chạy | Provider/auth/receipt thật, Memory full/baseline và agent acceptance còn mở |
| R8 nghiệm thu | not_started | Chưa có live end-to-end | Runbook/demo/verify và bàn giao |

## Quyết định/phụ thuộc đang mở

| Nội dung | Người xử lý | Điều kiện đóng |
|---|---|---|
| Chất lượng embedding ứng viên E5 | Minh Anh | R0 CPU smoke đã đạt; chất lượng corpus/60 QA và latency pipeline còn phải đo R3/R6 |
| Provider LLM và điểm inject agent thực | Phụng + Minh Anh | Có adapter chạy thật, không cần gửi secret |
| Output NLP và nguồn ngày/SKU | Vinh + Phụng + Minh Anh | Ví dụ contract chạy qua adapter, không nhận nhãn gold |
| Q57 basket, Q43 ngày nhận | Minh Anh + Phụng; BTC nếu cần | Tái hiện, kết luận có nguồn hoặc xác nhận ngoại lệ rõ; COD scoring đã được Q&A câu 9 giải đáp, xem BTC_CLARIFICATIONS |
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

## R3 — Kết quả thực hiện ngày 03/11/2026

**Live gate model + DB: đạt. Semantic smoke: hỗn hợp, có lỗi xếp hạng; chưa
nghiệm thu chất lượng retrieval/answer.** R4 chưa bắt đầu. Chưa có service,
answer LLM hay agent thật. Số test pass chỉ chứng minh phạm vi cơ chế được kiểm.

### Đầu vào, thay đổi và identity

- Giữ nhánh `feat/rag-pipeline`, HEAD lúc chạy
  `357f52fd4e4ae70243ae6cf23a10f6d22609c6fc`; working tree đầu chỉ có
  `?? debug.log`. Không commit/push/đổi nhánh/reset DB/volume/Memory.
- [precheck.json](../../artifacts/rag/r3-20261103/precheck.json) là kiểm **mới,
  chỉ đọc trước khi sửa**: PostgreSQL 17.11, pgvector 0.8.7 hoạt động, đủ checksum
  0001..0004, corpus R2 active và fingerprint 12 bảng dữ liệu Memory. Không suy
  trạng thái DB từ kết quả lịch sử.
- Thêm migration additive `0005_rag_dense.sql`, `embeddings.py`, `retrieval.py`;
  mở rộng repository/ingest method và CLI, dùng nguyên compiler R1. Không sửa
  0001..0004. Thêm `test_r3.py`, `rag_r3_demo.py`, `rag_r3_verify.py`,
  [R3_DENSE.md](R3_DENSE.md), [R3_DEMO.sql](R3_DEMO.sql). Dry-run không kết nối/
  ghi DB hoặc chạy model forward; BM25 vẫn là mode được chọn tường minh.
- Model/tokenizer: `intfloat/multilingual-e5-small`, revision
  `614241f622f53c4eeff9890bdc4f31cfecc418b3`, CPU float32, 384 chiều,
  attention-mask mean pooling, L2, query/passage prefix đúng model card, không
  truncate. Hash sáu file cache khớp R0/R2, không tải lại. Lazy load, batch size 1
  theo config cũ; LRU tối đa 256 input, khóa space/input hash.
- Config hash `51e3d9e239d9d4b815acfb14c25d76773070ce32655bc99c0c127a93f649faf9`;
  space `0efc08c384554dbf940dc7989422cac711339d842593cfe39ede65611f62831e`.
- Corpus active cuối:
  `eade60e38068e555eeb77d6e97a27efab8ae26010ea1034f61bf2d582243080a`.
  Manifest tiếp tục hash toàn bộ `src/rag/*.py`; thêm/sửa R3 tạo version mới có
  chủ đích dù nguồn không đổi. Lượt đầu có corpus `d3d83fea…`; sau sửa guard type
  cho scalar SELECT, chạy lại tạo `eade60e3…`. Giữ cả hai version/artifact, không
  sửa manifest cũ hoặc tắt hash để ép khớp. Commit chỉ đổi HEAD không đổi bytes
  code nên không tự đổi corpus version; giữ HEAD lịch sử trong artifact.
- Config/lock/split 40/20/acceptance targets, nguồn BTC/QA và artifact R0/R1/R2
  không đổi. Xem đối chiếu hashes trong checks. Không sửa phần Vinh/Phụng.

### Bằng chứng DB/model thật

Run cuối:
[live-464746674ec74703bdbecbf92c5d61b7.json](../../artifacts/rag/r3-20261103/live-464746674ec74703bdbecbf92c5d61b7.json).
Lượt `live-bd6a08d186fa4d95b5639cf720ae5f89.json` giữ như lịch sử trước chỉnh
guard. Artifact ghi từng command/exit/timing, DB identity/checksums, full config,
code/model hashes, source/input hashes, IDs/scores/source text an toàn và Memory
fingerprints. `semantic_review=pending` trong raw live được bổ sung bằng review
riêng bên dưới, không sửa raw report lịch sử.

- Active: **14 documents / 97 chunks / 91 projected parent / 97 vectors × 384**.
  Norm đọc từ DB: **0,9999998836–1,0000001075**. DB lưu full embedding space/
  encoding config hash, FK input hash tới content hash chunk. Python lẫn DB chặn
  sai dimension/space, NaN/Inf/zero; thiếu vector không được dense-ready.
- `verify-dense` ở **tiến trình mới**, đọc DB và tính lại đủ **97 passage bằng
  model thật**, max absolute difference **0.0**. Persisted vector hash
  `588ff3e02257a84d95caf86a4553c653b0bfcfd83451328e24f04e531deb7cda`
  khớp tiến trình đọc khác. Cache passage lặp không forward; query đầu làm tổng
  forward input tăng 97 → 98, hai lượt query sau dùng cache.
- Query thật lặp từ tiến trình mới cho cùng IDs/scores. SQL `<=>` bind vector,
  corpus, space, limit; tie-break child ID collation C; unique-parent top-k và đủ
  97 child hits trong audit. Không ANN/reranker/hybrid/fallback từ khóa.
- Wrong space: **exit 1 / EMBEDDING_SPACE_MISMATCH**. Query dense corpus lexical
  R2: **exit 1 / DENSE_NOT_READY**. Python từ chối dimension 2 thay 384; DB
  **SELECT-only** cast sai vector(384) bị `DataException`, SQLSTATE `22000`.
  Negative writes chỉ chạy trong DB UUID của test, không ghi vector lỗi lên DB live.
- Fingerprint **12 bảng dữ liệu Memory không đổi** từ precheck đầu tới kiểm cuối;
  sổ migration thêm 0005. Không xuất dữ liệu khách. Lexical-ready và readiness
  theo `(corpus, space)` độc lập; R2 và hai version R3 được giữ riêng.
- [sql-demo.json](../../artifacts/rag/r3-20261103/sql-demo.json): chạy nguyên file
  R3_DEMO.sql qua Psycopg ở chế độ read-only, bốn result groups có 1 / 97 / 2 / 5
  rows (active / vectors active / hai version dense / migrations). Chưa demo UI
  VS Code ở R3.

### Semantic smoke và latency

[semantic-review.json](../../artifacts/rag/r3-20261103/semantic-review.json) là
review bởi Codex từ source text sau ranking, **chưa có independent human sign-off**.
Giữ đủ bốn câu tự viết và cả lỗi, không lấy QA expected, không sinh answer.

| Input đổi cách diễn đạt | Quan sát | Giới hạn |
|---|---|---|
| Áo chật muốn đổi cỡ khác có tốn tiền không? | DT-OLD-03 0,852764; DT-03 0,842296 | Đúng chủ đề nhưng bản cũ đứng đầu; chưa chọn version theo ngày |
| Vừa nhận áo bị bó, lần đầu gửi lại lấy cỡ rộng hơn, ai chịu cước? | DT-OLD-03 rank 1, CL-01 rank 4, DT-03 rank 9 | Current chunk ngoài top-5; QT-05 về lỗi sản phẩm là distractor |
| Không có tiền mặt lúc nhận hàng, trả bằng cách nào? | DT-OLD-01 rank 1, VC-03 rank 3, VC-04 rank 9 | Lệch sang hạn đổi trả, thiếu đoạn phương thức thanh toán trong top-5 |
| Nhiều bụi mịn, thiết bị làm sạch không khí phù hợp phòng nhỏ? | SP-AIR-02 0,871396; FAQ-01, FAQ-03, FAQ-02, SP-AIR-01#c006 | Đúng chủ đề; không thay xác minh diện tích/giá/tồn kho |

- Process ingest **32,18 s**, duplicate **11,07 s**, dry-run **9,47 s**;
  verify/recompute + warm samples **26,95 s**. Cold CLI query dense khoảng
  **10,70–11,33 s/process**, search gồm cold model load **8,65–9,34 s**,
  riêng SQL **2,22–4,62 ms**.
- Model đã load, query chưa cache: search **218,26 ms**, encode **59,85 ms**.
  Hai lượt cùng query cache: search **167,72 / 144,61 ms**, encode **0,30 / 0,47 ms**;
  SQL **2,12–3,05 ms**. Chỉ ba mẫu lặp cùng câu, **không phải p95 đại diện** hay
  bằng chứng acceptance latency/60 QA đạt. Hardware/RAM trong artifact, CPU 4 threads.
- BM25 vẫn trả DT-03 **9,265008**, CL-01 **8,835319**, DT-OLD-03 **4,804214**.
  Đây là baseline được chọn tường minh, không fallback từ dense.

### Kiểm tra và tái lập

- `scripts/rag_r3_verify.py`: **exit 0, 96 passed, 0 failures/errors/skipped**,
  **88,55 s**. JUnit/log:
  `reports/rag/r3/604ef3f9091e42df82bd49e2886a732d/`.
- **FakeEmbedder** chỉ dùng kiểm cơ chế vector/cosine/ranking. PostgreSQL thật
  ở DB UUID kiểm roundtrip, partial readiness, rollback, active lexical,
  dimension/space/hash/nonfinite/zero, empty DB, config tampering, upgrade từ
  0004 với lexical + Memory sentinel. Regression R0/R1/R2 và migration Memory
  clean/upgrade/checksum vẫn chạy. Số pass không chứng minh tìm/trả lời đúng.
- Lượt sandbox đầu lỗi WinError 5 trên basetemp UUID, không tính đạt; giữ log
  `reports/rag/r3/final-tests.log`. Chạy lại với quyền thực thi được cấp, UUID mới:
  lượt phát triển 93 passed; suite cuối thêm ca upgrade/empty/corrupt cache đạt 96.
  Lint E501 và pyright scalar fetchone optional đã được sửa/kiểm lại; live cuối
  chạy trên version code mới. Sau chỉnh help/nhãn lỗi CLI, bốn ca CLI/dry-run
  chạy lại đạt **4 passed / 0 skipped**, 15,04 s (`reports/rag/r3/final-cli.xml`).
- [checks.json](../../artifacts/rag/r3-20261103/checks.json): lệnh/exit lint,
  format, typecheck, lock/pip, split, source/history drift; hash JUnit và code;
  DB/model evidence và các gate còn thiếu. Các kiểm này exit 0.
- Demo: `.venv/Scripts/python.exe scripts/rag_r3_demo.py` (có migrate/ingest sau
  precheck chỉ đọc). Query:
  `.venv/Scripts/python.exe scripts/rag_cli.py query 'Áo chật muốn đổi cỡ khác có tốn tiền không?' --mode dense --top-k 5 --show-text`.
  Env/cache, verify model, negative demo và ownership DB test ở
  [R3_DENSE.md](R3_DENSE.md). Không cần chạy lại demo chỉ vì commit tài liệu.

### Gate và bàn giao R4

**R3 live kỹ thuật đạt; semantic còn lỗi, acceptance targets chưa được đo.**
Có thể bắt đầu R4 để xây service/version/guardrail trên retriever thật. R4 cần
kiểm đủ candidate/related evidence sau lọc, không giả định dense top-1 là policy
đúng, không biến lỗi vận hành thành abstain đúng. Lỗi ranking phải giữ trong
báo cáo; so cấu hình/tối ưu thuộc R5, benchmark 60 QA và review thuộc R6.
Chưa có service timeout/cancellation: local inference hiện synchronous, subprocess
demo có timeout 180 s; deadline/error handling của service là việc R4.

Provider/responder/agent và provenance ngày/SKU với Phụng/Vinh, Q57/Q43/COD vẫn
mở; không bịa ngày nhận hay sửa BTC/nhãn để đóng. Chúng không chặn phần service
độc lập, nhưng chặn kết luận tích hợp hoàn chỉnh. R4 chưa triển khai trong R3.

Cập nhật tài liệu sau R3: sửa lỗi mất dấu của phần PROGRESS này bằng UTF-8,
không đổi code/model/DB hoặc artifact nghiệm thu. Bộ prompt và kế hoạch commit
cá nhân nằm ngoài repo trong `w3/`.

## R4 — Kết quả thực hiện ngày 03/11/2026

**Đã triển khai service độc lập; live kỹ thuật đạt trong phạm vi đã kiểm.
Gate nghiệm thu chất lượng R4 chưa đạt, trạng thái tổng vẫn `in_progress`.**
Không gọi đây là answer/agent thật hoặc RAG hoàn chỉnh. Thiếu LLM không chặn
service output; giới hạn coverage/provenance mới là phần còn mở của gate này.

### Code và identity

- Giữ `feat/rag-pipeline`, HEAD đầu/cuối
  `2e83cb3b3b7ef70ca904c85d3273d7e98f444138`, khác HEAD lịch sử trong artifact
  R3 do commit của người dùng. Không commit/push/đổi nhánh/reset; giữ `debug.log`.
- [precheck.json](../../artifacts/rag/r4-20261103/precheck.json): kiểm mới **chỉ
  đọc trước khi sửa**. Sandbox bị WinError 10013; lần ngoài sandbox được phép
  xác nhận PostgreSQL 17.11, vector 0.8.7, checksum 0001..0005 và active R3
  `eade60e3…` với 97 vectors. Không lấy trạng thái hoạt động từ artifact R3.
- Thêm `src/rag/service.py`, `policy.py`; mở rộng config và
  `BM25Snapshot.candidates` để lấy ranking từ implementation cũ, không dựng
  retriever/compiler khác. CLI `search`; `rag_r4_demo.py`, `rag_r4_verify.py`,
  `rag_r4_checks.py`; reuse runner R3 với stage/report/DB UUID riêng.
- Giữ `KnowledgeRequest -> KnowledgeResult`, `knowledge/1.0`, schema và fixture
  cũ. Không cần migration 0006. Checksum **0001..0005 không đổi** ở cả files/DB;
  BTC, QA, dataset, Memory, agent/tools, metadata R1, locks và split/targets cũ
  không đổi; có lệnh đối chiếu ở checks-final.
- Active cuối:
  `cf9194550f87b76a60937df47a1b56314388f4b7ae53c905842e3dbdae64df3c`.
  Config hash
  `b702cd9d0e6794012ea6e34bd1f5d7b142aac92f8e4aae9963d13cf1d33458d9`.
  Model/revision/cache/space giữ nguyên R3, space `0efc08c3…`; không tải model.
- Manifest tiếp tục hash mọi `src/rag/*.py` và full config. Có **5 version R4**
  trong các lượt phát triển/kiểm lại; giữ nguyên snapshot/artifact trước. Bản
  cuối được chỉ rõ bên dưới. Không đổi HEAD/hash trong artifact để ép khớp.
  Reingest bằng compiler + LocalEmbedder thật, không copy vector sang version
  mới chỉ vì cùng space. Duplicate/input hash/cache semantics R3 được giữ.

### Hành vi đã triển khai

- `KnowledgeService.search` revalidate request → worker persistent → compiler
  source/projection/metadata/manifest so snapshot DB → retriever thật → policy →
  result/model_view. Audit local giữ **ranking gốc**, chỉ IDs/hash/rank/score;
  không raw nội bộ và không đi vào model_view. Trace ghi mode/budget/config/
  corpus/space, lọc và expansion có nguồn.
- Mode **dense** tường minh; candidate **20**, bổ sung đến **60** nếu chưa có
  primary sau lọc; thêm related parents từ metadata. Không đổi ranking, không
  threshold similarity, không fallback BM25/hybrid/fuzzy/reranker/ANN. BM25
  baseline vẫn chọn tường minh. Thiếu budget cho changelog thì abstain.
- Chính sách chung dùng ngày gọi; đơn cụ thể dùng ngày đơn cho version, ngày
  nhận cho số ngày đã nhận. Ngày chỉ nêu trong query không thành dữ kiện đã
  xác minh. Thiếu ngày hỏi/`order.status`; có ngày caller vẫn
  `needs_clarification` + evidence đúng version và cảnh báo provenance. Không
  tự kết luận còn hạn/đủ điều kiện hay bịa received_on.
- Đổi trả cũ/mới thêm CL-01. Bảo hành BH-01/CL-04 có ngoại lệ 24/36 tháng theo
  ngày đơn, luôn yêu cầu `catalog.search` vì catalog có ưu tiên SKU. Q57/Q43/COD
  và provenance ngày/SKU chưa đóng.
- Chặn nội bộ/PII/injection trước export, kể cả reason/warnings; request_id có
  PII bị từ chối bằng mã lỗi cố định để không phản chiếu ra result. Projection
  được compiler tái tạo từ source; cờ public/hash do caller tự khai không đủ.
  Future/expired promo không xuất ví dụ chương trình; yêu cầu catalog/pricing.
  Lịch NB-02 không thành tồn kho hiện tại, kể cả ngày dự kiến đã qua.
- Bốn decision có lý do an toàn. Y tế/COD conflict cần `handoff.transfer`.
  Đổi/sửa đơn yêu cầu `order.status`/`order.update`; tạo đơn dùng
  `handoff_required` + `handoff.transfer` vì contract không có `order.create`.
  Không xác nhận nghiệp vụ thay kết quả tool.
- Deadline service **45000 ms**, gồm cold compiler/model/inference/DB/policy và
  chờ lock. Hết hạn dừng process, hủy kết quả muộn; teardown OS có thể thêm
  tối đa khoảng 2 giây. DB vẫn connect 3 s, statement 3000 ms. Không dùng timeout
  subprocess demo 180 s làm deadline service.
- Contract không có decision lỗi riêng: lỗi vận hành trả evidence rỗng,
  `abstain` + `OPERATIONAL_ERROR` và mã cụ thể; sidecar
  `status=operational_error`. **Không tính đây là abstain nghiệp vụ đúng**.
  Không trả answerable khi DB/model/source lỗi, không echo DSN/exception.

### Bằng chứng thật và test

Artifact cuối:
[live-25f050cf9364442fa6e66e3753a4ab2a.json](../../artifacts/rag/r4-20261103/live-25f050cf9364442fa6e66e3753a4ab2a.json),
[checks-final.json](../../artifacts/rag/r4-20261103/checks-final.json),
[semantic-review.json](../../artifacts/rag/r4-20261103/semantic-review.json),
[cli-policy.json](../../artifacts/rag/r4-20261103/cli-policy.json).
Review là Codex đọc source/model_view, **chưa có independent human sign-off**.

- Demo `scripts/rag_r4_demo.py --ingest --failures`: **exit 0**. **16 ca** gồm
  chính sách thường, đơn cũ/mới/thiếu ngày/ngày chỉ trong query, bảo hành cũ/mới,
  radon, tương thích xe, nội bộ, injection, y tế, tồn kho, future promo,
  tạo/thay đổi đơn; thêm cả **4 smoke R3 gốc**. Có request/result/model_view và
  audit thật; không QA labels, không answer generator/fake responder/agent.
- Recompute đủ **97 passage bằng model thật**, sai số **0.0**, vector hash
  `588ff3e0…` khớp R3; 14 documents, 97 vectors × 384. Đây là tái kiểm model/DB,
  không phải bằng chứng tất cả câu hỏi answerable.
- Sáu ca lỗi thật: corpus lịch sử bị từ chối trước reingest; connection refused;
  cold worker hard deadline; cache model/tokenizer thật bị thiếu; statement
  timeout do lock DB UUID riêng; text/hash mismatch sau sửa DB UUID riêng.
  Tất cả evidence rỗng và operational_error. Không sửa/lock corpus live cho
  negative writes. Timeout quan sát ở cold worker, chưa đo riêng kernel model
  đang treo. DB test chỉ tạo/drop UUID do runner/demo sở hữu.
- **12 bảng dữ liệu Memory có fingerprint không đổi** so precheck đầu; checksum
  migration 0001..0005 và snapshot R0–R3 không đổi. Có 8 corpus versions được
  giữ (3 lịch sử + 5 R4), không reset/xóa volume/dữ liệu.
- `scripts/rag_r4_verify.py`: **exit 0, 221 passed, 0 failed/error/skipped,
  155,55 s**. JUnit/log/command tại
  `reports/rag/r4/0952a8ea762044c48cd08341c0e403ad/`; hashes trong checks-final.
  Regression R0–R3, DB migrations và knowledge/schema fixtures chạy cùng R4.
  Fake ranking/repository/FakeEmbedder chỉ kiểm cơ chế, không chứng minh semantic.
- Test R4 có positive/negative ngày đơn/nhận, ngoại lệ bảo hành, nội bộ,
  unknown/medical/vehicle, projection/candidate/source/hash forgery, input và
  evidence injection/PII, receipt age, thiếu evidence/budget, bổ sung candidate,
  audit không đổi, deadline/process cleanup. Guard facet giữ dấu để không coi
  “có hóa đơn” là evidence “cỡ”; thêm regression cho lỗi này.
- Ruff lint/format, pyright, contract/schema generator check, split 40/20,
  uv lock offline/pip check, git diff/check nguồn khóa: **exit 0** ở checks-final.
  `checks.json` ban đầu **exit 1** vì gọi schema script bằng file path khiến
  `ModuleNotFoundError: src`; giữ artifact thất bại. Sửa runner thành
  `python -m scripts.validate_scenario_handoff --check-schemas`, kiểm lại ở
  `checks-final.json`, không sửa contract hay nguồn validator để che lỗi.
- CLI demo thật **exit 0**, `answerable`, evidence DT-03 + CL-01:
  `.venv/Scripts/python.exe scripts/rag_cli.py search docs/rag/R4_DEMO.request.json --audit`.
  Hướng dẫn và giải thích decisions/errors ở [R4_SERVICE.md](R4_SERVICE.md).

### Semantic, gate và việc tiếp theo

**Không sửa ranking R3 để làm đẹp kết quả.**

| Smoke tái kiểm | Ranking gốc | Service R4 / giới hạn |
|---|---|---|
| Đổi cỡ ngắn | DT-OLD-03 #1, DT-03 #2 | General policy dùng ngày gọi → DT-03 + CL-01, answerable evidence-only |
| Đổi cỡ dài | DT-OLD-03 #1, CL-01 #4, DT-03 #9 | `abstain`; cách diễn đạt ngoài intent coverage hiện tại, chưa giải quyết |
| Không có tiền mặt | DT-OLD-01 #1, VC-03 #3, VC-04 #9 | Trong budget 20 có VC-04 trực tiếp → answerable evidence-only; không hứa phương thức cho người giao/COD transaction |
| Máy lọc cho phòng nhỏ | SP-AIR-02 #1, các FAQ/child liên quan | `abstain`; recommendation ngoài coverage service bảo thủ |

Gate kỹ thuật source/version/disclosure/decision/error đã có bằng chứng live
trong **phạm vi ca đã chạy**. Gate nghiệm thu chất lượng service **chưa đạt**:
intent/phạm vi dùng rule còn hạn chế, không phải semantic entailment tổng quát;
multi-hop/claim đầy đủ chưa đánh giá; provenance ngày/SKU và tranh chấp vẫn mở.
Guard PII/injection là defence bổ sung, chưa chứng minh nhận diện mọi tên/địa chỉ
hoặc mọi injection. Không có external responder/agent để kiểm đường đó.

Cold service mẫu chính sách 13,75 s; các ca warm thường khoảng 1,1–1,6 s trên
máy hiện tại, gồm revalidation compiler. Đây không phải p95, không đạt thay cho
acceptance targets. Chưa benchmark 60 QA, chưa đo false abstain/answer correctness,
chưa tune tập validation. Không suy chất lượng từ 221 tests hay cosine cao.

Lỗi ranking/coverage giữ trong báo cáo để thiết kế thí nghiệm R5 **khi được yêu
cầu**; R5–R8 chưa chạy. Ưu tiên tiếp: review evidence độc lập và thống nhất
provenance với Vinh/Phụng; giữ contract hoặc version/generate/regression nếu cần
mở rộng. Không tự bật kỹ thuật hay chốt Q57/Q43/COD.

Commit đề xuất cho người dùng thực hiện sau review:
`feat(rag): add source-verified knowledge service with policy and deadlines`.
Chưa commit/push.

## R0–R4 rà soát tiếp và R5 development — 03/11/2026

**Không kết luận R0–R4 đã hoàn chỉnh toàn bộ.** Người dùng cho phép giữ gate
provenance mở khi chưa có nguồn xác minh thực. Phần R5 chạy là đo phát triển độc
lập theo giới hạn prompt, không phải bỏ qua gate chất lượng hoặc nghiệm thu R6.
Xem [R4_REVIEW.md](R4_REVIEW.md) và [R5_DECISION.md](R5_DECISION.md).

- Git đầu/cuối `feat/rag-pipeline`, HEAD `a6f2f0c69e25c4942d398bee4956bfbd6c452287`;
  đầu chỉ debug.log untracked. Không commit/push/đổi nhánh. Precheck mới chỉ đọc:
  [precheck.json](../../artifacts/rag/r4-review-20261103/precheck.json). DB hoạt
  động với 97 vectors R4; không suy trạng thái từ artifact cũ.
- Sửa service ghim code/config/snapshot compiler; kiểm code hash và source/
  metadata mỗi request, so snapshot DB đầy đủ. Tái sử dụng snapshot compiler sau
  kiểm nguồn để tránh recompute toàn bộ projection từng request; không cache
  result bỏ qua ngày/quyền/version. Hot code change trả lỗi cần restart process.
- Sửa seen set sau chọn primary để không mất related evidence đã bị bỏ khỏi
  tập cuối. Kiểm mọi related parent được phép, không chỉ changelog. Related
  parent chia nhiều child mà chưa đủ context thì abstain, không xuất một phần
  rồi báo đủ. Câu thanh toán hỏi thời gian phải có evidence thời gian.
- Bản sửa R4: **227 passed, 0 skipped/error/failure, 171,95 s**, exit 0, report
  `reports/rag/r4/5870cdf225a8456c947cd578616e3f88/`. Unit metadata tổng hợp/fake
  ranking chỉ kiểm cơ chế. Không suy semantic correctness từ số pass.
- Live R4 **exit 0**, **17 ca + 4 smoke + 6 lỗi thật**, recompute 97 passage;
  [live-d24120cc2359491194359cc4799a6836.json](../../artifacts/rag/r4-review-20261103/live-d24120cc2359491194359cc4799a6836.json).
  [checks.json](../../artifacts/rag/r4-review-20261103/checks.json) đạt checks
  kỹ thuật; gate chất lượng vẫn mở. Checksum migrations 0001..0005 giữ nguyên.
- Nguồn provenance: kiểm adapter mặc định và order_status mock, không có ngày
  ký nhận được xác minh. Không đổi contract để nhận cờ verified tự khai, không
  bịa received_on từ created_on/delivered. Đã chốt hướng trusted adapter +
  sidecar khi có nguồn thật; giữ order.status/catalog clarification hiện tại.
- Q57 tái hiện bằng **mock BTC tham chiếu**, tổng public hai quote 10.135.000,
  không tạo đơn/ghi Memory; COD vẫn khác biệt cách diễn đạt ở đúng 10 triệu,
  Q43 vẫn thiếu ngày nhận. [source-disputes.json](../../artifacts/rag/r4-review-20261103/source-disputes.json)
  ghi phân biệt mock với tool thật. Không sửa BTC/expected labels để đóng.

### R5 đã đo và quyết định

Lệnh `.venv/Scripts/python.exe scripts/rag_r5_development.py`, **exit 0**.
Report [development-36689f75614f4bbdbcf032b519fc115c.json](../../artifacts/rag/r5-20261103/development-36689f75614f4bbdbcf032b519fc115c.json).
Mỗi trial chạy đúng **40 development**, cùng source/chunk/input hashes, context
REF 15/10 có nguồn; không suy ngày đơn/nhận từ đáp án, không dùng SKU gold.
QID/labels chỉ ở evaluator, runtime nhận query/date/request UUID. Validation
20 câu và benchmark đủ 60/answer/agent **không chạy**.

| Trial | Ranking R@3 | Ranking R@5 | Multi-hop full@5 | Evidence R@5 | Warm service p95 |
|---|---:|---:|---:|---:|---:|
| BM25 DB thật | 71,79% | 78,21% | 62,50% | 2,56% | 109 ms |
| Dense E5/DB thật | 73,08% | 80,77% | 75,00% | 2,56% | 297 ms |
| RRF k=60 offline từ ranking thật | 75,64% | 84,62% | 62,50% | chưa đo | chưa đo |

Mẫu số retrieval 39 có labels, multi-hop 8; mỗi trial 40/40 request, 0 lỗi vận
hành. Ba warm-up ngoài mẫu p95; cold request đầu BM25 5922 ms, dense 7782 ms.
RRF chỉ exploratory evaluator, chưa đo service/safety/latency, không bật hybrid.
Không so score cosine trực tiếp với BM25. Không gọi thiếu phép đo là pass.

Mỗi backend **30 abstain, 10 needs_clarification, 0 answerable**. Không được
tính 30 abstain là đúng; evidence coverage 2,56% cho thấy rule intent/scope hiện
tại chưa đáp ứng corpus. Lỗi policy/claim coverage khác lỗi ranking. Không vá
rule theo QID/câu development; không nới disclosure/provenance để tăng điểm.

Giữ dense baseline vì tốt hơn BM25 ở ranking R@5/multi-hop trong lượt đo này;
**chưa chọn được cấu hình đạt chất lượng**. RRF tăng Recall tổng nhưng giảm
multi-hop, vẫn dưới mục tiêu; chưa có cơ sở đưa vào service mặc định. Fuzzy/
reranker not_run với lý do ở decision record, ANN off. Cấu hình baseline giữ
nguyên bytes/hash để tái lập, chưa phải cấu hình được duyệt để nghiệm thu R6.

Hai corpus riêng: BM25 `b2e5bae6…`, dense `4fe775cd…`, đều đủ vector đúng space;
active cuối là dense. Không dùng nhầm version dù cùng model/input set. Memory
fingerprint không đổi; corpus/artifact lịch sử được giữ, không tải lại model.
Demo [demo.json](../../artifacts/rag/r5-20261103/demo.json) giữ lỗi distractor/
bản cũ đứng đầu; không công bố cải thiện service khi chưa có.

Thêm 3 unit tests metric (synthetic, **3 passed**, exit 0), phân biệt fraction
Recall/any-hit, unique parents và mẫu số có error. Scoped lint/format/typecheck
và đối chiếu nguồn khóa ở [checks.json](../../artifacts/rag/r5-20261103/checks.json).
Không chạy lại toàn bộ suite chỉ vì thêm evaluator sau regression R4.

**Gate R4 và R5 chất lượng chưa đạt; R6–R8 chưa chạy.** Việc còn phải làm là
thay kiểm intent/scope heuristic bằng cơ chế claim/evidence có coverage và review
nguồn đủ rộng, cùng nguồn ngày/SKU thực. Không thể đóng các gate bằng số pass,
fixture viết tay, similarity cao hoặc tự chốt tranh chấp. Không tự commit/push.


## Đối chiếu BTC, sửa claim và hoàn tất phép đo tiếp — 04/11/2026

- Nhánh/HEAD giữ `feat/rag-pipeline`, `a6f2f0c69e25c4942d398bee4956bfbd6c452287`.
  Không commit/push, không đổi nhánh. Hai file BTC mới giữ bytes. Xem
  [BTC_CLARIFICATIONS.md](BTC_CLARIFICATIONS.md); probe AST/synthetic ở
  `artifacts/rag/btc-review-20261103/reference-6a4ec2dacab344beb62a5ab1c63f7483.json`.
- Q&A câu 9 đóng tranh chấp scoring COD đúng 10 triệu. Service yêu cầu quote
  xác minh thay handoff chỉ vì biên; không xác nhận giao dịch. Evaluator mới sửa
  alias order ID/ASR; rag_eval AST không đổi. Phân biệt BTC any-hit và fraction
  recall, giữ missing/error trong mẫu số; không đổi acceptance targets.
- Policy revision `source-claims/2`: kiểm ý hỏi từ body, nhiều parent có thể bổ
  sung claims; đủ source-linked dependencies trong budget; trace required/covered
  claims. Tách thời hạn thanh toán/hoàn tiền/đổi trả, không mượn hạn nghiệp vụ khác.
  Dùng lại compiler/repository/retrievers; knowledge/1.0 không đổi, không migration.
- Demo đầu `live-46b6e658810c4a38b98e00be6e1f2f7c.json` exit 1 phát hiện ghép nhầm
  hạn giữ đơn; giữ artifact, thêm regression rồi sửa. Regression cuối **247 passed,
  0 skipped/failure/error, 187,78 s**, report `reports/rag/r4/a8bcd05bf807452cae09e889b2d40d28/`.
- Demo sau sửa **exit 0**, 23 ca + 4 smoke + 6 lỗi thật, 97 passage recompute sai
  số 0,0: `artifacts/rag/btc-review-20261103/live-1295477c275144f79e4d7b04d566406a.json`.
  `checks.json` exit 0 kỹ thuật; `semantic-review.json` ghi review nguồn của Codex,
  không phải human answer review độc lập. Smoke dài/online payment/room vẫn mở.
- Tiếp tục sáng 04/11: precheck R5 phát hiện container PostgreSQL stopped; lệnh
  dừng exit 1 trước ingest. Khởi động lại container có sẵn, không reset/đổi volume,
  rồi đo R5 exit 0. Report mới `artifacts/rag/r5-20261103/development-0a9bf3a30bd84e06929d316d1fa08ba2.json`.
  Giữ tên thư mục 20261103 cho chuỗi thí nghiệm; timestamp report ghi đúng UTC.
- Mỗi mode đủ 40 development, 0 operational errors, request/source/input set khớp.
  BM25 ranking fraction R@5 78,21%, full multi-hop 62,50%, warm p95 750ms;
  dense 80,77% / 75% / 719ms. Cả hai evidence fraction R@5 **26,92%** (cũ 2,56%),
  10 answerable / 21 abstain / 8 clarification / 1 handoff. Không suy 10 câu đúng
  cuối cùng từ decision; review còn 15 lỗi coverage/intent, evidence multi-hop 0%.
- Grid offline weighted RRF k=10/30/60 × lexical weight=0,25/0,5/1. Best measured
  k30/w0,5: fraction R@5 87,18%, BTC any-hit 92,31%, multi-hop 75%; không đạt
  target nội bộ. Chưa có hybrid service/safety/latency, không bật mặc định.
  Fuzzy/reranker not_run, ANN off. Không tải model mới; RAM precheck khoảng 1,1GB.
- Dense active cuối `ba1094b4d985d4d3cf2d3f3d5ee9fa80d5b6f45791fb23236944c9712a7d8f63`,
  config `504d89bdb2c571f741cdedb6a6b2f4a038d6b53d2a0143cb2b0f0ce27d66cd6c`.
  Reingest có chủ đích, giữ snapshots lịch sử; không đổi HEAD trong artifact.
  `final-state.json` xác nhận 97 vectors, Memory/checksum 0001..0005/BTC bytes
  không đổi. `development-review.json` phân loại 40 dev, không đọc expected để
  điền context. Validation 20 và R6–R8 chưa chạy; không sinh answer/agent giả.

**R0–R3 kỹ thuật giữ đạt; R4/R5 chất lượng chưa đạt.** Nguồn mới giúp đóng COD
scoring và cách chấm, không bổ sung ngày nhận/SKU được xác minh, Q57 hoặc Q43.
Phần còn lại là coverage/claim/scope/entity và provenance, không được dùng số
pass, any-hit hay fixture để đóng gate. Giữ dense baseline là best measured
service hiện có, chưa gọi cấu hình production đạt mục tiêu.


## Chặng A — sửa evidence policy, 04/11/2026

Phạm vi A đã triển khai, kiểm và đo lại; **không đóng quality gate R4/R5**.
Xem [STAGE_A.md](STAGE_A.md). Không chạy B–D, validation 20 hoặc đủ 60 QA;
không có responder/answer LLM. Không commit/push/đổi nhánh.

- Đọc AGENTS hai cấp, meeting, kế hoạch/quy ước, handoff, code và nguồn thật.
  Git đầu/cuối feat/rag-pipeline, HEAD a6f2f0c69e25c4942d398bee4956bfbd6c452287.
  Giữ thay đổi trước đó và hai file BTC mới; DB chỉ đọc kiểm lại trước ingest.
- Tái đo baseline đúng 40 dev × BM25/dense, 0 errors: report
  `artifacts/rag/r5-20261103/development-7dd60973c8c447e0aaf60abd48d26ba0.json`.
  Baseline reference/hash/protected sources/Memory ở
  `artifacts/rag/stage-a-20261104/baseline.json`.
- Policy **bound-claims/3** bổ sung intent/claim có nguồn, cú pháp/quantity theo
  vai trò, scope theo subject, typed time windows, privacy guidance/action,
  callback/quote/promotion/stock routing. Không tăng stop words để vá từng query,
  không QID/expected/labels trong runtime. Witness local chỉ IDs/body hash.
- Không mượn pin AA/cân nặng Medela cho Spectra. Subject rút gọn chưa bind được
  hoặc multi-entity không có alignment thì fail closed. Table SKU caller không
  tự là provenance. CL-04 không được đánh dấu phải áp dụng cho Xiaomi.
- Kiểm biên phòng, strict dưới 15m² và unit spacing; hỏi chiều cao để tính CADR.
  FAQ dưới 15m²/Mini không đủ thay catalog Mini tối đa12m²; cần catalog source
  ưu tiên. Không sửa corpus để giải quyết khác biệt. Xóa thật cần handoff,
  không xác nhận đã xóa; knowledge/1.0 không có tool privacy.delete.
- Một lượt warm-up operational failure khi import sorting làm bytes đổi lúc
  ingest, chưa chạy development: giữ operational-attempts.json. Evaluator nay
  lưu cả precheck/warmup/error/counts, không dùng lỗi đó làm refusal đúng.
  Regression biên có một lượt failed rồi được sửa unit normalization; XML/log
  giữ nguyên. Lỗi in cp1258 được tránh bằng PYTHONIOENCODING=utf-8 cho lượt sau.
- Regression cuối **265 passed, 0 skipped/failure/error, 245,22s**, exit0:
  `reports/rag/r4/9d761e606fe944ee9f3ec45417afe116/`. Unit fake ranking/provider
  chỉ kiểm cơ chế. Demo cuối **exit0**, 34 service + 4 smoke + 5 lỗi thật, 97
  passage recompute sai số0,0:
  `artifacts/rag/stage-a-20261104/live-ec70f411bd304628803c1f447475c454.json`.
  Không có reingest-required failure ở build cuối vì active đã đúng version;
  các demo trước trong cùng thư mục giữ ca đó. Không xóa failed/intermediate.
- Candidate đúng 40 dev mỗi mode, 0 operational errors:
  `artifacts/rag/r5-20261103/development-b7cfea476e804bea8e26af35090ad7b7.json`.
  Comparison `artifacts/rag/stage-a-20261104/comparison-4afcca84141c4e63b2dfc14377880f0b.json`
  xác nhận request/context/source/embedding inputs khớp, ranking giữ nguyên
  từng parent. Cải thiện là policy/selection, không phải thay retriever.
- Dense raw fraction R@3/R@5 **73,08%/80,77%**, BTC any-hit@5 **84,62%**, full
  ranking multi-hop **75%**, không đổi. Evidence fraction R@5 **26,92%→44,87%**;
  BM25 **26,92%→42,31%**. Evidence full multi-hop vẫn **0%**. Denominator retrieval
  39, multi-hop8; tất cả40 vẫn chạy. Không đổi labels/targets để hợp thức hóa số.
- Dense decisions 13 answerable/20 clarification/6 abstain/1 handoff;
  BM25 14/19/6/1. Q41 chọn QT-01 so VC-03+related khiến mức thận trọng/quote còn
  khác. Không coi clarification hay số answerable là final answers đúng.
  Warm p95 BM25 234ms/dense610ms; cold đầu warm-up13328/13562ms, loại3 warm-up.
  Tài nguyên/process cùng chạy ảnh hưởng, không tuyên bố speedup do policy/SLA.
- Review cả40 query+source+result/model_view ở
  `artifacts/rag/stage-a-20261104/development-review-b7cfea47.json`; body nguồn và
  mọi source_hash đã đối chiếu. Review Codex được revalidate output/source từ
  lượt review trước, không phải human answer review độc lập. Không dùng fixtures
  viết tay để gọi đây là bằng chứng LLM/agent.
- Dense cuối `53fc9d1d0f6bf337476b0fb9cf274425d77da053c489f707047f008009a5837b`,
  BM25 `cc84ffffa36bfa708dcd3e3ea09959fcde8998764888f6b5dc5d6eb9bce5a696`, config
  `db10c5319ed104287d5e4f40b5c32c0698f922483f1a1c17e68488904fc8668b`.
  Same space/input không thay việc version/reingest; snapshot cũ giữ lại.
  `final-state.json`: 97 vectors, source bytes được bảo vệ/Memory/checksums
  0001..0005 không đổi, current code khớp manifest và candidate corpus.
  `checks-locked-build.json` liên kết final code/config/live/tests, không overwrite
  `checks-final.json` của build trung gian. Không bật hybrid/fuzzy/reranker/ANN.

**Gate còn mở / readiness:** table row/entity binding Q14/Q34; partial claim
coverage Q23/Q33/Q37/Q59; chiều cao/catalog Q30; order/receipt provenance Q42/Q43;
basket quote Q57; raw ranking targets và full multi-hop evidence; answer/provider/
agent chưa có. Không tuyên bố tất cả15 lỗi cũ thành câu trả lời đúng chỉ vì đã
định tuyến tool. Giữ dense best measured service, chưa phải production accepted.
Có thể thực hiện B khi được yêu cầu để giải quyết nguồn/tool/provider;
**chưa sẵn freeze chạy validation C**. Chặng A không tự triển khai B.

Commit đề xuất theo thay đổi: `fix(rag): bind evidence to query subjects`,
`test(rag): compare development policy trials`, `docs(rag): record stage A evidence`.

## 04/11/2026 — Chặng B: phần tích hợp độc lập có bằng chứng

Tiếp tục `feat/rag-pipeline`, HEAD `a6f2f0c69e25c4942d398bee4956bfbd6c452287`.
Đọc AGENTS hai cấp, meeting4, quy tắc/bàn giao bốn chặng, kết quả A và code
harness/contracts/identity/registry/mock thực. Không commit/push/đổi nhánh,
không chạy C/D, QA development/validation hoặc60. Giữ thay đổi A trước đó và
hai file BTC người dùng thêm. Người dùng xác nhận **chưa có provider/model team**;
không dùng env API key chưa xác nhận, không gọi LLM/download model.

**Đã triển khai trong phạm vi B:**

- Optional knowledge/grounded responder injection vào AgentHarness; không inject
  thì giữ hành vi cũ. Full/baseline đều gọi cùng service; chỉ Memory theo mode.
  Evidence-only output độc lập, thiếu provider không tạo agent answer/TTFT giả.
  Sidecar link run/scenario/call/turn/request_id, không đổi strict BTC TraceLog,
  không đưa RAG IDs vào facts_used. Có export riêng bỏ raw perception/tool args.
- ContextBroker dùng resolver identity hiện có, host authorizer default deny và
  kiểm membership đơn trong CRM của đúng identity; order_id/phone không đủ quyền.
  Registry chặn private status/update trước backend OR-by-phone. Catalog SKU
  được xác minh tách khỏi SKU order line; source/date caller không tự verified.
- Attestation MAC, request binding, TTL90s, source/backend hash, chống replay ở
  trusted-host boundary ngoài JSON knowledge1.0; worker kiểm lại. Giữ schemas và
  contract1.0. Lấy created_on thực từ runtime order.status, không promote seed
  date hoặc delivered thành created_on/received_on. Đơn cũ có ngày đã xác minh
  được chọn policy cũ + changelog có điều kiện, vẫn clarification nếu thiếu receipt.
- Nối quote/status/update qua registry chuẩn; dùng lại BTCMockTools/formulas,
  mỗi ReferenceSession có owned process/state riêng. Không mutation DB/đơn thật.
  Private guard, action approval, date binding, missing required tools rõ.
  Tạo đơn knowledge1.0 vẫn handoff.transfer; không thay bằng order.update.
- Sửa timeout adapter cũ chờ executor shutdown. Reference process bị terminate
  khi quá hạn và quarantine, không replay mutation. Generic callback dùng daemon
  thread chỉ dừng chờ/quarantine, không bảo đảm hủy side effect của callback tùy ý.
  Service45s vẫn worker deadline thực. Tool context timeout/source invalid là
  OPERATIONAL_ERROR với evidence rỗng, không biến thành clarification/refusal đúng.
- Public tool projection allowlist bỏ giá sàn, stock qty, CRM/PII và promo chưa
  kiểm disclosure. Ngày forecast quá hạn không tự thành in_stock. Responder seam
  chỉ nhận model_view + safe observations + Memory scalar; chặn error/missing tool,
  citation giả, unsafe/empty response và telemetry thiếu. Provider exception/
  timeout tách mã; transport cancellation/answer entailment thật chưa được kiểm.

**Lệnh và bằng chứng:**

- Read-only `scripts/rag_cli.py check`: DB PostgreSQL17.11/vector0.8.7 hiện hoạt
  động; pinned cache E5 có đủ files. Exit1 vì model-smoke chưa chạy ở precheck và
  provider chưa cấu hình, không phải DB hỏng. Sandbox không truy cập được endpoint;
  lượt đọc ngoài sandbox đã xác minh DB trước reingest, không suy từ artifact A.
- `scripts/rag_stage_b_verify.py`: build cố định **331 passed, 0 skipped/error/
  failure, 382,88s, exit0**; UUID DB test runner sở hữu, cleanup đúng ownership.
  Log/XML `reports/rag/r4/d6d720b37e924a078587e11dc30fc9f5/`. Trong đó23 test B
  phân biệt unit fake service/auth/provider/Memory với actual BTC backend.
  Lượt `fa90db90a7734bbead09da702444a0cb` có328 pass/1 fail do sửa code khi suite
  chạy; guard phát hiện hash đổi. Giữ log, chạy lại khi code đã cố định, không sửa
  test/expected để né guard. Lượt unit cuối trước suite23 pass/56,58s.
- `scripts/rag_stage_b_demo.py --ingest`, exit0: DB/E5 thật, cache offline,
  compiler/repository/CLI cũ; new corpus
  `802222aa24ed9e338a1852ed2951acd6a19f74cc4678590e8f44f4181df5ba98`, config
  vẫn `db10c5319ed104287d5e4f40b5c32c0698f922483f1a1c17e68488904fc8668b`,
  dense20/expanded60/deadline45000ms, không bật kỹ thuật R5 mới.
  `artifacts/rag/stage-b-20261104/live-f54eb1b5420c42d8b3d1c7d6dd164318.json`:
  20 lượt (10ca×2mode), 4 operational negatives thật. Owned order.create có ID
  thực từ BTC cho setup call_1→call_2, không gọi đó là order do agent tạo.
  Xác thực kênh là callback mô phỏng được gắn nhãn, không phải auth production.
- `scripts/rag_stage_b_tools_demo.py`, exit0:
  `tools-9305fb03f88e4f1bbcdb082801e30af9.json`, 7 probe thực trên BTC owned
  backend: expired promo, inventory, error SKU, authorization deny, date override,
  fingerprint cũ được inject và deadline transport. Timeout16ms, kill/quarantine;
  không khẳng định backend function đã chạy. Unit slow-worker riêng kiểm kill
  in-flight bằng marker; không dùng timing fake làm tốc độ tool/model thật.
- `scripts/rag_stage_b_review.py <live-report>`, exit0:
  `review-fe846e42bf104b0db2efdd5369dc591c.json`, đối chiếu cả20 result/model_view
  với source/projection thật; full/baseline cùng output/observations sau bỏ ID/
  timing. Đây là Codex self-review, không phải nhãn gold hoặc human answer review.
- `scripts/rag_stage_b_checks.py --live ... --tools ... --review ... --tests ...`,
  exit0: `checks-8002ec50ac5040bda95d04c79a0ce552.json`. 97 vectors, code/manifest
  khớp active version; giữ corpus A cũ. Cùng97 input hashes, stored vector diff0,0
  so A (không phải fresh-process recompute). Memory/protected source bytes/
  migrations0001..0005 không đổi. Không sửa BTC/dataset/Memory/contracts/labels.
- Ruff check exit0; format check38 file exit0; Pyright0 errors/warnings, exit0;
  `python -m scripts.validate_scenario_handoff --check-schemas` exit0 (authoring/
  contract examples, không phải live pipeline); git diff --check exit0. Không sửa
  generated schemas. Số test pass không thay bằng chứng retrieval/answer quality.

**Gate đã có bằng chứng mới / vẫn mở:**

| Gate | Bằng chứng B | Trạng thái |
|---|---|---|
| Service DB/E5 | Request→result→model_view, đúng version và negative context | Kỹ thuật trong20 lượt, không quality pass toàn bộ |
| Context từ reference | created_on + order SKU thực, catalog SKU scope riêng; deny truy cập | Đạt phạm vi mock có auth fixture |
| Ngày nhận | Backend không có received_on | Mở; không suy từ status/date |
| Tools | Chín adapter chuẩn, projection, errors, owned timeout | Kỹ thuật mock; backend production chưa nghiệm thu |
| Authorization thật | Repo chỉ có identity resolver, chưa có channel authentication | Mở, default deny |
| Provider/responder | Seam + fake unit regression; user chưa có cấu hình team | Mở; không LLM answer thật |
| Agent full/baseline | RAG chạy cả hai, unit Memory isolation; live demo Memory=None | Mở; chưa integrated-ready/100 turns |
| R4/R5/A chất lượng | Chỉ context có thêm nguồn; chưa đo lại development | Mở; không dùng B để đổi Recall/answer gate |

Giới hạn đã quan sát: SKU đúng/sai đều còn table clarification; đa ý giá/tồn kho
chỉ đủ tool vì host demo chỉ định, service chưa tự giữ đủ pricing intent; cách hỏi
“Xiaomi 4 Pro có hàng hiện tại chưa?” còn abstain/chặn inventory. Probe inventory
trực tiếp không xóa lỗi routing. Post-tool decision/answer protocol, claim/entity
coverage, Q57/Q43 và targets raw ranking/multi-hop vẫn mở; không điều chỉnh expected.
Ngày nhận/provider/auth thật thiếu không thể đóng bằng contract mới hoặc fixtures.
**Chưa sẵn freeze validation C, không tự chạy C/D hay gọi R7 nghiệm thu.**

Boundary diagram, field→source→trust, lệnh demo/verify, giới hạn deadline và điểm
nối cho Vinh/Phụng ở `docs/rag/STAGE_B.md`. Không gửi tin nhắn cho thành viên.
Commit gợi ý để người dùng tự review: `feat(rag): verify tool-sourced context`
(tools/broker/service/trust phụ thuộc nhau), `feat(agent): inject grounded knowledge`
(harness/responder/regression), `test(rag): record stage B evidence` (scripts/
docs/artifacts). Tách/review hunks A đã có trước, không stage cache/model/debug.log.

## 04/11/2026 — Tiếp A/B, chuẩn bị readiness C (chưa validation)

HEAD người dùng đã commit `5ceaf6ed0e616599b05f075007e00ff300180970`, nhánh
feat/rag-pipeline. Trước sửa chỉ có debug.log untracked, giữ nguyên. Đọc bàn giao
A/B, meeting4, hai AGENTS và code thực. Check DB chỉ đọc hoạt động PostgreSQL17.11/
vector0.8.7; cache E5 pin hợp lệ. Check exit1 vì provider chưa cấu hình/model-smoke
chưa chạy trong precheck, không phải DB hỏng. Không commit/push/đổi nhánh/reset,
không sửa BTC/labels/Memory/contracts/migrations, không chạy20 validation/60 QA/D.

**Code đã sửa, policy revision bound-claims/4:**

- Nhận diện độc lập commerce predicates giá/tồn kho; câu có cả hai cần catalog,
  inventory và quote. Bổ sung quan hệ có/còn/hết hàng. Đổi/trả phải có đối tượng
  hành động, không lấy từ “trả” trong “trả lời” làm intent trả hàng.
- Table witness theo một SKU literal duy nhất, đúng row/header/cell và ô có
  giá trị; catalog-attested SKU phải khớp witness để answerable về thông số chung.
  Wrong SKU/alias chưa xác minh/unknown attribute/row trùng/ô rỗng không nâng
  decision. Không ánh xạ QID/query→ID; giữ nguyên verified compiler projection.
- Broker sau tool ghi facts theo SKU, date, tool-call ID và response hash; khác
  SKU/trùng phản hồi/lỗi giữ missing claim. Sidecar chỉ lấy subject SKU từ public
  observation đã kiểm, không echo args không an toàn. `all_query_claims_proven=false`,
  decision không tự nâng; không xác nhận hành động/quyền lợi đơn hoặc answer LLM.
  Đây là protocol fact hẹp cho price/stock, chưa là semantic parser mọi câu hỏi.
- `C_READINESS.md`, `rag_c_readiness.py`: context protocol/rubric theo claim,
  kiểm đủ development IDs/error và ngưỡng gốc; không truy cập câu validation hoặc
  thực thi QA. Exit0 nghĩa thu report thành công, freeze_C vẫn false.

**Các lượt đo có lịch sử (chỉ40 dev mỗi mode, dùng runner R5 hiện có):**

1. Baseline `development-0c21e92fd6364ab3844fe0591860dc22.json`, exit0.
2. Trial `development-7f008fe365aa4d1eb937b75d8fac10a4.json`: rule tồn kho rộng
   làm Q05 mất evidence đổi size hết hàng; dense evidence R@5 giảm44,87→42,31%.
   Giữ trial, không chọn. Comparison `comparison-9f880a49b4314920872cc16102d0bd42.json`.
3. Trial `development-a282deb683eb4a288738429452a9220f.json`: khôi phục evidence
   nhưng từ “trả lời” làm Q36 chuyển clarification→abstain. Comparison
   `comparison-549f99d6dd1d4839bb85e363491e0a00.json`; giữ lỗi và sửa quan hệ chung.
4. Final `development-4f10bc22d9904869b8e4e99b7da498e9.json`, exit0. Comparison
   `comparison-cb90a24a7747470b83004562fe6dc977.json`: cùng source/input/request
   context, ranking giữ nguyên cả40 mỗi mode; evidence/decision/intent và
   required_tools khớp baseline. Không quảng cáo Recall tăng hoặc mọi lỗi A đã sửa.

Reports development ở artifacts/rag/r5-20261103; comparisons ở stage-a-20261104.
Final dense raw R@3/R@5 **73,08%/80,77%**, any-hit@5 **84,62%**, multi-hop75%;
evidence R@5 **44,87%**, full multi-hop evidence **0%**. BM25 raw R@5 **78,21%**,
evidence42,31%. Denominator retrieval39/multi-hop8, đủ40 requests/mode,0 errors.
Warm p95 BM25234ms/dense579ms; có regression chạy cùng máy, không kết luận speedup.
Runner có offline RRF replays đi kèm, không chọn/bật hybrid/fuzzy/reranker/ANN.

**Regression và demo cuối:**

- `scripts/rag_stage_b_verify.py`: **345 passed,0 skip/error/failure,269,11s,
  exit0**, reports/rag/r4/5d852c3140d74e489cc2c53665845d1c. DB UUID test có ownership.
  Có14 cases mới gồm paraphrase, đa ý, row/cell/unknown, sai SKU sau tool và
  evaluator missing/duplicate. Unit fake ranking/auth được ghi rõ, không là Recall.
  Lượt trước343 pass/1 fail tại reports/rag/r4/88cb6b0d6bb84c5a9fad8499945d5ba1:
  tokenizer fixture chạy trước R0 global sys.modules assertion; đưa test mới vào
  nhóm test_stage_continuation.py, không nới assertion hay đổi lazy-load runtime.
- `scripts/rag_stage_b_demo.py`, exit0, reused DB/E5/tools thật:
  stage-b-20261104/live-6dad882af7fe4d1591ccd7247f1121ad.json,20 lượt/2mode,
  3 negatives service (flag giả/replay/source hash giả). Đã đúng corpus nên không
  lặp reingest-required failure. Bản demo trung gian live-3caf82be... giữ lại.
  SKU verified về khóa trẻ em answerable với đúng row/header/value; SKU sai vẫn
  clarification. Đa ý price/stock yêu cầu cả hai tools, có bound facts thực nhưng
  không tự thành answerable. Câu “Xiaomi 4 Pro có hàng hiện tại chưa?” đã route
  stock/tool; friendly-name→SKU trong host demo chưa là mapping provenance tự động,
  post-tool vẫn incomplete khi không có literal SKU. Đây không phải agent/planner thật.
- `scripts/rag_continuation_review.py <live>`, exit0:
  review-cc27460bed0f4813a2405fbac590acbd.json, đối chiếu20 model_view/projections/
  source hashes và cùng result/observations hai mode. Codex review, không verdict
  answer độc lập. `tools-4b5b3a579b20492eb7eb8d1a91d8f523.json`:7 probe BTC thực,
  exit0; deadline transport khác unit slow-worker kiểm in-flight termination.
- `scripts/rag_dev_source_review.py <final-dev>`, exit0:
  continuation-20261104/source-review-3a0e15bc88ff48e098706c45cc9cc865.json,
  đủ40 query/result/model_view mỗi mode, evidence khớp source/projection compiler.
  Source revalidation không chứng minh mọi claim đủ/answer đúng; answers unreviewed.
- `scripts/rag_c_readiness.py <final-dev>`, exit0:
  continuation-20261104/readiness-91bd189d58714d4f855bddfe1207d8f0.json.
- `scripts/rag_stage_b_checks.py` với final live/tools/review/tests, exit0:
  stage-b-20261104/checks-abcb73d889404aea8978e124b9cbda20.json. Active dense
  `8898aea94a3f5ba4c607c136a02baf2d7eba0fa50f62f03a1e2875e3ce87eeb6`,97 vectors,
  config `3295711d7c1cd9b22d67370fb709c12c1c98d775ff402c147c2d0f7228274c19`.
  Manifest khớp code/input/space, snapshots cũ giữ lại; Memory, protected source
  bytes và0001..0005 không đổi. So vector trong collector là stored/stored,
  không gọi là fresh-process recompute. Không sửa HEAD trong artifact lịch sử.
- Ruff check/format22 file exit0, Pyright0 errors/warnings exit0; schema authoring
  check exit0 (không phải live pipeline); git diff --check exit0.

**Readiness quyết định:**

| Phạm vi | Kết quả mới | Đủ freeze C? |
|---|---|---|
| Retrieval | Live và tái lập được; ranking targets chưa đạt | Chưa |
| Service/context | Cơ chế row/cell và commerce có regression/demo; claim coverage/multi-hop còn thiếu | Chưa |
| Tool facts | Đúng SKU/date/source cho price/stock literal; không tự nâng decision | Protocol hẹp, chưa đủ mọi intent |
| Answer | Chưa có provider,0 generated answers; không dùng fake gọi live | Chưa |
| Agent | Auth channel/receipt/provider/Memory xuyên phiên thật chưa kiểm | Chưa |

Có thể tiếp tục chuẩn bị evaluator/rubric trên40 dev theo C_READINESS.md; **không
freeze/mở20 validation trong lượt này**. Gate A/R4/R5, Q57/Q43, general entity/claim
coverage, received_on và auth/provider vẫn mở. Không hạ targets/đổi expected để
đóng. Điểm sửa tiếp: source-backed friendly-name resolution và đầy đủ các claim/
hop; triển khai provider/channel authorizer khi có dependency thực. Không tự chạy D.

Commit gợi ý sau review: `fix(rag): bind commerce and table claims`,
`feat(agent): reconcile tool facts`, `test(rag): prepare evaluation readiness`.

## 04/11/2026 — Tiếp cải thiện evidence và catalog subjects

Giữ HEAD `5ceaf6ed0e616599b05f075007e00ff300180970`/feat/rag-pipeline và toàn bộ
working tree trước đó. Đọc lại AGENTS hai cấp, meeting4, kế hoạch/bàn giao, code
và40 dev; DB check chỉ đọc xác nhận endpoint/cache còn hoạt động. Không commit/
push/đổi nhánh/reset, không sửa corpus/BTC/labels/Memory/migrations, không chạy
20 validation/60 QA/C/D. Provider/auth/received_on chưa có nguồn mới.

**Thay đổi có cơ sở, policy bound-claims/5:**

- COD: tách claim số lần gọi/khoảng thời gian liên lạc khỏi claim giữ/hủy đơn.
  Query về không liên lạc được/hủy cần đủ các witness; không lấy một đoạn gần
  nghĩa làm đủ toàn câu. QT-01 và VC-05 được chọn từ nội dung/facets trong budget,
  không gán QID hoặc dùng relevant IDs runtime. General guidance khác xác nhận
  đơn thật hủy; rule thời hạn thanh toán/đổi trả không được nới.
- Broker reference: đọc catalog đầy đủ đã pin, suy alias từ full name/SKU/suffix
  bắt đầu ở brand có nguồn; exact unique maximal match, rồi catalog.search thật
  xác minh SKU. Không dựa20 items đầu để nói duy nhất. Giữ model/version và phần
  query ngoài tên (phủ định/số/điều kiện), lưu original_query_hash và snapshot hash.
  Request canonical được attested cùng response hash/linkage chuẩn.
- Chặn tên gần giống, brand thiếu model, nhiều entity, qualifier version/model
  chưa khớp; loại sản phẩm xung đột (màng lọc cho máy) không gán thành máy. Heads
  lấy từ catalog, không danh sách query/QID. Không fuzzy/đoán viết tắt; Xiaomi
  4 Pro chưa tự được coi là Xiaomi Smart4Pro. Production backend chưa được phép
  mặc định dùng snapshot reference; catalog SKU vẫn không chứng minh order line.
- Chi tiết boundary và giới hạn: `docs/rag/CATALOG_RESOLUTION.md`.

**Kết quả đo thực:**

- Baseline giữ report40dev trước đúng bytes policy4:
  `development-4f10bc22d9904869b8e4e99b7da498e9.json`. Candidate mới chạy
  `scripts/rag_r5_development.py`, exit0:
  `artifacts/rag/r5-20261103/development-966bcd302c624921b97faa7d984dbe18.json`.
  Cùng40dev/mode,0 operational errors, không dùng expected làm context.
- `comparison-61968e4fbbea4a91bfd3e85591bd4a82.json`: source/input/request khớp,
  raw ranking không đổi. Dense evidence fraction Recall@5 **44,87→46,15%**;
  BM25 **42,31→43,59%**. Evidence full multi-hop **0/8→1/8** ở cả hai. Ca đổi
  evidence là Q35, từ QT-01 sang QT-01+VC-05; đây là ID trong evaluator/report,
  không có branch theo QID trong service. Decision guidance không đổi.
- Dense raw R@3/R@5 vẫn **73,08%/80,77%**, any-hit@5 **84,62%**, raw full multi-hop
  **75%**; không đạt target retrieval. Denominator retrieval39/multi-hop8, đủ40.
  Warm p95 dense282ms/BM25125ms ở run này; không kết luận speedup do policy vì
  tải máy/run trước khác. Không chọn/bật hybrid/fuzzy/reranker/ANN.
- Catalog normalization chỉ chạy broker; không trộn context vào benchmark standalone
  để tăng điểm. Demo mapping có bằng chứng riêng, không tính thành Recall QA.

**Verification / artifacts:**

- Unit mới23 cases rồi thêm guard phụ kiện thành24 cases, fake ranking/auth ghi
  rõ; fixture COD phải đưa cả hai source vào candidate budget để kiểm policy,
  không giả rằng alphabetical fake ranking tìm đúng. Lượt unit đầu21 pass/1 fail
  vì VC-05 ngoài budget fake; không đổi runtime/expected labels để né failure.
- Regression cuối `scripts/rag_stage_b_verify.py`: **355 passed,0 skipped/error/
  failure,103,72s,exit0**, reports/rag/r4/1fe653e49fba4cb990015d33959fcc59.
  Lượt354 pass trước guard phụ kiện ở70d2bcbc966e4f028c976d3c9231ee29 giữ nguyên.
  Dùng DB UUID test có ownership; không mutation DB Memory thật.
- `scripts/rag_catalog_demo.py`, exit0:
  improvement-20261104/catalog-live-98e9f5b3297648ee9a94eec3a924323c.json,
  5 query ngoài QA, DB/E5 và tool reference thật, không provider/mutation.
  AirPureY→SKU qua nguồn: đúng table row/cell, commerce facts bound theo SKU/date;
  tên sai/nhiều entity/version thừa không tự verified/answerable. Memory/source
  bytes không đổi. Demo trước a7d4b447... giữ lại cùng fingerprint cũ.
- `scripts/rag_stage_b_demo.py`, exit0: live-3385ca758aee4019901b82bdac76c674.json,
  20 cases/2mode +3 lỗi service thật. Không có LLM answer, Memory=None trong live
  harness; authorization mock fixture, không production auth. Tool probes7ca thực
  tools-39714741831245b0a5b7e084b4701212.json exit0; deadline có kill/quarantine.
- `scripts/rag_continuation_review.py <live>`, exit0:
  review-72e03006b2e945959acbd599635c9158.json kiểm source/model_view của20ca.
  Source revalidation đủ40dev/mode tại continuation-20261104/
  source-review-93e01d8b5c1e42e7ae383655a730a09c.json. Codex/source checks,
  không phải human answer verdict độc lập;0 generated answers.
- `scripts/rag_c_readiness.py <dev>`, exit0 thu report:
  readiness-90341f3246554b7b8377db80f3093d85.json, freeze_C=false.
- `scripts/rag_stage_b_checks.py` với final artifacts/tests, exit0:
  checks-bc58c5efa2e7414c8c77f50311631db6.json. Active dense
  `bbd33e1d815b917bf1525f9856a4d04b2b61cd640ba98a5cd187dc1b9cd5c48b`,97 vectors,
  config `d128ebd2124fda906bc559a96df0f834c28f065762da1cb9a0631d9dfebe5779`.
  Code/manifest/input/space khớp; reingest có chủ đích, snapshots cũ còn nguyên;
  Memory/protected source/0001..0005 không đổi. Stored/stored comparison không
  được gọi fresh-process recompute. Artifact HEAD lịch sử không bị sửa.
- Ruff check/format20 file exit0, Pyright0errors/warnings, schema authoring check
  exit0; không có thay đổi tracked ở corpus/catalog/rag QA/migrations/Memory/
  contracts/schemas/BTC. Chỉ số test không dùng làm bằng chứng answer đúng.

**Readiness:** có cải thiện evidence đo được và reference catalog mapping chạy
thật. Retrieval vẫn dưới mục tiêu, evidence multi-hop mới1/8; mapping tên viết tắt,
generic entity/claim coverage và các ca A chưa đủ nguồn còn mở. Chưa freeze C,
chưa mở20 validation. Source/receipt/auth/provider/answer/agent gates vẫn mở;
Q57/Q43 không bị sửa nhãn/chốt tranh chấp. Không dùng fixture hoặc vài tool success
để gọi toàn RAG hoàn chỉnh. Tiếp theo cần phân tích các hop thiếu còn lại và
scope/entity của recommendation; chuẩn bị evaluator có thể tiếp tục trên40dev.

Commit gợi ý sau review: `fix(rag): retain COD contact evidence`,
`feat(agent): resolve catalog subjects`, `test(rag): verify catalog provenance`.

## 07/11/2026 — Tiếp A/B: conditional guidance và cùng hàng nguồn

**Phạm vi:** hoàn thiện phần RAG của Minh Anh; không chạy C/D/20validation/60QA.
HEAD `d35ebb50bc5191296b37b071ce65b3306db88d98`, feat/rag-pipeline, không commit/
push/đổi nhánh. Trước sửa chỉ debug.log untracked, giữ nguyên. Đọc hai AGENTS,
meeting4, continuation A–D, PLAN/CONVENTIONS/PROGRESS, bàn giao A/B, BTC Q&A,
contracts/compiler/retrieval/service/policy và artifact/code thực; không giả DB
còn hoạt động từ lịch sử. Xem [DEVELOPMENT_GUIDANCE.md](DEVELOPMENT_GUIDANCE.md).

**Môi trường:** DB ban đầu không chạy. Docker Desktop crash vì socket tạm
`dockerInference` không truy cập được; giữ nguyên thư mục runtime cũ bằng đổi tên,
khởi động lại Docker và đúng container `telesale-mem001-postgres-1`. Không reset,
không xóa volume/WSL/Memory. Sandbox chặn pipe/TCP nên các kiểm DB/live dùng quyền
ngoài sandbox đã được auto-review cho phép. Precheck mới xác nhận PostgreSQL17.11,
vector0.8.7 và97vectors/corpus cũ. Cache pin hợp lệ, dùng offline, không tải lại.

**Code:** policy `bound-claims/6`; giữ knowledge/1.0, bốn decisions và tools chuẩn.

- Early tool decisions có thể giữ public conditional guidance (callback/calendar,
  hết hàng, combo, CADR+giá), sau đủ kiểm source/version/disclosure. Decision/tool
  không tự nâng; `evidence_complete=false`, `all_query_claims_proven=false`, warnings
  nói rõ phần thiếu. Không áp dụng chương trình tương lai/forecast thành tồn kho.
- Table recommendations kiểm các điều kiện trên cùng SKU/header/cell. RO/UF,
  điện/nguồn nước không ghép thuộc tính giữa hai sản phẩm. Range/số/đơn vị lạ,
  negation chưa hiểu, unknown attribute fail closed. Room row chỉ chứng minh
  capacity constraint; pet/CADR/price join chưa đầy đủ, không kết luận chọn máy.
- BM25 giữ original parent ranking; service có thể bổ sung child cùng parent từ
  verified compiler manifest, tổng examined không quá60. Đây là evidence selection,
  không rank fusion/score giả hoặc retriever mới. Không thêm stop words/QID rules.
- Development runner ghi evidence_role, guidance/complete và row witnesses riêng;
  demo mới scripts/rag_guidance_demo.py. Không sửa src/agent, src/tools, Memory,
  BTC, labels, catalog, protected source, migrations, contracts hoặc generated schema.

**Development và review:**

- Baseline mới `artifacts/rag/r5-20261103/development-ff9294216bd34289ad3415ce3be5a43b.json`,
  exit0: đúng40dev/mode,0errors; khớp ranking/evidence lịch sử policy5.
- Trial đầu `development-61682f348d654b199421a1a9ca01476f.json`, exit0: phát hiện
  BM25 Q30 mất capacity row vì audit chỉ giữ một child/parent. Giữ artifact và
  comparison-f22b966ffcfb462a80e00892f879f6aa.json; không chọn trial này.
- Final `development-fec54e08ed4a40319d835dd4662d0fef.json`, exit0; comparison
  `artifacts/rag/stage-a-20261104/comparison-6adbbb8020ee4791bfc2f60aab99602d.json`.
  Source/input/request context khớp; ranking từng parent giữ nguyên. Dense raw
  R@3/5 **73,08/80,77%**, BTC any-hit@5 **84,62%**, raw full multi-hop **75%**.
  Evidence fraction R@5 **46,15→56,41%**, BM25 **43,59→53,85%**; full evidence
  multi-hop **1/8→4/8** cả hai. Mẫu số39labelled/8multi-hop, thực thi40/mode,0errors.
  Warm p95 BM25390ms/dense672ms; cold và RSS thực trong report. Không kết luận
  speedup vì tải máy khác. Không dùng số source hits làm verdict đủ claim/answer.
- Review đủ40query/result/model_view mỗi mode:
  `artifacts/rag/improvement-20261107/development-review.json`; phân loại ranking,
  policy, conditional/partial coverage, entity, version/disclosure, provenance và
  tranh chấp riêng. Source-projection revalidation:
  `artifacts/rag/continuation-20261104/source-review-518dcdfc77044fdb971f5d1edbafdeb1.json`.
  Reviewer Codex, không human/answer verdict độc lập;0generated answers.
- Readiness collector exit0:
  `readiness-25a49a0352944679982f5b446f8c036e.json`, freeze_C=false.

**Verification thực:**

- `scripts/rag_stage_b_verify.py`: **377passed,0skip/error/failure,193,55s,exit0**,
  reports/rag/r4/645b049d42724e77b16aeb0055337320. Tests dùng UUID-owned DB, cleanup
  chỉ DB test. Unit policy dùng fake ranking ghi rõ; new suite22 cases có malformed/
  cross-row/negation/units/unknown/disclosure và child expansion. Regression cũ
  tiếp tục kiểm source/hash/projection/dates/context/PII/injection/deadline.
- Unit trong quá trình sửa:96pass/1fail do fake ranking chưa cung cấp capacity row;
  giữ assertion outcome, đưa source row vào fixture. reports/rag/guidance-unit-1.xml:
 21pass/1fail vì paraphrase combo chưa nhận diện quà; sửa quan hệ chung, không nhãn.
  Lượt sau22pass (guidance-unit-2.xml), rồi suite377pass trên final build.
- `scripts/rag_guidance_demo.py`, exit0:13ca DB/E5 thật, source/model_view kiểm lại,
  improvement-20261107/guidance-live-efefb4152ccb48e6bc74021cb466187e.json. Có case
  cải thiện và unknown/contradiction/future promo/injection còn chặn. Không provider.
- `scripts/rag_stage_b_demo.py`, exit0:20lượt/2mode và3negative service/context,
  stage-b-20261104/live-87b1502af10f43abb64a718eff5cadf5.json; no LLM, Memory=None
  ở live harness, auth fixture mô phỏng. `rag_stage_b_tools_demo.py`, exit0:
  tools-724c94c19840432d91dedc8039223fab.json,7probe backend reference gồm error/
  expired promo/past forecast/timeout. Không mutation dữ liệu người dùng.
- `rag_continuation_review.py`, exit0: review-2495484220cd417389f238498c167a27.json,
  đủ20source/result, hai mode cùng output. `rag_stage_b_checks.py`, exit0:
  checks-602e9801e83f4769ad1d113e9226da0e.json, technical_checks_passed=true.
- Ruff check/format7files, Pyright0errors/warnings, contract/schema authoring check,
  git diff --check đều exit0. Schema examples không phải live agent pipeline.

**Version/invariants:** config `8478132b7edd8f2fbb846584e88d26188f5bf8b5059a4b94238a604cdf950ee1`;
active dense `6ebc3b5c8681fad2858ecebce4aae03e8d9404512e3ce944ef31c41a5877476b`.
Model/revision/space/lock giữ nguyên. Reingest có chủ đích theo manifest,97vectors;
không reuse version chỉ vì cùng model. `improvement-20261107/final-state.json`
đối chiếu precheck đầu lượt: Memory/protected bytes/migrations0001..0005 không
đổi, snapshot policy5 còn nguyên, embedding input set khớp. Collector vector là
stored/stored, không gọi là fresh-process recompute. Artifact lịch sử không sửa.

**Readiness:** service chạy độc lập và evidence coverage tốt hơn; **chưa freeze C**.
Raw ranking dưới targets80/90/80; full evidence multi-hop mới4/8, conditional
context không chứng minh recommendation/answer. Còn việc của RAG: ranking trial
có giả thuyết, claim/entity binding, alias có nguồn, promotion/date và numeric/
basket semantics. Q57/Q43 giữ tranh chấp. Phụ thuộc team/backend: provider/model,
received_on và channel authorization thật; agent/Memory xuyên phiên/answer grading.
Không gọi tất cả thiếu sót là việc của Phụng/Vinh, không bịa dữ kiện để đóng gate.
Chỉ chuẩn bị evaluator/context protocol trên40dev; không validation/R6–R8.

Commit gợi ý (chưa thực hiện): `fix(rag): retain conditional guidance before tool resolution`
(code/config/regression), `test(rag): verify guidance on live development runs`
(scripts/evidence), `docs(rag): clarify readiness and remaining integration work`.
Không stage debug.log, reports thô, cache/model hoặc secrets.

## Tiếp tục A/B — promotion/commerce và live RRF, 07/11/2026

Theo yêu cầu nghiên cứu và tự làm phần còn cải thiện được, chưa chạy C/D. Chi tiết
thiết kế, dependency và lệnh tái lập: [DEVELOPMENT_COMMERCE.md](DEVELOPMENT_COMMERCE.md).
Đây là kết quả mới nhất; mọi artifact/run trước được giữ nguyên. HEAD vẫn
`d35ebb50bc5191296b37b071ce65b3306db88d98`, branch `feat/rag-pipeline`; không commit/push.
Git/DB kiểm chỉ đọc trước sửa: PostgreSQL17.11/pgvector0.8.7 khỏe, cache pin hợp lệ,
không tải model. `check` exit1 do provider unconfigured/model smoke chưa chạy, không
do DB. Precheck mới `policy-commerce-20261107/precheck-d04dc3aea96141f8be58382e3cc675ca.json`.

**Triển khai:** policy bound-claims/7; reviewed promotion guidance kiểm active window
và hash auxiliary catalog trong manifest. Chặn future/expired examples, raw nội bộ,
PII/injection; generic rules không xác nhận eligibility. COD amount phải thuộc
predicate chấp nhận/loại trừ COD; QT-01 giữ liên kết VC-03/CL-03, tool theo claim
không theo source đứng đầu. Quote receipts bound request/date/SKU/qty/basket và
backend; broker hỗ trợ1–2SKU khác nhau qty1, không suy tên/giá/đơn hoặc chốt checkout.
Applied promos chỉ xuất sau kiểm nguồn/ngày, không xuất giá sàn/expired/ineligible.
Không đổi knowledge1.0, schema, business formulas, BTC/labels/dataset hoặc Memory.

RRF mode tường minh dùng lại DenseRetriever/BM25Snapshot, k30/lexical0,5 theo giả
thuyết từ replay trước: bổ sung các ranking misses. Giữ nguyên component audits,
không cộng scores khác thang/không fallback; mỗi config có corpus riêng. Default
vẫn dense20/60/deadline45000. Không bật fuzzy/reranker/ANN; RAM available khoảng
0,76GB lúc precheck, không tải reranker lớn. Đây không phải R6 hoặc pipeline mới.

**Development:** baseline `development-d36d3a1ae4d646139eea6c89f9f4c7cf.json` exit0.
Trial đầu `development-a3105368dbb14835b5e74bea9d5b735f.json` giữ nguyên: hybrid
Q41 chọn QT-01 (có trần COD nhưng thiếu history/tool theo cách chọn trước), làm
decision phụ thuộc rank. Sửa cơ chế chung và regression, không sửa expected/QID.
Final `development-2a80d6794202480e89b4479ff97fbe26.json` exit0:40dev mỗi mode,
0errors; không validation. Comparison `comparison-d6a445057def40fab4ed9318a48c2c64.json`
chứng minh BM25/dense ranking và source/input/request context không đổi sau policy.

- Dense raw R@3/5=73,08/80,77%, BTC any-hit@5=84,62%, raw full multi-hop75%.
- RRF raw75,64/87,18%, BTC any-hit92,31%, multi-hop75%; **best measured, chưa đạt**.
- Evidence Recall@5 dense56,41→64,10%, BM2553,85→64,10%; full evidence4/8→5/8;
  hybrid cuối64,10%. Evidence/conditional context không phải answer correctness.
- Cả ba cuối13answerable/20clarification/6abstain/1handoff. Warm p95 BM25172ms,
  dense360ms, RRF422ms; cold5500/6906/7000ms. RSS peak evaluator+children
  1,56/2,03/2,00GB. Không coi retrieval latency là TTFT/agent total.
- Source review `continuation-20261104/source-review-e1d53b0527894c00abfe8ac44dac91ec.json`;
  review40case/mode với120rows ở
  `policy-commerce-20261107/development-review-3d8b16b479594eda8c004ca7bfc6e691.json`.
  Reviewer Codex, không human/answer grading độc lập. Ranking demo trích row live
  `ranking-demo-c4b36061a1f64675b840801c026da0b6.json`, không gọi replay là run mới.

**Verification:** final regression **418pass,0skip/error/failure,127,27s,exit0**,
`reports/rag/r4/99192089aaf74c7f887b3e06ea4365b8/`. Unit fake ranking/service/auth
được ghi rõ; DB UUID riêng do runner sở hữu. Lượt trước416pass/1fail ở test R0
do torch đã được test corpus trước đó import; sửa test chặn model import trong
diagnostic call, không phụ thuộc thứ tự module. Report lỗi cũ
`reports/rag/r4/4abbc13dc0084bb4851fce0f28536de5/` giữ nguyên. Unit draft có lỗi
source đổi lúc chạy và parent basetemp chưa tồn tại, giữ log; final không lỗi này.
Ruff check/format scoped, Pyright0errors/warnings, schema generator `--check` và
git diff --check đạt. Schema gọi bằng `python -m scripts.generate_schemas --check`;
lần gọi file trực tiếp thiếu import path đã fail, không coi đó là schema pass.

Demo `policy-commerce-20261107/live-8b3067792a444335908717a60d1c7be0.json`, exit0:
10paraphrase DB/E5,2giỏ quote reference và4failure probes gồm disabled tool,
service hard timeout, corpus/config mismatch, reference worker timeout. Không
provider/answer LLM/agent acceptance; không mutation đơn người dùng. Q57 actual
10.135.000 vs documented expected10.435.000, **dispute vẫn mở**; Q43 receipt vẫn
thiếu. Không tự tạo dữ liệu để đóng gate. Dry-run-final.json chạy với DSN cố ý
không kết nối được vẫn exit0, không DB/model-forward mutation.

Stage B recheck exit0: `live-b23cc448a85143dcbd8abe88b8ebdc4f.json`20lượt/2mode,
3negative context; `tools-aef6b79b9a424e748ea845e5e22b0689.json`7probe;
`review-dc815de0ebc04bd7a0dddb583362166c.json`20source/model_view checks;
`checks-304251e256db4c76a2fea2066e837949.json`technical_checks_passed=true.
Memory=None/auth fixtures/reference backend, chưa full agent/Memory xuyên phiên.

Final state `policy-commerce-20261107/checks-8a9e3f4ab4124d198fa50d6d2c146b26.json`
exit0: protected bytes/Memory/migration checksums0001..0005 không đổi; snapshot
cũ giữ,97vectors, source/config manifest/input set khớp, default dense restored.
Config `1e11cee4c035f9907c6e54308432c9ce59d376b07a23f7660253697ee332d9ee`, corpus
`03a524ee50b885969823e2825a383c7bba6970674ca8124f89c16bfeef46dab0`. Không gọi
collector stored data là fresh-process recompute. Không sửa artifact theo HEAD.

**Readiness:** R4/R5 quality vẫn in_progress. Retrieval chưa đạt80/90/80; còn
claim/entity/multi-hop, alias có nguồn, personalized eligibility và basket semantics.
Readiness `readiness-66f5fb50a46f420cbc5b4186a5012ab1.json`: freeze_C=false.
Không cần người dùng thu thập thêm corpus để tiếp tục phần RAG độc lập. Dependencies
thật: received_on từ backend, channel authorization, provider/model Phụng, output
NLP có provenance Vinh và xác nhận semantics Q57. Không gán tất cả lỗi cho team.
Chỉ freeze phạm vi C khi build/context/rubric ổn định, lỗi an toàn đã biết đã sửa,
config được chọn có căn cứ; provider thiếu thì answer/agent gate vẫn pending.

Commit đề xuất, chưa thực hiện: `fix(rag): bind promotion guidance to catalog dates`,
`feat(rag): link unit quotes to explicit basket context`,
`feat(rag): measure opt-in reciprocal rank fusion`,
`test(rag): record commerce and development evidence`,
`docs(rag): document dependencies and freeze readiness`. Không stage debug.log,
reports thô, model/cache hoặc secrets; không gom các chặng trước vào một commit.

## Tiếp tục A/B — product context và kiểm chứng bản cuối, 07/11/2026

**Bản mới nhất:** [DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md).
Không commit/push/đổi nhánh, không validation/C/D. HEAD vẫn
`d35ebb50bc5191296b37b071ce65b3306db88d98`, nhánh `feat/rag-pipeline`; giữ thay đổi
có sẵn. Git/DB đọc trước sửa: PostgreSQL17.11/pgvector0.8.7 hoạt động, cache/lock
E5 hợp lệ. Sandbox chặn TCP local; kiểm ngoài sandbox chỉ đọc xác nhận DB.

Đã thu kết quả dang dở trước đó:424pass,0skip/fail/error ở
`reports/rag/r4/454127701ee74179a7ca06745cd3fa4f`; commerce live
`policy-commerce-20261107/live-4231bca61f964b2e8d41fbd3e65f7467.json` exit0.
Đó là build trước, không dùng để nghiệm thu build8.

**Code:** bound-claims/8; chia sẻ resolver `subjects.py`, compiler pin products
hash. Nối SKU/category với nguồn/parent có review, anchors cho bảng size không có
SKU. Kiểm scope thông số bằng đúng hàng/cột; không mượn ô của sản phẩm khác. Chỉ
thêm conditional context, không promote decision/tool; chương trình trong ví dụ
phải active. Budget20/60 không đổi, trace đếm ID duy nhất; ngừng quét thêm khi đủ
facets. Một child không chứng minh mọi hàng cùng parent đã có: báo partial.

**Version:** precheck `product-context-20261107/precheck-cf0af2c27c3143609ffc8b5038df8058.json`
đối chiếu baseline code RAG bằng bytes. Default config
`6f2f126d76e3da9dae1b9c089dd7f182aa8664b7d4f0dc16d5a073eebe24c554`, corpus
`5081d1cfa236cabcc92335f16365ebbc063728dd0f6757b196852d8b41340730`.
97vectors/input hashes không đổi; đây không phải fresh recompute. Thêm auxiliary
`catalog/products.json` có chủ đích, Markdown/BTC giữ nguyên. Mỗi full config có
corpus riêng, snapshots cũ còn, cuối restore dense qua pipeline hiện có.

**40dev, exit0:** `r5-20261103/development-4034d96e8ec14e2b8109a3f7f958edc5.json`.
Comparison `stage-a-20261104/comparison-91c8956465a2408eab5399f6f747c803.json`:
cùng query/context/Markdown/embedding inputs, ranking từng parent không đổi ở cả
3modes. Auxiliary source bổ sung được ghi riêng, không nói manifest giống nhau.

| Metric | BM25 | Dense mặc định | RRF trial |
|---|---:|---:|---:|
| Raw fraction R@3 |71,79%|73,08%|75,64%|
| Raw fraction R@5 |78,21%|80,77%|87,18%|
| BTC any-hit@5 |84,62%|84,62%|92,31%|
| Raw full multi-hop@5 |62,50%|75,00%|75,00%|
| Evidence fraction R@5 |67,95%|67,95%|67,95%|
| Evidence full multi-hop |6/8|6/8|6/8|
| Warm service p95 |172ms|359ms|359ms|
| Cold first service call |5610ms|8078ms|8438ms|

Mẫu số39retrieval/8multi-hop, không bỏ missing/error;0operational errors ở40case
mỗi mode. Evidence64,10→67,95%, full5/8→6/8 nhờ nguồn sản phẩm Q31/Q58. Không
thay labels, không QID runtime. Decisions vẫn13answerable/20clarification/6abstain/
1handoff, không là verdict13answers đúng. RSS peak evaluator+children khoảng
1,57/2,03/2,04GB; không dùng retrieval latency thay TTFT/total agent.

Source revalidation120rows:
`continuation-20261104/source-review-e839c67232d646a089a107d2e8ab36de.json`;
review40query/mode từ nguồn và result/model_view:
`product-context-20261107/development-review-51aee2f6b1244987bb89b2a0c7eb710a.json`.
Reviewer Codex; kế thừa note khi output bằng nhau và kiểm source lại, review mới
ca đổi. Không human độc lập/answer grading hoặc mặc định citation là claim đúng.

**Regression cuối:** `scripts/rag_stage_b_verify.py` exit0,
**446pass,0skip/error/failure,134,19s**,
`reports/rag/r4/f7cc624a3067490298d24bc681d58b03/`; UUID DB sở hữu riêng.
Unit fake ranking/service/auth ghi rõ; live không fake embedder/provider. Scoped
Ruff check, Pyright0errors/warnings, schema generator `--check` đạt. Đính chính:
format check cuối build8 còn lỗi indent regex ở `subjects.py`; exit0 của lệnh
shell tổng hợp không chứng minh bước format đạt. Đã sửa trong lượt build9 dưới
đây; bằng chứng build8 vẫn giữ nguyên, không đổi artifact lịch sử.
`product-context-20261107/dry-run-02.json` exit0 với DSN cố ý không kết nối được;
không DB/model-forward. Không dùng các lượt unit draft có lỗi làm bằng chứng.

**Demo cuối, đều exit0:**

- `product-context-20261107/live-9e6a9207d55a4498b045c8c9e99644df.json`:
  12paraphrase DB/E5, ngày trước/sau chương trình, tên mơ hồ, sai ô bảng,
  unknown/internal/injection; request→result→model_view/source/audit thật.
  Giỏ AP-X+AP-MINI qua reference tools ra tổng quote5.985.000đ; chưa checkout,
  chưa đủ mọi claim, không có LLM answer.
- `policy-commerce-20261107/live-55a4d876b650462381e7d7b9d7ba9318.json`:
  10paraphrase,2giỏ reference,4failure probes. Service deadline1ms trả error sau
  23,31ms kể cả cleanup; reference worker10,46ms, worker bị dừng. Corpus/config
  mismatch là operational error; missing tool không tạo tổng. Q57 vẫn
  10.135.000 vs expected10.435.000; không sửa mock/nhãn để chốt dispute.
- `stage-b-20261104/live-7cf46820f5594754805e01a364d65ec6.json`:20lượt full/baseline,
  3negative context; `tools-9f023b1f9f58453ba7bd7e23d6d75c23.json`:7tool probes;
  `review-e940e0dcc3f644ef9ef32d9cd0076526.json`:20source/model-view checks;
  `checks-c1f9835bd2314ca192d6ec73e6bdf645.json`:technical_checks_passed=true.
  Memory=None/auth fixture/reference backend, không nghiệm thu Memory/agent thật.

Collector cuối `policy-commerce-20261107/checks-ab2e626e187f4b949aec46a9cd69b70c.json`
exit0: live/current corpus/config khớp, protected bytes/Memory không đổi,
migrations0001..0005 giữ checksum, snapshots cũ còn, default dense restored.
Collector thêm kiểm artifact cùng build, không lấy demo cũ đóng gate code mới.
Giữ artifacts trung gian: `development-b197389c2bf743829dcb008dc4ced2b6.json` và
`product-context-20261107/live-719e35700d0f4200b47fc746498039e0.json` làm lộ cờ
partial chưa phản ánh hàng bảng thiếu; đã sửa và có regression/live cuối.

**Readiness:** retrieval chưa đạt80/90/80; service có guardrails/context mới được
kiểm nhưng tổng claim/entity coverage còn mở. Reference context/tools có bằng
chứng kỹ thuật; received_on/authorization/provider production chưa có nguồn.
Answer/agent chưa nghiệm thu. Readiness
`continuation-20261104/readiness-0718aaca58c04cc3b419526a6539ea2c.json` giữ
**freeze_C=false**, không chạy20validation/60QA. Q27/Q57 multi-entity và alias
mơ hồ vẫn là phần RAG cần nghiên cứu, không đổ hết cho Phụng/Vinh. Q43/Q57 giữ
dispute; không yêu cầu người dùng tạo dữ kiện/nhãn giả để đóng gate.

Commit gợi ý, chưa thực hiện: `fix(rag): bind product context to reviewed sources`,
`test(rag): verify product context and operational boundaries`,
`docs(rag): record development results and freeze readiness`.
Các phần promotion/commerce/RRF trước vẫn tách theo giai đoạn; không stage toàn bộ
working tree, reports/cache/secrets hoặc debug.log.

## Tiếp nối A/B — scope tên và budget nguồn sản phẩm, 07/11/2026

**Đã hoàn tất vòng sửa và kiểm chứng build9; chưa freeze C.** Không commit/push,
đổi nhánh, chạy validation/C/D hoặc sửa BTC/labels/Memory. HEAD vẫn
`d35ebb50bc5191296b37b071ce65b3306db88d98`, `feat/rag-pipeline`.
Precheck chỉ đọc `product-context-20261107/precheck-b5852c6faf90441e8dcd89cdd99a0bc2.json`
xác nhận DB17.11/vector0.8.7,97vectors, code/source khớp build8. Check sandbox
không kết nối được; check local ngoài sandbox xác minh DB. CLI check exit1 vì
model smoke chưa gọi/provider unconfigured, không coi exit1 đó là DB hỏng.

**Sửa code có cơ sở:**

- Resolver `subjects.py` xét mọi span, chỉ loại alias ngắn khi tên dài bao phủ
  cùng vị trí. Phạm vi loại sản phẩm dừng ở dấu phân cách/liên từ phối hợp;
  sản phẩm trước không loại nhầm sản phẩm khác ở vế sau. Không thêm từ bỏ qua
  theo query/QID, không tự chọn máy khi tên còn mơ hồ với phụ kiện.
- Demo draft chỉ ra optional offers lấy hết budget trước nguồn của áo trong
  câu hỏi máy+áo. Service giữ guidance bắt buộc, bổ sung nguồn chủ thể đã nêu
  trước offers. Không đổi top_k hoặc candidate budget20/60; ranking/required_tools,
  source/date/disclosure và `all_query_claims_proven=false` giữ nguyên.
- Đã sửa lỗi format build8 và đính chính ghi nhận format ở mục trước.
  `config.py`/TOML pin `bound-claims/9`; `knowledge/1.0`/schemas không đổi.
  Tests/demo bổ sung mixed types, alias ở nhiều vị trí, tên mơ hồ, phụ kiện,
  unknown qualifier. Không dùng fixtures để chứng minh chất lượng live.

**Version:** config
`66437775ac822ca4918e6b3fe5924d7a1ff7531a78dc5960b140840336efecea`, active dense
`4701275e26a84d881e4e5656d968e81e87f39322fdf85e254586be8370a57ad2`.
97vectors; model/revision/space/lock giữ nguyên, cache offline hợp lệ; input hash
không đổi, không tuyên bố fresh recompute. Mỗi full config có corpus riêng;
ingest giữ build8 và draft9, restore dense bằng repository/compiler hiện có.
`ingest-build9-02.json` và `dry-run-build9-02.json` ở product-context-20261107:
exit0; dry-run dùng DSN cố ý không kết nối, không ghi DB/model-forward.

**40dev/mode:** `r5-20261103/development-ef6b17a6d39148e1b1a49824a84df8e4.json`
exit0;0operational errors. Comparison
`stage-a-20261104/comparison-66000235c21c4cb5af6b6a0862910906.json` xác nhận cùng
request/context/source/auxiliary/input hashes, raw ranking và decisions giữ nguyên.

| Metric | BM25 | Dense default | RRF trial |
|---|---:|---:|---:|
| Raw fraction R@3 |71,79%|73,08%|75,64%|
| Raw fraction R@5 |78,21%|80,77%|87,18%|
| BTC any-hit@5 |84,62%|84,62%|92,31%|
| Raw full multi-hop@5 |62,50%|75%|75%|
| Evidence fraction R@5 |67,95%|67,95%|67,95%|
| Evidence full multi-hop |6/8|6/8|6/8|
| Warm service p95 |172ms|312ms|360ms|
| Cold first call |5672ms|7609ms|7890ms|

Mẫu số39retrieval/8multi-hop. Peak RSS evaluator+children1,57/2,01/2,08GB.
Decisions13answerable/20clarification/6abstain/1handoff không là answer correctness.
Toàn bộ120model_view bằng build8; source roundtrip mới:
`continuation-20261104/source-review-ccf229ad9d5847619eb683cf3ccf087c.json`.
Review kế thừa có kiểm equality/hash:
`product-context-20261107/development-review-bd8f651677c64b0ba0983208fa929911.json`.
Đây là Codex review với source revalidation, không review answer độc lập.
**Không tăng điểm40dev**; cải thiện mới được chứng minh ngoài QA.

**Live và lỗi thực, đều exit0 ở lượt cuối:**

- Product `live-105ec3bef7fd448aad7ff777aff76677.json`:17paraphrase DB/E5,
  request→result→model_view/source thật và giỏ reference. Mixed máy+áo nay có
  SP-AIR-01 và SP-JK-01; vẫn cần pricing.get_quote, chưa xác nhận giá/đơn.
  Comparison `comparison-07c95bb24609415593ad92742f1342f3.json` xác nhận cùng
  request/ranking/decision/tools so draft thất bại
  `live-a294fc6e363345969c321490ee60e1aa.json`; không xóa artifact đó.
- Commerce `policy-commerce-20261107/live-e529060df53b4c7eb4db948bbde49632.json`:
  10paraphrase,2giỏ reference,4failure probes. Service deadline1ms trả lỗi sau
  24,45ms quan sát gồm overhead/cleanup; worker tool20,51ms. Workers bị dừng,
  không chờ hoàn tất tác vụ dài. Corpus/config mismatch và missing quote giữ
  operational error/incomplete, không tính refusal đúng. Q57 vẫn tranh chấp.
- B `stage-b-20261104/live-7b53d213d29945faa3c2aa0ef5259711.json`:20lượt paired,
  3context negatives; `tools-b3178bb71ad947dd91cfd54b87f7db08.json`:7tool probes;
  `review-ed8c0caac50941b09a6b355c5be00da5.json`:20source checks. Reference backend,
  auth fixture, Memory=None; không phải provider/agent/Memory acceptance thật.

**Regression cuối:** `scripts/rag_stage_b_verify.py` exit0,457passed,
0skip/failure/error,139,696s; `reports/rag/r4/d42c503c71b846a79852c76e94890601`.
Unit fake ranking/auth/provider được ghi rõ; DB regression dùng UUID-owned DBs.
Scoped Ruff check/format, Pyright0errors/warnings, schemas `--check` đạt thật.
Draft unit33ca ban đầu có5failure do fixture ngày mặc định tháng11 hết chương
trình; sửa setup về ngày của live probe15/10, giữ assertion nguồn bắt buộc,
33/33 đạt rồi rerun full457. Không dùng lượt draft hoặc457tests để gọi RAG pass.

Collector `policy-commerce-20261107/checks-7321ba3465264ede91916be65ea442b3.json`
exit0: corpus/code/config/live cùng build; Memory/protected bytes/checksum0001..0005
không đổi, snapshot cũ giữ lại, source/input hashes khớp, dense restored.
Collector B `stage-b-20261104/checks-96fd75ba781c44b7a5a41869d88873f7.json`
exit0,technical_checks_passed=true; không đóng provider/agent gate.

**Readiness:** `continuation-20261104/readiness-b07857602752477e882c11ef39344999.json`
giữ freeze_C=false. R4 đóng được lỗi span/budget đã tái hiện, không đóng tổng gate
claim/entity. R5 best measured vẫn RRF75,64/87,18/75 dưới80/90/80, không chọn default.
Các phần còn tự làm: ranking dưới target, phân tích nhiều chủ thể/claim có điều
kiện, nhiều child cùng parent và quote/checkout đầy đủ. Không tăng stop words
theo từng câu. Dependency thực: received_on/order authorization từ backend,
provider/model/telemetry được team xác nhận, NLP entity uncertainty khi tích hợp.
Q43/Q57 giữ tranh chấp có nguồn. Retrieval/service đo độc lập được; answer/agent
chưa nghiệm thu. Không mở validation để tìm cách sửa, không yêu cầu data giả.

Tái chạy demo: `.venv/Scripts/python.exe scripts/rag_product_context_demo.py`
với DB/cached E5 cấu hình như DEVELOPMENT_PRODUCT_CONTEXT. Lệnh development,
verify và context protocol cũng ở tài liệu đó; chặng C vẫn cần lệnh riêng.
Commit đề xuất riêng cho lượt này, chưa thực hiện:
`fix(rag): scope product mentions and prioritize subject evidence`,
`test(rag): verify multi-product context with live evidence`,
`docs(rag): record policy9 results and remaining freeze gates`.

## 2026-11-09 — Tích hợp live agent, voice và RAG

Trạng thái: đã nối `src/tools/live_backend.py::policy_search` vào `KnowledgeService`
với `RAG_BACKEND=verified` mặc định. Tool chỉ xuất `model_view.safe_evidence`
(`chunk_id`, `source_path`, text đã lọc), lỗi service trả `rag_unavailable` và
`chunks=[]`. `live_lexical` chỉ là chế độ tường minh cho tài liệu độc lập đã
duyệt; `scripts/ingest_live_data.py` từ chối trực tiếp thư mục corpus BTC
`policy/`. `KnowledgeRequest -> KnowledgeResult`, corpus, config RAG và các
migration 0001–0003 giữ nguyên. `migrations/0004_live_agent.sql` bổ sung bảng
live fact/feedback và sửa thứ tự CREATE/ALTER; chưa áp dụng trên DB thật lượt này.

File liên quan: `src/agent/live_system.py`, `src/agent/voice_pipeline.py`,
`src/agent/api.py`, `src/agent/static/index.html`, `src/tools/live_backend.py`,
`src/tools/mcp_memory_server.py`, `scripts/check_mcp.py`, `pyproject.toml`,
`tests/test_live_graph.py`, `tests/test_voice_pipeline.py`,
`tests/test_live_agent_protocol.py`, `report.md`. Repo docs `agent.md`,
`README-AGENT-EVAL.md`, `README.md` trỏ đến report và phân biệt fixture/live.

Kiểm tra: `git diff --check` exit0; TOML parse exit0; FastAPI TestClient `/`
200, `/context` và `/turn/text` khi thiếu token đều401. Pytest phạm vi contracts,
scenario, PM003, live protocol/graph và voice: 124 passed, 1 warning dependency,
exit0. `scripts/check_mcp.py` discovery/call hai server và reject event sai exit0; memory write
chưa kiểm với DB. Local paired eval bằng `scripts/run_comparison.py`
`--memory-backend local` exit0; bằng chứng
`reports/system_build_20261109/agent_eval_local.json` và traces bên cạnh:
7 public scenarios,39 turns/config, full RQR0%/CCR19%/TSR85,7%/price HR0%; baseline
81,8%/0%/57,1%/0%. Đây là evaluator fixture, không là live RAG/LLM acceptance.

Sau khi ghim `datasets>=3.2,<5` trong ASR extra và HF Hub<1, cài RAG extra
exit0; `pip check` exit0; dry-run cài toàn bộ extras với `--no-index` exit0.
NeMo import local chưa hoàn tất trong thời gian thử, đã dừng; không tính ASR pass.

Chưa kiểm: Docker daemon không chạy, cổng PostgreSQL local không mở; không có
DB ingest/pgvector/provider end-to-end. `.nemo` Parakeet có trên đĩa; smoke WAV
10 giây không hoàn tất trước khi dừng, không có transcript/WER/CER. Dữ liệu BTC
public chưa đủ ngưỡng M1 (audio/scenario/transcript); feedback round1 có cải
thiện đo được chưa chạy. RAG ranking/readiness ở mục trên giữ nguyên; tích hợp
agent không đóng các gate đó. Bước tiếp theo: bật DB riêng và ingest corpus,
chạy live tool/provider với key hợp lệ, thêm bộ dữ liệu có nhãn và audio, đo
paired full/baseline cùng một tập, thực hiện feedback round0→1 có review.

## 2026-11-16 — Sửa trùng số migration khi chạy RAG CLI

Trạng thái: sửa xong lỗi `rag_cli migrate` do cả RAG lexical và live agent cùng
đánh số `0004`. Đổi tên **nguyên nội dung** `migrations/0004_live_agent.sql`
thành `migrations/0006_live_agent.sql`; cập nhật đường dẫn tại
`src/tools/live_backend.py` và `report.md`. Giữ byte/checksum migration
`0001`–`0005`; không sửa dữ liệu Memory hay corpus. Giai đoạn ingest dense
**chưa hoàn tất** vì `uv.lock` trong checkout chứa conflict markers.

Kiểm tra thực tế trên DB được cấu hình trong `.env`:

| Lệnh/kiểm tra | Exit code và kết quả |
|---|---|
| `rag_cli migrate` sau khi nạp `.env` vào process | 0; runner báo `status=ok` |
| Đọc ledger/schema PostgreSQL | 0; `0001`–`0006` duy nhất, checksum khớp file; `rag.corpora` và `live_calls` tồn tại |
| Đọc `rag.active_corpus` và `rag.corpora` sau ingest lỗi | 0; cả hai bằng 0, chưa có corpus active |
| `pytest tests/test_memory_migrations.py tests/rag/test_r2.py::test_migration_clean_upgrade` trên các DB UUID-owned, basetemp riêng | 0; 4 passed; [pytest.xml](../../reports/rag/migration-20261116/pytest.xml) |
| `rag_cli ingest --dense` sau khi nạp `.env` | 1; `TOMLDecodeError` từ `src/rag/preflight.py::dependency_check`, không xác nhận corpus active |
| `uv lock --offline` với cache trong workspace | 1; thiếu metadata `pgvector` trong uv cache; `uv.lock` gốc được giữ nguyên |
| Test nâng cấp R3 kèm model | Bị dừng sau 4 case migration đã chạy; không tính là test pass |

So byte file live SQL mới với `HEAD:migrations/0004_live_agent.sql`: bằng nhau;
`git diff --check` exit 0. Các thay đổi egg-info và file WAV bị xóa đã có
trước lượt này, không được sửa.

Giới hạn và bước tiếp: `uv.lock` tại HEAD có conflict markers bắt đầu ở dòng 59;
khóa lịch sử hợp lệ pin `torch==2.9.0+cpu`, nhưng `.venv` hiện cài
`2.6.0+cu124`. Cần giải quyết lock bằng nguồn dependency tin cậy, dùng đúng
runtime RAG đã pin, rồi chạy lại `dependency_check`, ingest dense và xác minh
active corpus/query thật. Chưa chạy web microphone, provider hay paired eval.
Đề xuất commit sau khi xử lý các phần phụ thuộc: `fix(db): give live agent migration a unique version`.

## 2026-11-16 — Sửa conflict Git trong `uv.lock`

Trạng thái: `uv.lock` ở HEAD chứa 15 khối conflict Git còn sót lại, làm
`src/rag/preflight.py` ném `TOMLDecodeError` trước khi ingest. Đây là lỗi file
khóa dependency, không phải lỗi dữ liệu BTC hay nội dung `policy/`. Bản
conflict còn trong `HEAD:uv.lock` để đối chiếu; đã tái tạo `uv.lock` từ
`pyproject.toml` bằng `uv lock` (222 package), và chuyển kiểm tra phiên bản
RAG sang `requirements/rag-win-py312.lock` riêng. Các test R0 liên quan dùng
cùng nguồn pin. Không đổi DB, corpus, giá/tồn kho hoặc contract.

File thay đổi trong bước này: `uv.lock`, `src/rag/preflight.py`,
`tests/rag/test_r0.py`, `docs/rag/PROGRESS.md`.

| Lệnh/kiểm tra | Exit code và kết quả |
|---|---|
| `uv lock` | 0; resolved 222 packages, tạo lại lock từ manifest hiện tại |
| `uv lock --check --offline` với `UV_CACHE_DIR=.cache/uv` | 0; lock hợp lệ |
| Tìm `<<<<<<<`, `=======`, `>>>>>>>` trong `uv.lock` | 1; không còn marker |
| `pytest tests/rag/test_r0.py -q --basetemp artifacts/rag/pytest-lock-20261116-7e06` | 0; 17 passed, unit only |
| `dependency_check()` | 0; `status=mismatch`, chỉ còn torch: cài `2.6.0+cu124`, RAG pin `2.9.0+cpu` |
| `rag_cli ingest --dense` sau khi nạp `DATABASE_URL` | 1; `EMBEDDING_DEPENDENCY_LOCK_MISMATCH`; không xác nhận active corpus |
| `git diff --check` | 0; có cảnh báo line ending ở egg-info đã thay đổi từ trước |

Giới hạn: sửa conflict chỉ giải quyết lỗi parse. Chưa thay PyTorch trong `.venv`
vì bản CUDA hiện có có thể phục vụ ASR/voice; RAG dense cần runtime tương thích
với lock và model đã pin trước khi ingest thật. Chưa chạy lại web microphone hay
paired full/baseline eval. Bước tiếp theo: chuẩn bị môi trường RAG riêng theo
`requirements/rag-win-py312.lock`, chạy preflight/model smoke, ingest policy,
kiểm active corpus/query thật, rồi mới chạy đánh giá. Đề xuất commit:
`fix(rag): resolve uv lock conflict and use dedicated RAG dependency pins`.

## 2026-11-16 — Đồng bộ runtime RAG/voice và thử chạy lại

Trạng thái: `.venv` đã dùng PyTorch/torchaudio `2.9.0+cpu` phù hợp embedding
space đã pin; `dependency_check()` và `pip check` đều đạt. Đã sửa trạng thái
cài đặt bị ngắt giữa chừng bằng cách dọn chính xác thư mục torch cũ trong
`.venv` rồi cài lại từ wheel đã cache. `fsspec==2025.12.0` và
`packaging==24.2` giữ tương thích các dependency ASR hiện có. Không xóa DB,
volume, Memory hay dữ liệu khách. `.env` (gitignored) đã có token API ngẫu nhiên
vì giá trị cũ trống; không ghi token vào report.

File repo thay đổi trong lượt này: `report.md` (lệnh Windows đúng thứ tự,
đọc `DATABASE_URL` từ `.env`, port 8001, giải thích corpus/fixture/eval),
`docs/rag/PROGRESS.md`. Thay đổi `.venv` và `.env` là local, không commit.

| Lệnh/kiểm tra | Exit code và kết quả |
|---|---|
| Cài hash-locked `requirements/rag-win-py312.lock` với uv CPU; sửa môi trường sau lần cài bị ngắt | 0 cuối cùng; torch `2.9.0+cpu` import được |
| Cài `torchaudio==2.9.0+cpu`, `fsspec==2025.12.0`, `packaging==24.2`; `pip check` | 0; không còn broken requirements |
| `dependency_check()` | 0; `status=ok`, không còn mismatch |
| `rag_cli model-smoke` | 0; E5 cached thật, 3 input/384 chiều, CPU, `duration_ms=17683.19`; không dùng DB/QA |
| `import nemo.collections.asr` | 0; import đạt, chưa restore `.nemo`/transcribe microphone thật |
| `rag_cli ingest --dense` với `DATABASE_URL` từ `.env` | 1; `ConnectionTimeout` tới `127.0.0.1:55432`; chưa xác nhận corpus active |
| `docker info` và cổng 55432 | 1; Docker Desktop process có nhưng Linux engine/pipe chưa chạy; cổng không listen |
| FastAPI TestClient `/` và `/context` không token | 0; lần lượt 200 và 401; chưa kiểm provider/DB/web microphone |
| `scripts/run_comparison.py --memory-backend local` | 0; 7 scenarios/39 turns mỗi config; [local report](../../reports/rag/agent_eval_local_20261116.json) |

Local fixture report có input hash `3cc246a88e1537570bb8312d459bf8be7fe03a11dae6a25a75a79da7f203fadb`,
run ID `compare-f75d33c8223c`; baseline RQR 81.8/CCR 0/TSR 57.1,
full RQR 0/CCR 19/TSR 85.7. Đây là scenario harness local, không phải
paired live RAG/provider/audio benchmark và không thay thế gate nghiệm thu.
Máy có 8 GB RAM, lúc kiểm còn khoảng 2.8 GB trống; file Parakeet `.nemo`
khoảng 2.44 GB nên chưa thử restore/transcribe để tránh lỗi thiếu RAM.

Bước tiếp theo: bật Docker Linux Engine hoặc PostgreSQL riêng tại DSN `.env`,
chạy `docker compose up -d --wait`, `rag_cli migrate`, `rag_cli ingest --dense`,
đọc `rag.active_corpus` và query dense; sau đó thử web microphone/provider và
paired eval `--memory-backend postgres` trên cùng scenario. Đề xuất commit sau
khi đối chiếu các thay đổi sẵn có: `docs(rag): give runnable Windows setup and report runtime checks`.

## 2026-11-16 — Docker/DB đã chạy, ingest policy và kiểm tra web

Phần này cập nhật trạng thái Docker/DB ở mục trên: người dùng đã bật Docker Engine. `docker info` nhận Linux server 29.6.2; `docker compose up -d --wait` báo PostgreSQL healthy. Đã nạp `DATABASE_URL` từ `.env`, chạy lại migration bằng runner hiện có (exit 0), rồi ingest dense corpus `policy/` (exit 0). Không reset volume, xóa Memory hoặc đưa `data/telesale_cases_full.json` vào RAG.

| Lệnh/kiểm tra | Exit code và kết quả |
|---|---|
| `rag_cli migrate` | 0; migration runner `src.memory.database.migrate` |
| `rag_cli ingest --dense --output reports/rag/ingest-20261116.json` | 0; 14 documents/97 chunks, `lexical_ready=true`, `dense_ready=true`, corpus `22baa947e51a8bdeda26f36ab49569b40bc2873f56e4799bd92b558db018d72a` |
| `rag_cli query 'chính sách bảo hành' --mode dense --top-k 3` | 0; trả về corpus/version và hits từ PostgreSQL, không sinh câu trả lời |
| `rag_cli query 'chính sách bảo hành' --mode bm25 --top-k 3` | 0; 3 hits, cùng corpus version |
| `scripts/run_comparison.py --scenarios test_set/public_sample --memory-backend postgres --out reports/rag/agent_eval_postgres_20261116.json` | 0; 7 scenario/39 turns mỗi config, input SHA256 `3cc246a88e1537570bb8312d459bf8be7fe03a11dae6a25a75a79da7f203fadb` |
| Uvicorn `src.agent.api:app` cổng 8001, HTTP `GET /`, token `GET /context` | server khởi động; cả hai HTTP 200; server đã dừng sau smoke test |

Paired report PostgreSQL đầu tiên: baseline `RQR=81.8`, `CCR=0`, `TSR=57.1`, `price_HR=0`; full `RQR=0`, `CCR=19`, `TSR=71.4`, `price_HR=12.5`. Trace `SAMPLE-01/call_2` cho thấy agent chọn Xiaomi `SKU-XM-4L` giá 2.990.000 thay cho AirPure `SKU-AP-Y` giá 5.200.000 đã tư vấn gần nhất. Nguyên nhân: Call Brief PostgreSQL sắp sản phẩm mới nhất trước nhưng `SystemAgent` lấy phần tử cuối; `LocalMemory` lại sắp cũ nhất trước. Đã sửa `src/agent/memory_bridge.py` và `src/agent/system_agent.py` để cùng dùng mới nhất trước và chọn phần tử đầu; không đổi business tools.

Chạy lại cùng 7 scenario/39 turns mỗi config, cùng input SHA256: PostgreSQL và local đều exit 0, baseline `RQR=81.8`, `CCR=0`, `TSR=57.1`, `price_HR=0`; full `RQR=0`, `CCR=19`, `TSR=85.7`, `price_HR=0`. Bằng chứng: [manifest ingest](../../reports/rag/ingest-20261116.json), [PostgreSQL trước sửa](../../reports/rag/agent_eval_postgres_20261116.json), [PostgreSQL sau sửa](../../reports/rag/agent_eval_postgres_fixed_20261116.json), [local sau sửa](../../reports/rag/agent_eval_local_fixed_20261116.json). Đây là scenario harness với fixture tools, không dùng Gemini/OpenAI/RAG live hay microphone; chưa phải nghiệm thu chất lượng live.

Kiểm tra cuối: `pytest tests/test_live_agent_protocol.py tests/rag/test_r0.py -q` với `--basetemp` mới riêng cho lần chạy, exit 0, 20 passed; `git diff --check` exit 0 (chỉ cảnh báo CRLF ở egg-info đã thay đổi trước đó). Các file sửa cho lỗi mới: `src/agent/memory_bridge.py`, `src/agent/system_agent.py`, `docs/rag/PROGRESS.md`. Các thay đổi egg-info và `results/microphone_input.wav` có sẵn trong working tree được giữ nguyên.

Chưa kiểm end-to-end ASR microphone: import NeMo đạt nhưng máy chỉ có khoảng 8 GB RAM và chưa restore/transcribe `.nemo` 2.44 GB. Lượt kiểm text thực qua Gemini trong sandbox bị `WinError 10013`; yêu cầu chạy ngoài sandbox bị auto-review từ chối vì có thể gửi context/policy/customer-derived data tới bên thứ ba bằng khóa `.env` mà chưa có ủy quyền rõ. Không thử lại bằng đường vòng. Do đó chưa xác minh provider và câu trả lời web thật; người dùng có thể tự chạy local, hoặc ủy quyền rõ nếu cần kiểm live. Bước tiếp theo: kiểm microphone trên máy đủ RAM và chạy live paired eval sau khi có ủy quyền/provider khả dụng. Đề xuất commit (người dùng tự thực hiện): `fix(rag): resolve lock and migration conflicts, align memory product order`.

## 2026-11-16 — Kiểm Gemini 2.5 Flash bằng khóa người dùng

Người dùng đã yêu cầu rõ kiểm model và chạy agent. Đã xác nhận `.env` có `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-2.5-flash`, `LLM_PROVIDER=gemini`, `AGENT_API_TOKEN`; không in khóa/token. Google `listModels` qua chính khóa này trả HTTP 200 và có `models/gemini-2.5-flash` cùng `models/gemini-2.5-flash-lite`. Chỉ biết model khả dụng, chưa xác minh billing tier của project; tài liệu Google công bố free tier cho 2.5 Flash.

Lượt agent đầu (số điện thoại giả `0000000000`, câu hỏi bảo hành tổng hợp) trả HTTP 200 và gọi `policy_search`, nhưng trả lời thiếu tài liệu do RAG cold worker trả `SERVICE_DEADLINE_EXCEEDED` ở deadline 45 giây. Đã đổi `config/rag.toml` `deadline_ms` từ 45000 sang 90000; corpus/config hash thay đổi nên chạy `rag_cli ingest --dense --output reports/rag/ingest-gemini-20261116.json` lại (exit 0, 14 documents/97 chunks, dense/lexical ready, version `60387a7e6825f902f696dfefcf1a0b9e1867d77c3eb617375117b542511ef409`). Không fallback âm thầm sang lexical/live fixture. Lượt tool cold với câu COD hoàn tất trong 78,66 giây, quyết định `needs_clarification` theo policy; các câu hỏi giờ tổng đài và thời hạn đổi trả sau đó trả `answerable` với nguồn policy. Câu hỏi bảo hành theo SKU vẫn `abstain`, chưa dùng làm claim.

Lượt agent thứ hai (số điện thoại giả `0000000001`, hỏi thời hạn đổi trả) qua FastAPI TestClient và Gemini thật trả HTTP 200, `provider=gemini`, `model=gemini-2.5-flash`, tool `policy_search`. Câu trả lời nêu 7 ngày đổi trả, 30 ngày đổi mới với gia dụng/mẹ và bé có lỗi kỹ thuật, dẫn `policy/chinh-sach-doi-tra.md`; đã đối chiếu `DT-01` trong corpus. Đây là một lượt text live, không phải đánh giá 303 hội thoại hay ASR microphone. Provider test dùng dữ liệu tổng hợp và đoạn policy được RAG projection; không gửi hồ sơ khách thật. Tài liệu free tier Google ghi dữ liệu free tier có thể dùng để cải thiện sản phẩm, nên không dùng dữ liệu khách thật khi chưa có chấp thuận phù hợp.

Đối chiếu evaluator: `scripts/run_comparison.py` đọc `test_set/public_sample/*.json` qua `scripts/run_eval.py`, 7 scenario/39 turns mỗi config; `PostgresMemory` seed từ `catalog/crm_seed.json` rồi ghi/đọc lịch sử phát sinh trong các call của scenario. **Không đọc** `data/telesale_cases_full.json`. File này có 303 dialogue, 96 khách, 92 khách có nhiều dialogue; có 10 cặp `(customer_id, session_num)` lặp (16 bản ghi dư), cần chuẩn hóa và phân tách input/nhãn trước khi dùng làm benchmark. Không ingest nguyên file vào policy RAG hay live Memory.

File thay đổi lượt này: `config/rag.toml`, `report.md`, `docs/rag/PROGRESS.md`. Bằng chứng an toàn: [manifest ingest](../../reports/rag/ingest-gemini-20261116.json), API status/model/tool/result đã kiểm trực tiếp; không lưu raw provider response chứa khóa hoặc dữ liệu nhạy cảm. Giới hạn: billing tier của project, tốc độ warm/p95, microphone ASR và paired live agent trên 303 dialogue chưa kiểm. Bước tiếp theo: chuẩn hóa 303 dialogue để xây benchmark nhiều phiên riêng, rồi chạy paired live full/baseline có trace và kiểm guardrail. Đề xuất commit (người dùng tự thực hiện): `fix(rag): allow CPU cold worker and document Gemini live smoke`.

Kiểm tra cuối: `pytest tests/rag/test_r0.py tests/test_live_agent_protocol.py -q` với basetemp mới trong `%TEMP%`, exit 0, 20 passed; `git diff --check` exit 0 (chỉ cảnh báo CRLF ở egg-info có sẵn). Test temp cũ do lượt trước tạo trong `artifacts/rag/` đã được xóa sau khi xác minh đúng đường dẫn trong workspace; không đụng dữ liệu người dùng.

## 2026-11-16 — Câu hỏi “cách hoàn hàng” qua agent live

Người dùng báo web trả “Tôi chưa tìm thấy tài liệu chính sách đã được xác minh...” dù policy có quy trình. Nguồn công khai đúng là `[DT-07]` trong `policy/chinh-sach-doi-tra.md`: gọi hotline hoặc nhắn Zalo OA, cung cấp mã đơn và lý do; shop sắp xếp lấy hàng trong 1–2 ngày làm việc. `[QT-03]` trong `policy/quy-trinh-cod-hoan-hang.md` là quy trình xử lý khác, không dùng thay nguồn hướng dẫn khách. Trước sửa, `src/rag/policy.py` không nhận “hoàn hàng” là returns; Gemini còn rút truy vấn tool thành đúng hai từ “hoàn hàng”. Trên dense thật, `[DT-07]` xếp hạng 62 trong khi giới hạn xét là 60, nên RAG `abstain`. Các lượt cold worker cũng có thể vượt deadline 90/120 giây; một lượt Gemini không tự gọi tool và bị output gate chặn.

Đã thêm facet `return_request` gắn với nội dung quy trình công khai, nhận câu hỏi đầy đủ và cụm ngắn “hoàn hàng”; kiểm tra scope vẫn bắt buộc. Cấu hình dense xét tối đa 100 ứng viên (corpus hiện có 97 chunks), deadline 240 giây trên máy CPU hiện tại. Agent live chủ động gọi `policy_search` bằng câu người dùng đã che PII khi nhận ý định hỏi chính sách đổi trả; chỉ `chunks` đã được `KnowledgeResult.model_view()` kiểm chứng mới đưa vào prompt Gemini. Luồng này nằm trong `act`, dùng chung cho `full` và `baseline_no_memory`; không biến transcript hay nhãn evaluator thành policy RAG. Mã mới: `src/rag/policy.py`, `src/rag/config.py`, `src/agent/live_system.py`, `config/rag.toml`; regression: `tests/rag/test_r4.py`, `tests/test_live_agent_protocol.py`.

Kiểm chứng: `pytest tests/rag/test_r4.py -q` với basetemp riêng, exit 0, 75 passed trước chỉnh giới hạn deadline; `pytest tests/rag/test_r4.py -q -k 'colloquial_return_request or cod_return_request'` với basetemp riêng, exit 0, 2 passed sau khi thêm truy vấn ngắn; `pytest tests/test_live_agent_protocol.py -q` với basetemp riêng, exit 0, 4 passed sau sửa agent. `load_config()` xác nhận dense/240000 ms/100 ứng viên, exit 0. `rag_cli ingest --dense --output reports/rag/ingest-return-20261116.json` lần cuối exit 0, 14 documents/97 chunks, dense+lexical ready, active corpus `3f5828e573077fc71fe273b2c28ea8f2de78000a7be0b40acdcfb7b563900d3e`. Một lần ingest trung gian phát cảnh báo rollback trên máy thiếu RAM và không active; lần chạy lại thành công, không reset/xóa DB.

FastAPI TestClient `/turn/text` với số điện thoại tổng hợp, `provider=gemini`, `model=gemini-2.5-flash`, `config=full` trả HTTP 200. `policy_search` quyết định `answerable`, trả `[DT-07, CL-01]`; câu cuối hướng dẫn gọi hotline/Zalo OA, cung cấp mã đơn và lý do, lấy hàng 1–2 ngày làm việc, dẫn `[DT-07]`. Latency lượt cold là 151837 ms. Bằng chứng: [ingest](../../reports/rag/ingest-return-20261116.json), [smoke agent đã lược PII](../../reports/rag/agent-return-smoke-20261116.json), [trace truy vấn ngắn trước khi tăng budget](../../reports/rag/return-short-search-20261116.json). Đây là một lượt text live với Gemini và PostgreSQL thật, không phải kiểm microphone ASR hay đánh giá chất lượng nhiều phiên. Cần restart tiến trình Uvicorn đang chạy để nạp code/cấu hình mới; cold latency vẫn cao trên máy ít RAM. Bước tiếp theo: đo warm/p95 trên máy mục tiêu và chạy paired evaluation khi có bộ hội thoại đã chuẩn hóa. Đề xuất commit (người dùng tự làm): `fix(rag): answer colloquial return requests with verified policy`.

## 2026-11-17 — Streamlit và adapter NeMo-Speech.cpp cho agent live

Đã thêm giao diện tối `scripts/streamlit_app.py` và `.streamlit/config.toml`: chọn Gemini/GPT bằng model ID từ môi trường, không nhập key trên web; nhập text hoặc ghi WAV 16 kHz; xem agent log gồm ASR, số lượt lịch sử/fact từ live PostgreSQL, model, tên tool/trạng thái và latency. Log không chứa chain-of-thought, raw policy/customer context hay credential. Nút feedback 👍/👎 tiếp tục dùng `/feedback`. `src/agent/api.py` chọn ASR theo `ASR_BACKEND`, và `src/agent/remote_asr.py` gọi NeMo-Speech.cpp `POST /v1/audio/transcriptions`; URL HTTP từ xa bị chặn trừ loopback dùng SSH tunnel. `src/agent/live_system.py` thêm `history_turns` vào kết quả để log ghi số lượt thực nạp. Không đổi policy corpus, RAG contract hay dữ liệu DB. Dependency web tách trong `pyproject.toml`; `.env.example`, `report.md` và `docs/voice/STREAMLIT_ORACLE.md` ghi lệnh chạy và hướng dẫn Oracle Always Free.

Kiểm tra: `.venv/Scripts/python.exe -m pytest tests/test_streamlit_voice.py tests/test_live_agent_protocol.py -q --basetemp <thư mục mới trong %TEMP%>` exit 0, 9 passed; bao gồm adapter HTTP mock, `/turn/audio` mock, log không lộ nội dung riêng và AppTest gửi text qua token phía server. `.venv/Scripts/python.exe -m ruff check src/agent/api.py src/agent/remote_asr.py scripts/streamlit_app.py tests/test_streamlit_voice.py --ignore B008` exit 0 (`B008` là FastAPI `File(...)` mặc định có sẵn). `git diff --check` exit 0, chỉ cảnh báo CRLF ở egg-info đã thay đổi từ trước. Streamlit 1.67.0 và Ruff 0.17.5 đã cài trong `.venv` để kiểm tra; lần pip đầu trong sandbox thiếu mạng, lần cài có quyền mạng thành công.

Chưa có Oracle VM/endpoint nên chưa chuyển checkpoint tiếng Việt `.nemo` sang GGUF, chưa chạy NeMo-Speech.cpp thật, chưa đo transcript/latency microphone, chưa chạy lượt agent/provider/DB live cho giao diện mới. Bước tiếp: tạo VM A1 Always Free, chuyển GGUF và kiểm mẫu WAV tiếng Việt, bật service loopback + SSH tunnel, đặt `ASR_BACKEND=nemo_speech_cpp`/`NEMO_SPEECH_CPP_URL` trong `.env`, rồi chạy smoke microphone → ASR → agent. Đề xuất commit để người dùng tự thực hiện: `feat(agent): add Streamlit voice UI and NeMo-Speech.cpp ASR adapter`.

## 2026-11-22 — Tư vấn sản phẩm theo diện tích phòng trong web live

Người dùng kiểm tra câu hỏi tiếp nối “25m vuông thì nên chọn loại nào nhỉ?” và thấy câu trả lời bị thay bằng thông báo chưa xác minh giá. Log không có `catalog_search` ở lượt này; output gate chỉ chấp nhận giá được kiểm qua catalog trong chính lượt trả lời. Agent trước đó cũng chưa trích được `25m vuông` thành fact `room_area_m2`.

Đã cập nhật `src/agent/live_system.py` để nhận `25m vuông` và chủ động gọi `catalog_search` khi khách hỏi chọn máy lọc không khí theo ngữ cảnh cuộc hội thoại. Kết quả tool được đưa vào prompt và trace cho cả `full` lẫn `baseline_no_memory`; không đổi policy RAG hay nguồn nhãn. `src/tools/live_backend.py` gắn nhãn `room_area_m2` cho sản phẩm BTC demo từ giá trị đầu trong description do importer hiện có tạo, không suy đoán thuộc tính cho nguồn khác. Regression ở `tests/test_live_agent_protocol.py` xác nhận câu hỏi tiếp nối lấy bằng chứng catalog và câu trả lời AirPure X không bị gate giá thay thế.

Kiểm tra: `pytest tests/test_live_agent_protocol.py -q --basetemp <thư mục mới trong %TEMP%>` exit 0, 5 passed. Ruff phạm vi ba file với `--ignore E501,I001,B905` exit 0; các quy tắc này đã báo lỗi định dạng có sẵn ở các file. `git diff --check` trên ba file exit 0. Truy vấn read-only PostgreSQL thật: 3 CRM customers, 16 calls, 16 turns, 0 facts; catalog trả 6 máy lọc, gồm `SKU-AP-X` với `room_area_m2=25`, giá snapshot ngày 2026-10-15. Đây là kiểm chứng code và DB/tool; chưa chạy lại Gemini/Streamlit end-to-end sau sửa. Cần restart Uvicorn để nạp code mới, rồi kiểm câu hỏi trên web. Đề xuất commit (người dùng tự thực hiện): `fix(agent): ground room-size recommendations in catalog`.

## 2026-11-24 — Giao diện chat MemoriCall

Đã đổi Streamlit và trang HTML demo FastAPI sang giao diện chat MemoriCall: logo SVG hình bong bóng thoại và nhịp giọng nói, tin khách căn phải, agent căn trái; model Gemini/GPT, log xử lý và đánh giá 👍/👎 vẫn dùng các API hiện có. Tùy chọn bộ nhớ, ASR và gửi âm thanh được thu gọn. Số điện thoại vẫn bắt buộc để nối Call Brief/lịch sử theo đúng khách, nhưng không còn giá trị demo mặc định trong Streamlit. Trang HTML xóa hội thoại/Call Brief cũ khi đổi khách hoặc chế độ, bỏ qua phản hồi đến muộn của phiên trước và không hiện Call Brief ở chế độ không nhớ xuyên phiên. Không đổi contract RAG, policy corpus, API, database hay business tools.

File thay đổi cho giao diện: `scripts/streamlit_app.py`, `.streamlit/config.toml`, `src/agent/static/index.html`, `src/agent/static/memoricall-mark.svg`, `tests/test_streamlit_voice.py`, `docs/voice/STREAMLIT_ORACLE.md`, `docs/rag/PROGRESS.md`. Kiểm tra: `.venv\Scripts\python.exe -m pytest tests/test_streamlit_voice.py -q --basetemp <thư mục mới trong %TEMP%>` exit 0, 6 passed; `.venv\Scripts\python.exe -m ruff check scripts/streamlit_app.py tests/test_streamlit_voice.py` và `py_compile` exit 0; `node --check -` trên script trích từ HTML exit 0; HTML không có ID trùng; `git diff --check` exit 0 (cảnh báo CRLF ở file đã thay đổi từ trước). Chưa kiểm trình duyệt thật, microphone/ASR, PostgreSQL hoặc provider live trong lượt chỉnh UI này. Bước tiếp: mở cả hai giao diện trên màn desktop/điện thoại và chạy một cuộc gọi thật với số thử nghiệm riêng để xem layout, Call Brief, log và feedback. Đề xuất commit để người dùng tự thực hiện: `feat(ui): give live telesales agent a MemoriCall chat interface`.

## 2026-11-24 — Kiểm kê tĩnh và kế hoạch eval M1/M2

Đã đọc đề bài.md, data/btc/DIEU-CHINH-DE.md, hướng dẫn latency, schema/rubric BTC và đối chiếu với mã/dữ liệu hiện có. Kế hoạch chạy, bảng chỉ số, lệnh có sẵn, cổng nghiệm thu và khoảng thiếu: docs/eval/M1_M2_EVAL_PLAN.md. Không chạy eval hay thay đổi agent/RAG trong lượt này. Branch main; working tree đã có nhiều thay đổi từ trước và được giữ nguyên.

Kiểm kê chính: public sample chỉ 7 scenario/13 call/39 lượt; paired runner hiện dùng SystemAgent quy tắc với fixture tool, không phải luồng Gemini/GPT live. Dữ liệu full có 303 transcript nhưng cần chuẩn hóa khóa phiên và chuyển thành scenario có gold; audio hiện có 23 MP3, tổng metadata khoảng 15,15 phút, chưa đủ M1 40 cuộc/60 phút. ASR script chỉ nhận WAV/FLAC và gold công khai 4/12 BTC. Live agent chưa xuất BTC TraceLog và timestamp TTFT/TTFA/Call Brief đúng định nghĩa; RAG 60 QID chưa có runner answer + coverage; M2 còn thiếu voice/diarization/simulator/judge/cost/tool accuracy. Hai bản reference_eval.py trong repo khác nhau nên cần khóa bản chính thức trước khi chạy. Báo cáo fixture cũ không dùng làm bằng chứng nghiệm thu live.

File thay đổi trong lượt này: docs/eval/M1_M2_EVAL_PLAN.md, docs/rag/PROGRESS.md. Lệnh kiểm tra chỉ đọc: git status --short và branch --show-current (exit 0); rg/Get-Content trên đề, script, dữ liệu và hướng dẫn (exit 0). Không có lệnh eval/test, DB, provider, ASR hay audio được chạy; chưa có artifact đo mới. Bước tiếp: khóa evaluator/gold, xây manifest+validator scenario và adapter live trace, bổ sung audio/ASR, rồi chạy paired M1 trên DB eval riêng trước M2. Đề xuất commit để người dùng tự thực hiện: docs(eval): plan M1 and M2 acceptance runs and evidence.

## 2026-11-24 — Dọn luồng mock và kết quả eval cũ, giữ Streamlit

Theo yêu cầu người dùng, đã gỡ runner agent quy tắc/fixture (scripts/run_agent_turn.py, scripts/run_comparison.py, scripts/run_eval.py, src/agent/system_agent.py, src/agent/memory_bridge.py, src/tools/scenario_backend.py, src/tools/mcp_backend.py), các demo Memory cũ, MCP CLI cũ và trang HTML FastAPI. Streamlit + FastAPI API + LiveSystemAgent/LiveTools là đường chạy chính. ASR entity extraction được tách khỏi SystemAgent để scripts/run_parakeet_asr.py còn chạy. README.md và docs/eval/M1_M2_EVAL_PLAN.md đã cập nhật theo hiện trạng; các tài liệu hướng dẫn mock cũ và report.md được gỡ. Giữ eval/mock_tools.py và BTCMockTools vì đây là logic tham chiếu BTC đang được MCP catalog, Call Brief và kiểm hợp đồng dùng; không dùng nó làm agent demo.

Người dùng xác nhận giữ audio M1. Đã giữ results/Dxx/, results/generation_manifest.json và results/microphone_input.mp3; xóa 22 file báo cáo/trace/checkpoint cũ được chỉ rõ tên trong results/ và reports/, cùng 7 thư mục chỉ chứa trace eval cũ. Không xóa dữ liệu PostgreSQL, policy, catalog, test_set hay gold BTC. Lệnh xóa đệ quy toàn bộ artifacts/, reports/ và eval/runs bị auto-review từ chối vì phạm vi rộng, khó khôi phục và có file phục vụ kiểm tra; không đi đường vòng. Các artifact RAG và báo cáo ingest/smoke còn lại được giữ nguyên, không phải kết quả nghiệm thu agent.

Kiểm tra: compileall phạm vi agent/tools/ASR/Streamlit exit 0; pytest tests/test_streamlit_voice.py tests/test_live_agent_protocol.py tests/test_live_graph.py tests/test_voice_pipeline.py với --basetemp mới riêng exit 0, 15 passed; smoke ASR entity và xác nhận không còn route HTML / exit 0; git diff --check trên file sửa phạm vi chính exit 0. Ruff ban đầu báo E402 của script ASR và B008 FastAPI; E402 được đánh dấu ngoại lệ do script cần thêm repo root trước import, B008 là pattern FastAPI có sẵn. Chưa chạy provider/DB/audio thật hay paired M1/M2. Cần xây runner live xuất BTC TraceLog và đo chỉ số như docs/eval/M1_M2_EVAL_PLAN.md trước khi nộp. Đề xuất commit để người dùng tự thực hiện: chore(agent): remove fixture runners and old eval traces, keep Streamlit live path.
Kiểm tra bổ sung: pytest tests/test_contracts.py tests/test_pm003_contracts.py với --basetemp mới riêng exit 0, 73 passed; Ruff phạm vi src/agent/api.py, src/agent/__init__.py, src/tools/__init__.py, scripts/run_parakeet_asr.py (bỏ qua B008 FastAPI có sẵn) exit 0; import smoke agent live/ASR exit 0.

## 2026-11-24 — Sửa routing chính sách và câu hội thoại trong agent live

Tái hiện live đã xác định hai nguyên nhân của câu từ chối:

- Luồng `LiveSystemAgent.act` chỉ prefetch `policy_search` cho topic `returns`; câu “bảo hành” có topic `warranty` nên không gọi công cụ này.
- Tool `live_backend` chỉ xuất `safe_evidence` cho quyết định `answerable`; quyết định `needs_clarification` có evidence BH-01/CL-04 vẫn bị chuyển thành danh sách chunk rỗng.
- Bộ nhận diện/kiểm phạm vi có từ hội thoại thiếu chuẩn hóa, nên “quy trình trả hàng”/“thời hạn bảo hành” có thể bị trừ chỗ sai và trở thành `EVIDENCE_INSUFFICIENT`.

Thay đổi trong lượt này:

- Mở rộng prefetch policy sang các topic chính sách công khai như `returns`, `warranty`, `payment`, `shipping`, `callback`, `opening`, `maintenance`, `fitting`, `room`, `water_choice`, `privacy`, `specifications`, `price`, `promotion`.
- Cho `live_backend` xuất evidence đã chiếu cho cả `answerable` và `needs_clarification`; không xuất evidence cho `abstain`/handoff và không thay đổi contract.
- Chuẩn hóa thêm cụm hội thoại (`tui/mình/mún/muốn/hỏi/về/quy/trình`) khi kiểm phạm vi.
- Bổ sung nhận diện `đổi hàng` thành yêu cầu quy trình đổi/trả và test regression.

File thay đổi: `src/agent/live_system.py`, `src/tools/live_backend.py`, `src/rag/policy.py`, `tests/test_live_agent_protocol.py`, `tests/rag/test_r4.py`, `docs/rag/PROGRESS.md`.

Kết quả kiểm tra:

- `pytest tests/test_live_agent_protocol.py tests/rag/test_r4.py -q --basetemp <thư mục mới> -p no:cacheprovider`: 80 passed trước khi thêm patch cuối.
- Test phản hồi mới sau patch: `test_warranty_policy_is_prefetched` và tham số `test_colloquial_return_request_phrasing`: 4 passed.
- Kiểm chứng phân loại trực tiếp 5 câu: `quy trình trả hàng` → `returns/return_request`; câu bảo hành đúng → `warranty/warranty`; hoàn tiền/điều kiện đổi trả → facet tương ứng.
- `git diff --check` trên 5 file code/test: exit 0.

Probe trực tiếp sau khi thay đổi code hiện bị guard `SERVICE_REINGEST_REQUIRED` với mọi câu. Đây không phải fallback sang lexical hay đáp án giả: service kiểm corpus/snapshot/code identity và chặn live nếu DB active chưa được reingest cho code mới. Không reset volume, không xóa Memory và không chạy ingest ghi DB trong lượt này.

Còn thiếu: reingest corpus bằng code mới vào database test/sổ DB phù hợp, rồi chạy lại service, provider Gemini và agent live end-to-end để xác nhận câu trả lời thật. Gate integrated/R8 vẫn chưa đạt. Commit đề xuất để người dùng tự thực hiện:
`fix(rag): prefetch warranty and normalize colloquial policy questions`.

## 2026-11-24 — TTS phản hồi và chuẩn hóa query LLM

Đã thêm adapter TTS tùy chọn ở `src/agent/tts.py`: lazy-load VieNeu, WAV mono
48 kHz, preset giọng tư vấn viên nam/nữ theo Bắc/Trung/Nam. API text/audio có
thể trả `tts_wav_base64`; lỗi TTS không làm mất câu trả lời text. Streamlit có
checkbox bật TTS và lựa chọn giới tính/vùng giọng. Cấu hình `TTS_ENABLED=true`
ở `.env`.

Trước classify policy, agent gọi provider LLM để chuẩn hóa lỗi gõ/viết tắt.
Output chỉ nhận JSON `{query: string}`, kiểm tra an toàn, giữ câu gốc trong
prompt; lỗi provider/JSON/PII thì fallback về câu gốc. Đây là bước hỗ trợ
retrieval, không được dùng để bịa SKU, giá, ngày hay thay evidence.

Kiểm tra: 15 test TTS/protocol/Streamlit passed; compileall file thay đổi exit 0;
`git diff --check` exit 0. Chưa chạy TTS model thật/provider thật; cần kiểm tra
manual một lượt sau khi cài đúng VieNeu/model cache.

## 2026-11-26 — Giao diện ghim log, định tuyến nhanh và cấu hình Render Free

Đã sửa `scripts/streamlit_app.py` để sidebar và cột log có vùng cuộn riêng trên desktop; mobile vẫn xếp dọc. Log hiển thị bốn metric theo đúng tên yêu cầu. API trả `call_brief_loading_ms` ở lượt đầu cuộc gọi `full`, từ đầu xử lý đến khi đọc history/facts xong; `chat_total_latency_ms` đo đến khi lưu câu trả lời text. `chat_ttft_ms` và `voice_ttfa_ms` giữ `null`/`chưa đo`: provider/API chưa stream token, TTS còn trả WAV hoàn chỉnh. Không gán thời gian hoàn tất cho TTFT/TTFA. Log phân biệt fast path với lượt có gọi model.

Cold start/latency: `src/agent/api.py` chuẩn bị schema lúc startup; `src/tools/live_backend.py` cache lần chuẩn bị schema thành công theo DSN trong tiến trình. `src/agent/live_system.py` bỏ lượt gọi LLM normalize khi câu đã rõ, trả trực tiếp câu chào/cảm ơn an toàn, đọc lại slot Memory rõ ràng, và tra giá/tồn kho theo SKU chính xác bằng business tool với ngày snapshot. Yêu cầu đổi ý, mâu thuẫn, ngoại lệ hoặc đa công cụ tiếp tục dùng agent đầy đủ. TTS mặc định tắt cho chat để lượt đầu không chờ tải model tiếng nói; người dùng vẫn bật được.

Host: thêm `render.yaml` cho **Streamlit frontend** trên Render Free, dependency riêng nhẹ, mật khẩu demo `WEB_ACCESS_PASSWORD` và `AVAILABLE_MODELS` để không cần đưa provider key lên frontend. `README.md` và `.env.example` mô tả chạy local/Render và điều kiện phải có FastAPI backend HTTPS + DB/model riêng. Render integration có sẵn để kết nối nhưng chưa được cài/kết nối trong phiên này; môi trường cũng không có Render CLI/API credential, nên chưa thể tạo service hay URL cloud. Chưa push/commit theo quy ước repo. Render Free frontend không phải bản full backend/RAG. Chưa có benchmark live DB/provider, kiểm trình duyệt desktop/mobile, hoặc đo TTFT/TTFA thật; chưa kết luận giảm latency p95 hay đạt gate M1/M2.

File thay đổi trong lượt này: `scripts/streamlit_app.py`, `src/agent/api.py`, `src/agent/live_system.py`, `src/tools/live_backend.py`, `tests/test_streamlit_voice.py`, `tests/test_live_agent_protocol.py`, `tests/test_live_graph.py`, `render.yaml`, `requirements-render-web.txt`, `.env.example`, `README.md`, `docs/rag/PROGRESS.md`. Working tree trước lượt này đã có nhiều thay đổi khác; giữ nguyên.

Kiểm tra: `.venv\Scripts\python.exe -m pytest tests/test_streamlit_voice.py tests/test_live_agent_protocol.py tests/test_live_graph.py -q --basetemp <UUID mới trong %TEMP%> -p no:cacheprovider` exit 0, 22 passed; gồm kiểm HTTPS cho backend từ xa. Ruff full cho frontend/test frontend exit 0; Ruff `--select F` cho code/test shared exit 0 (Ruff full shared còn lỗi style có trước lượt này); `compileall` phạm vi file sửa exit 0; parse `render.yaml` bằng PyYAML exit 0; `git diff --check` trên file sửa exit 0. Bằng chứng: output lệnh kiểm tra trong lượt làm việc này, chưa có artifact benchmark hoặc URL live. Bước tiếp: kết nối backend HTTPS có DB/RAG đã ingest, deploy Blueprint trong tài khoản Render, kiểm một lượt test thật, rồi làm luồng token/audio streaming và đo p50/p95 trên bộ eval riêng. Commit đề xuất để người dùng tự thực hiện: `feat(web): pin logs, expose honest latency metrics, add fast routing and Render frontend`.

## 2026-11-26 — C004 live history, typo query và latency theo sự kiện

Working tree trước lượt này sạch trên nhánh `main`. Đối chiếu PostgreSQL: C004 chưa có trong `live_customers`, chỉ có 1 cuộc gọi/3 lượt mới từ web, 0 fact; live catalog không có SKU giày. `data/telesale_cases_full.json` chứa 4 đối thoại D93, D94, D95, D293 nhưng không tự nhập vào live Memory. Vì vậy log `Call Brief · 2 lượt trước, 0 thông tin hồ sơ` chỉ phản ánh web, không phản ánh file.

Thêm `scripts/ingest_btc_history.py` để dry-run hoặc nhập riêng C004: 4 phiên/12 lượt lời thoại đã che số điện thoại/địa chỉ, ghi nguồn và SHA256, không nhập `entities`, note, nhãn scenario hay expected answer. UUID ổn định, `ON CONFLICT DO NOTHING`, từ chối phone/CRM mismatch. DB đã có CRM C004 và 4 phiên/12 lượt fixture; `_retrieve()` full trả 8 lượt gần nhất, có HikePro và không có phone/địa chỉ thô. Dữ liệu demo này không dùng làm benchmark độc lập. Không nhập SKU giày hoặc giả định giá snapshot tháng 10 là giá hiện tại.

`src/agent/live_system.py` mở rộng LLM normalize cho `cash trả hnang`/`thơi tiet hom nay ntn`, giữ identifier và số, không bịa thời tiết khi không có nguồn live; prompt dùng lịch sử theo thứ tự và yêu cầu xác nhận khi có nhiều mẫu giày. NativeToolModel dùng SSE để đo token chữ đầu của GPT/Gemini, có thể tắt bằng `LLM_STREAM_METRICS=false`. `src/agent/api.py` đo lúc WAV TTS hoàn chỉnh sẵn sàng làm Voice TTFA khi bật TTS. Call Brief Loading Time là thời gian đọc DB trên mỗi lượt full. Streamlit log hiển thị số đo hoặc `không áp dụng` cho fast path/TTS tắt. README và `.env.example` cập nhật.

Kiểm tra: dry-run C004 exit 0; `--apply` lần đầu exit 0/12 lượt, lần hai exit 0/0 lượt; DB read-only xác nhận 4 phiên/12 lượt. `pytest tests/test_btc_history_import.py tests/test_live_agent_protocol.py tests/test_streamlit_voice.py tests/test_live_graph.py tests/test_tts.py -q --basetemp <UUID mới trong %TEMP%> -p no:cacheprovider` exit 0, 32 passed, gồm đường dự phòng khi normalizer không kết nối được. Ruff `--select F`, `compileall`, `git diff --check` exit 0. SSE/TTFA chỉ kiểm bằng mock; lượt Gemini thật qua sandbox thất bại `WinError 10013` do quyền socket. Chưa đo TTFT/TTFA live hoặc xác nhận câu trả lời web sau sửa. Bước tiếp: restart FastAPI, kiểm web C004 và ghi metric live; cần giá giày hiện hành trước khi kết luận giá có thay đổi. File đổi: `scripts/ingest_btc_history.py`, `src/agent/live_system.py`, `src/agent/api.py`, `scripts/streamlit_app.py`, `.env.example`, `README.md`, `tests/test_btc_history_import.py`, `tests/test_live_agent_protocol.py`, `tests/test_live_graph.py`, `tests/test_streamlit_voice.py`, `tests/test_tts.py`, `docs/rag/PROGRESS.md`. Commit đề xuất: `feat(agent): import scoped BTC history and measure streamed latency`.
## 2026-11-26 — Query Processor ba nhánh, BTC full ingest và Working State live

Đã nối `src/agent/query_routing.py` vào `LiveSystemAgent`: một lượt provider Query
Processor nhận query đã che PII, active intent, slot phiên và các lượt gần đây;
trả JSON chuẩn hóa/viết lại/phân loại/route. Validator kiểm schema, PII, mã/số
gốc, mã/số bịa và yêu cầu nghiệp vụ; lỗi provider/JSON dùng câu gốc ở complex
path. Fast path gồm chào hỏi, slot đã biết, SKU tool trực tiếp và FAQ policy chỉ
khi có bằng chứng RAG được xác minh; complex path giữ agent/tool/RAG; out of scope
trả lời cố định. Không đưa nhãn đánh giá vào runtime.

`migrations/0007_live_btc_corpus.sql` thêm snapshot catalog và ID nguồn cho
history; giữ nguyên migration 0001–0006. `scripts/ingest_btc_all.py` nhập đủ 5
file `catalog/` vào PostgreSQL, 136 SKU (40 sản phẩm + 96 biến thể), 96 khách,
303 phiên/892 cặp lượt thoại đã lọc PII và 303 seed episodes trong namespace
live. 5 số điện thoại trùng mã khách được đánh dấu để không tự nối lịch sử.
Policy RAG active đã có 14 file/97 chunks/97 vector và hash khớp toàn bộ file
`policy/*.md`. Đã sửa policy classifier cho tiêu đề công khai "ngày nghỉ nội bộ"
và kiểm phạm vi "của shop"; giá sàn/nội bộ nhạy cảm vẫn bị chặn. Vì RAG
manifest gắn hash code, đã ingest dense lại sau sửa (corpus active
`c503431af06ddee63c204c7f3ae5f24c302ff5112205e4ff9d91d35747f4c5ee`).
`scripts.check_policy_lookup` qua `LiveTools.policy_search` trả `answerable`
với `LN-02` cho ngày nghỉ và `DT-03`, `CL-01` cho phí đổi hàng.
`LiveTools.customer_id`, endpoint `/context` và Call Brief cũng từ chối gắn
lịch sử/hồ sơ của số điện thoại có nhiều mã khách.
`scripts/check_btc_ingest.py`
đọc trạng thái DB. Giá, khuyến mãi và tồn kho trong catalog là snapshot lịch sử;
promotions.json lưu nguyên nguồn nhưng chưa được business tool dùng để tính giá.

`src/agent/live_memory.py` dùng MemoryRepository hiện có để mở/cập nhật
`memory.working_states` sau mỗi lượt `full`, đọc tối đa 5 episodic summaries đã
lọc và đóng cuộc gọi thành episode qua API `/call/end`. Streamlit gọi endpoint
khi bấm **Cuộc gọi mới**, log hiển thị Query Processor, path, tool, revision và
episode count. Baseline không đọc/ghi Memory xuyên cuộc gọi, vẫn dùng policy RAG.
Nếu đóng tab mà không bấm **Cuộc gọi mới**, lượt thoại vẫn ở `live_turns` nhưng
episode mới chưa được finalize. Không chuyển label/gold/entities của bộ đánh giá
thành profile fact; `memory.facts` của seed này còn trống.

Kiểm tra: `scripts.ingest_btc_all` dry-run exit 0 (5/136/96/303/892);
`--apply` exit 0 lần đầu (thêm 5 source, 130 SKU mới, 82 khách mới, 299 call,
880 turn vì dữ liệu sample/C004 đã có), lần hai exit 0 và mọi số added bằng 0.
`scripts.check_btc_ingest` exit 0: active policy 14/97/97, source hash khớp,
catalog 5/136, history 303/892, memory customers/episodes 96/303.
`scripts.probe_live_memory` exit 0 trên database riêng do probe tạo rồi dọn:
Working State revision 2, C004 đọc 4 episode cũ, sau đóng call thành 5,
số điện thoại chung đọc 0 episode và không nhận customer_id từ business tool;
graph fast path chạy với fake provider.
`pytest tests/test_query_routing.py tests/test_live_graph.py tests/test_live_agent_protocol.py tests/test_streamlit_voice.py tests/test_btc_history_import.py -q --basetemp <UUID riêng> -p no:cacheprovider`
exit 0, 35 passed trước hai sửa policy cuối; test route riêng sau sửa exit 0,
7 passed. `pytest tests/test_query_routing.py tests/rag/test_r4.py` trước sửa
scope cuối exit 0, 85 passed. Ruff `--select F` và `compileall` file thay đổi exit 0.
Sau sửa cuối: 36 test agent/UI/import/route passed; 20 RAG test chọn theo
policy scope/injection passed (58 deselected). `scripts.check_policy_lookup`
exit 0 với cả hai câu `answerable`; `scripts.check_btc_ingest` vẫn 14/97/97
policy active và 303/892 history. Chưa kiểm provider GPT/Gemini thật,
browser/microphone thật, hoặc đo p95/TTFT mới;
không dùng probe giả làm nghiệm thu live. Bước tiếp theo: restart API/Streamlit,
kiểm câu FAQ và C004 qua provider thật, ghi trace và đánh giá trên DB độc lập.
Đề xuất commit để người dùng tự thực hiện: `feat(agent): route queries and load full BTC demo memory`.
## 2026-11-27 — Tích hợp đề xuất sáu module vào live agent

Nhánh `main`; working tree đã có nhiều sửa đổi trước lượt này, gồm migration `0007` và các file ingest/Memory/query routing. Giữ graph LangGraph, FastAPI, PostgreSQL, RAG `src/rag/` và Memory hiện có; bảng trạng thái/giới hạn ở `docs/agent/M1_ARCHITECTURE_STATUS.md`.

Đã thêm `/sessions/start` với profile, Call Brief và lời chào; Streamlit mở session trước lượt đầu và hiển thị profile → brief → log. Query routing xét active intent; context prompt có giới hạn ký tự và chọn lượt/episode gần nhất. PII local che thêm email, địa chỉ có nhãn và số điện thoại đọc bằng chữ. API có lỗi có cấu trúc; handoff có ticket, queue, accept/resolve với `STAFF_API_TOKEN` riêng và `STAFF_UI_PASSWORD` trên Streamlit, chặn agent sau khi nhân viên nhận. Hai MCP server dùng backend live và ràng buộc đọc Memory theo `call_id`; graph vẫn gọi service trực tiếp. Migration `0008` thêm khóa idempotency cho đơn; API nhận `request_id` tùy chọn, Streamlit giữ khóa này để gửi lại cùng input sau lỗi, `LiveTools.order_create` trả lại đơn cũ khi cùng khóa/cùng dữ liệu. `init_live_db` gọi migration runner có checksum hiện có.

File liên quan: `src/agent/api.py`, `live_system.py`, `context_manager.py`, `errors.py`, `query_routing.py`, `src/memory/privacy.py`, `src/tools/live_backend.py`, `mcp_catalog_server.py`, `mcp_memory_server.py`, `scripts/streamlit_app.py`, `scripts/check_mcp.py`, `migrations/0008_live_order_idempotency.sql`, `docs/agent/M1_ARCHITECTURE_STATUS.md` và các test agent/UI liên quan. Các file query routing/live Memory đã có thay đổi từ trước; không quy toàn bộ thay đổi trong đó cho lượt này.

Kiểm tra đã chạy trước sửa cuối: `.venv\Scripts\python.exe -m pytest tests/test_agent_context_manager.py tests/test_query_routing.py tests/test_live_graph.py tests/test_live_agent_protocol.py tests/test_streamlit_voice.py -q --basetemp .pytest_tmp_arch_20261127_03 -p no:cacheprovider` exit 0, 38 passed; `.venv\Scripts\python.exe -m scripts.check_mcp` exit 0 (discovery/ping/contract rejection, không đọc DB live). `py_compile` trên file đã sửa lúc đó exit 0. Các sửa sau kiểm tra gồm migration/order idempotency và `request_id`, Call Brief MCP, lỗi DB có cấu trúc, token nhân viên riêng và Handoff Brief; chưa kiểm nghiệm lại các sửa này bằng DB/provider thật. Bằng chứng là output lệnh trong phiên này; không có benchmark hay browser acceptance mới.

Chưa đạt nghiệm thu M1: chưa có DB/provider/ASR thật cho thay đổi này, chưa có MCP client trong graph, token budget theo tokenizer, running summary, retry budget và bộ đánh giá M1 khóa. Handoff Brief trả đủ trường bắt buộc của schema nhưng tóm tắt mới dựa trên lượt gần nhất, chưa chấm chất lượng. Quyền nhân viên đã tách bằng `STAFF_API_TOKEN` và `STAFF_UI_PASSWORD`, chưa kiểm luồng live. Bước tiếp theo: chạy migration và probe order retry trên DB thử nghiệm riêng, kiểm luồng API/Streamlit/MCP với provider thật, rồi chạy bộ M1 khóa. Đề xuất commit để người dùng tự thực hiện: `feat(agent): add session brief, handoff workflow and order idempotency`.

## 2026-11-27 — Nối MCP vào đường live

Trạng thái: đã triển khai adapter và chuyển các thao tác Memory/catalog/CRM live sang MCP; chưa đạt cổng kiểm PostgreSQL thật. Giữ nguyên graph, service Memory, `LiveTools`, RAG `src/rag/`, migration runner và database người dùng. `baseline_no_memory` chỉ đọc lịch sử trong call hiện tại và không gọi Memory MCP.

File thay đổi trong bước này: `src/agent/mcp_gateway.py` (client stdio có lifecycle, timeout và lỗi disconnect), `src/agent/live_system.py`, `src/agent/api.py`, `src/tools/mcp_memory_server.py`, `src/tools/mcp_catalog_server.py`, `scripts/run_live_agent.py`, `scripts/check_mcp.py`, `scripts/streamlit_app.py`, `scripts/probe_mcp_live.py`, `tests/test_live_mcp.py`, `tests/test_live_graph.py`, `tests/test_live_agent_protocol.py`, `tests/test_streamlit_voice.py`, `tests/test_tts.py`, `README.md`, `docs/agent/M1_ARCHITECTURE_STATUS.md`. Nhiều file này đã có sửa đổi từ giai đoạn trước; không gộp chúng thành bằng chứng mới của MCP.

Kiểm tra: `.venv\Scripts\python.exe -m pytest tests/test_live_mcp.py tests/test_live_graph.py tests/test_live_agent_protocol.py tests/test_streamlit_voice.py tests/test_tts.py tests/test_agent_context_manager.py tests/test_query_routing.py -q --basetemp .pytest_tmp_mcp_20261127_06 -p no:cacheprovider` exit 0, 49 passed. `.venv\Scripts\python.exe -m scripts.check_mcp` exit 0: discovery và ping hai server stdio; không chứng minh DB read/write. `.venv\Scripts\ruff.exe check --select F` trên các file MCP/agent/test đã sửa exit 0; `compileall` exit 0; `git diff --check` exit 0. Bộ test fake kiểm baseline của graph và `/context`, ràng buộc danh tính, projection fact, timeout/disconnect và trace Memory. Không có số liệu latency hoặc nghiệm thu provider/browser/voice mới.

Probe `scripts.probe_mcp_live` tạo database riêng với tiền tố `btc_mcp_probe_`, chạy migration/fixture, kiểm MCP read/write, fact, catalog/inventory/CRM, sai customer, graph full/baseline và `live_turns.tool_trace`, rồi chỉ xóa database do probe tạo. Lần chạy hiện tại exit 1 với `psycopg.errors.ConnectionTimeout` đến `127.0.0.1:55432` trước khi tạo database; Docker daemon không chạy. Không xóa volume hay dữ liệu người dùng. Bước tiếp theo: bật PostgreSQL thử nghiệm và chạy `.venv\Scripts\python.exe -m scripts.probe_mcp_live` với `TEST_DATABASE_URL` chỉ tới server cho phép tạo database riêng, rồi kiểm API/Streamlit/provider thật và trace persisted. Đề xuất commit để người dùng tự thực hiện: `feat(agent): route live memory and catalog through MCP`.

## 2026-11-27 — Tải file âm thanh trên Streamlit và hướng dẫn eval M1

Trạng thái: đã thêm chọn thu âm hoặc tải WAV/MP3 trong khung giọng nói Streamlit; API chuẩn hóa MP3 thành WAV mono PCM16 16 kHz trước ASR, giới hạn 30 MB và MP3 tối đa 5 phút, giữ luồng WAV/thu âm hiện có. Cập nhật `scripts/streamlit_app.py`, `src/agent/api.py`, `README.md`, `docs/agent/M1_ARCHITECTURE_STATUS.md`, `docs/eval/M1_M2_EVAL_PLAN.md`; thêm `docs/eval/RUN_M1.md`. Không thay RAG/runtime Memory hay evaluator BTC.

Kiểm kê read-only trên checkout: `data/telesale_cases_full.json` có 303 dialogue/96 khách, 92 khách nhiều phiên và 54 khách có voice+chat theo nhãn; `catalog/products.json` có 136 SKU cha+biến thể phân biệt; public sample có 7 scenario, 6 ca đa phiên, 3 ca khó, 39 lượt khách. `soundfile.info` đọc được 23 file `Dxx_total.mp3`, tổng 909,2 giây (15,15 phút); `asr/ground_truth.json` có 4 BTC gold và `asr/audio/` không có file. Kiểm kê hoàn tất exit 0; chưa chạy ASR/model/provider, DB, browser hoặc eval live. Không chạy pytest theo phạm vi yêu cầu lượt này. Vì thiếu audio ≥40 cuộc/≥60 phút, frozen ≥20+5, gold/trace live và 100 lượt đo, hướng dẫn giữ các ô nghiệm thu M1 chưa đánh dấu.

Bằng chứng: số đếm đọc từ file/metadata và `soundfile.info` trong phiên này; tài liệu [`docs/eval/RUN_M1.md`](../eval/RUN_M1.md) ghi ngưỡng, trạng thái và lệnh có sẵn. Hướng dẫn không dùng `scripts.ingest_btc_all --apply` trên DB eval vì lệnh này nhập cả lịch sử demo; runner còn cần cơ chế nạp catalog/CRM và seed_history riêng để tránh rò frozen scenario. Bước tiếp theo: chạy Streamlit/API trên môi trường có ASR và kiểm upload WAV/MP3; bổ sung audio/gold, khóa scenarios, dựng runner live xuất BTC TraceLog, chạy paired full/baseline trên DB eval cô lập rồi chấm evaluator BTC. Đề xuất commit để người dùng tự thực hiện: `feat(ui): add audio upload and document M1 evaluation`.

## 2026-11-28 — Kiểm định split, lịch sử Dev và chuẩn bị eval M1

Trạng thái: đã kiểm định split hiện có, không chia lại. Báo cáo `reports/dataset/post_split_validation.{json,md}` ghi Dev 183 hội thoại/57 khách và Test 120/39; hash, phân hoạch, danh tính/số điện thoại/dialogue không giao nhau và thứ tự phiên trong trajectory đều đạt. 23 tệp audio đọc được, tổng 15,15 phút, metadata khớp 23/23 transcript; chưa đối chiếu nội dung bằng nghe. Persona trong transcript chưa có nhãn. Test có 37 khách nhiều phiên nhưng chỉ 39 nhóm khách, chưa đủ 40 scenario độc lập cho M2.

Đã bổ sung `scripts/validate_post_split.py`, `scripts/ingest_history.py`, `scripts/check_dev_history.py`, `eval/build_scenarios.py`, `eval/freeze_scenarios.py`, `eval/seed_identity.py`, `eval/run_eval.py`, `src/agent/api.py`, `tests/test_prepare_m1_dataset.py` và hướng dẫn `docs/eval/RUN_M1.md`. Dev history dry-run dựng 57 hồ sơ CRM/Memory customer và 183 episode theo thời gian, 0 profile fact chưa được xác minh; có kiểm hash nguồn/Dev-only và khóa idempotency. `test_set/m1_candidates/` có 25 scenario theo khách, gồm 5 hard, nhưng 71 call còn thiếu gold/nhãn và replay review nên chưa tạo `m1_frozen`. Runner nhận thư mục BTC tùy chọn, buộc hai DB eval mới cô lập, chỉ seed identity, xây Memory qua lượt agent, hỗ trợ full/baseline và xuất BTC TraceLog sau annotation độc lập. Chặn chấm chính thức khi ngày lịch sử của scenario chưa được áp dụng vào business tools/RAG.

Kiểm tra: `scripts.validate_post_split` exit 0; `scripts.ingest_history --input data/splits/dev.json --dry-run` exit 0; `eval.build_scenarios --input data/splits/test.json --level m1` exit 0; `eval.freeze_scenarios` exit 1 đúng cổng review; pytest phạm vi dataset/history/MCP/API/graph/trace export exit 0, 42 passed (thư mục `--basetemp` riêng). Bằng chứng chi tiết: `reports/dataset/post_split_validation.md`, `reports/dataset/scenario_coverage.md`, `reports/dataset/m1_runner_readiness.md`. Chưa chạy `--apply`, PostgreSQL/MCP Call Brief thật, public smoke hoặc full eval: `DATABASE_URL` chưa đặt và Docker daemon không hoạt động. Bước tiếp theo: reviewer duyệt gold/persona/replay, cấp DB Dev và hai DB eval riêng để kiểm apply/idempotency/Call Brief/smoke; bổ sung xử lý ngày scenario trước khi chấm. Đề xuất commit để người dùng tự thực hiện: `feat(eval): validate split and prepare isolated M1 evaluation`.

## 2026-11-28 - PostgreSQL verification and GPT-5 nano M1 smoke

Status: isolated PostgreSQL Dev ingestion and a paired public smoke are complete; official M1 scoring remains blocked by unreviewed frozen scenarios, missing audio/gold and historical-date support. Existing user database was not reset or modified. Dev DB imported 57 profiles, 183 episodes, 183 calls and 543 turns; second apply added zero. `scripts.check_dev_history` confirmed no Test history and retrieved a real MCP Call Brief. Evidence: `reports/eval/m1-prep-20261128-741dc306/` and `reports/dataset/m1_runner_readiness.md`.

Files changed for model selection/eval: `scripts/streamlit_app.py` (separate gpt-6-luna and gpt-5-nano choices), `src/agent/api.py`, `src/agent/live_system.py` (validated per-turn model_id), `eval/run_eval.py` (recorded 420-second default request timeout), `tests/test_streamlit_voice.py`, `docs/eval/RUN_M1.md`, and the smoke helper/report artifacts. `src/memory/privacy.py` was also corrected during DB preparation so policy terms such as generic delivery-address mentions do not trigger false PII blocking; RAG dense ingest then succeeded in both eval DBs.

Checks: real gpt-5-nano Responses API probe HTTP 200; targeted pytest 26 passed, exit 0; py_compile exit 0; Ruff F exit 0; git diff --check exit 0. Paired smoke `public-smoke-gpt5nano-long-20261128-741dc306` exited 0 with 2/2 turns per arm and no runner errors. Full call 2 had prior-call summary while Baseline did not. See `reports/eval/public-smoke-gpt5nano-long-20261128-741dc306/smoke_summary.md` for real latency: all four turns exceed the M1 TTFT/total targets. Run remains `needs_annotation` and cannot be scored as M1. A prior 120-second timeout run is preserved as `needs_reconciliation`, not resumed.

Next: independent review and freeze of 20 regular plus 5 hard scenarios, scenario-date handling in tools/RAG, missing audio/gold, reviewed BTC trace annotations, and at least 100 measured turns after warm-up. Suggested commit for the user: `feat(eval): add GPT-5 nano selection and record M1 smoke`.

## 2026-11-28 - M1 submission gate recheck

User requested an immediate M1 result. Rechecked the live paired GPT-5 nano smoke and current dataset instead of treating the earlier smoke as official scoring. `scripts.validate_post_split` exited 0 (Dev 183, Test 120, 23 audio files, zero file errors). `eval.freeze_scenarios` exited 1 at unreviewed `M1-DRAFT-C002`; no frozen manifest exists. Existing paired smoke has 2/2 turns in each arm and no runner errors, with Full call 2 showing prior-call summary and Baseline call 2 lacking it. All four observed TTFT and total latencies exceed the M1 per-turn target values; n=2/arm cannot establish p95. No independently reviewed RQR/CCR/TSR/HR or ASR Entity Accuracy can be calculated from these traces.

Added `reports/eval/M1_SUBMISSION_STATUS_20261128.md` and linked it from `docs/eval/RUN_M1.md`. This is a submission-ready status report with real evidence and explicit unscored metrics, not a fabricated M1 score. No DB mutation, training, or expensive full evaluation was performed in this recheck. Next: independent 25-scenario review/freeze, more audio/gold, scenario-date propagation, and measured paired official run. Suggested commit for the user: `docs(eval): report verified M1 smoke and remaining gates`.
