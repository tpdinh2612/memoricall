# Hướng dẫn chạy đánh giá M1

Kiểm kê dữ liệu cập nhật ngày 28/11/2026 trên checkout hiện tại. Đây là hướng dẫn chuẩn bị và chạy **eval live**; các số đếm dataset bên dưới không phải điểm M1. Giữ `policy/` là corpus RAG; transcript, gold, nhãn scenario và `rag/qa_labeled.json` chỉ phục vụ dữ liệu/đánh giá.

## 1. Xác nhận dataset trước khi khóa bài

Nguồn ngưỡng: [`đề bài.md`](../../đề%20bài.md) mục C.1/C.4 và [`data/btc/DIEU-CHINH-DE.md`](../../data/btc/DIEU-CHINH-DE.md) mục 1/8. Đếm theo file hiện có; audio được đọc thực bằng `soundfile.info`, không cộng các đoạn `Dxx_1.mp3` với `Dxx_total.mp3` để tránh đếm đôi.

| Điều kiện M1 | Ngưỡng | Hiện có | Kết luận |
| --- | ---: | ---: | --- |
| Transcript hội thoại | ≥120 | 303 nguồn = 303 clean; Dev 183, Test 120 | Đủ số lượng. `session_num` được đánh theo từng `scenario_ref`; kiểm tra hậu split đạt. |
| Khách đa phiên | ≥30 | 92 khách có ≥2 `session_num` khác nhau | Đủ theo nhãn transcript; cần kiểm tính nhất quán identity. |
| Khách voice + chat | ≥10 | 54 khách có cả hai nhãn `modality` | Đủ theo metadata; nhãn voice không chứng minh có audio. |
| Giọng vùng miền | ≥2 miền | 3 nhãn vùng Bắc/Trung/Nam trong transcript | Chưa xác nhận giọng của audio tương ứng và split kiểm thử. |
| Catalog | >30 SKU | 136 mã phân biệt: 40 SKU cha + 96 biến thể | Đủ; giữ định nghĩa SKU này trong báo cáo. |
| Persona | ≥3 loại M1 | Public sample có do dự hỏi người nhà, so giá, đổi size | Có ví dụ, nhưng chưa khóa bộ scenario và coverage persona. |
| Cuộc có audio | ≥40 | 23 file `Dxx_total.mp3` đọc được | Thiếu ít nhất 17 cuộc. |
| Tổng audio | ≥60 phút | 909,2 giây = 15,15 phút | Thiếu ít nhất 44,85 phút. |
| ASR BTC + team | BTC 12 hội thoại (~12 phút, 4 nhiễu) **cộng** ≥20 file team có gold | `asr/ground_truth.json` công khai 4 BTC; `asr/audio/` không có file. 23 MP3 team có metadata, chưa có run ASR/gold pairing được kiểm | Chưa đủ đầu vào để báo WER/CER/Entity Accuracy M1. |
| Scenario nhiều phiên | ≥20, mỗi ca 2–3 call | 25 bản nháp từ Test; `test_set/public_sample` có 6 ca 2–3 call | Đủ số bản nháp, chưa duyệt gold/replay và chưa khóa. |
| Scenario khó | ≥5 | 5 bản nháp khó từ Test; public sample có 3 ca | Đủ số bản nháp, chưa kiểm nhãn hard/gold và chưa khóa. |
| Lượt để đo latency | ≥100 lượt sau 3 warm-up | Public sample có 39 lượt khách | Chưa đủ mẫu latency. |

**Kết luận hiện tại: chưa thể đánh dấu “dataset đủ tất cả ngưỡng M1”.** Kiểm tra hậu split 28/11/2026 xác nhận 303 hội thoại clean/96 khách, 0 bản cách ly, Dev 183 hội thoại/57 khách và Test 120 hội thoại/39 khách. Hai nhánh không trùng khách, số điện thoại hoặc ID hội thoại; thứ tự phiên đúng trong từng chuỗi `scenario_ref`. Test có 37 khách đa phiên, 23 khách voice + chat. Có 25 scenario M1 dạng **draft** (20 thường, 5 khó), chưa có gold được duyệt. Audio, bộ scenario khóa, gold ASR và mẫu latency còn thiếu. Xem [`post_split_validation.md`](../../reports/dataset/post_split_validation.md), [`scenario_coverage.md`](../../reports/dataset/scenario_coverage.md) và split manifest. `fixtures/scenario_authoring/` không được cộng vào frozen M1.

## 2. Chuẩn bị chạy trên database đánh giá riêng

Mở PowerShell tại root repo; dùng `.venv\Scripts\python.exe`. Mỗi khối dưới đây là lệnh cho một lần chạy. Không dùng database/volume khách hàng, không reset hay xóa Memory hiện có. Đặt `DATABASE_URL` trong **chính terminal** chạy migration/ingest/runner, trỏ tới database đánh giá do nhóm sở hữu; không ghi DSN hoặc API key vào báo cáo.

```powershell
git status --short
```

```powershell
Get-FileHash 'đề bài.md','data/btc/DIEU-CHINH-DE.md','schemas/trace_log.schema.json','schemas/tools.schema.json','eval/reference_eval.py' -Algorithm SHA256
```

`schemas/trace_log.schema.json` và `data/btc/schemas/trace_log.schema.json` đang cùng hash, nhưng `eval/reference_eval.py` khác `data/btc/reference_eval (2).py`. Chốt bản evaluator BTC chính thức và ghi hash **trước** khi chạy; không sửa evaluator để tăng điểm. Ghi thêm hash frozen scenarios, gold, catalog, policy, model/config, git commit và dirty diff vào manifest run.

Sau khi tạo database đánh giá riêng và đặt `DATABASE_URL`, chuẩn bị schema theo [README](../../README.md):

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py migrate
```

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py ingest --dense
```

Lệnh ingest RAG cần model dense đã cài/cached theo hướng dẫn RAG; nếu chưa có, dừng ở cổng chuẩn bị dữ liệu, không fallback âm thầm. **Không chạy `scripts.ingest_btc_all --apply` trên DB eval:** lệnh đó nhập cả 303 hội thoại/lịch sử demo vào Memory và `live_calls`, có thể làm rò ngữ cảnh frozen vào Full. Dùng `scripts.ingest_eval_catalog` để nạp catalog vào hai DB eval và `eval.seed_identity` để nạp đúng danh tính của scenario, không nạp transcript Test.

MCP và API cần dependency tương ứng; `scripts.check_mcp` chỉ chứng minh server discovery/ping, không chứng minh read/write PostgreSQL:

```powershell
.venv\Scripts\python.exe -m scripts.check_mcp
```

Muốn xem luồng thủ công, mở API và Streamlit ở **hai terminal riêng** theo README. Trong khung giọng nói chọn **Thu âm** hoặc **Tải tệp WAV/MP3**; MP3 được backend giải mã thành WAV 16 kHz trước ASR. Backend cần extra ASR (`soundfile`, `scipy`) cho MP3; file tối đa 30 MB và MP3 tối đa 5 phút. Mỗi upload được xử lý như **một lượt khách**: khi thử file trong `results/`, chọn đoạn khách `Dxx_n.mp3`, không đưa `Dxx_total.mp3` (cả hai người nói) làm một lượt chat. Lượt thủ công này là smoke check, **không** tạo cặp trace đủ điều kiện chấm M1.

## 3. Khóa kịch bản và ASR gold

1. Tạo `test_set/m1_frozen/` gồm ít nhất 20 scenario đa phiên (mỗi scenario 2–3 call) và thêm ít nhất 5 ca khó. Mỗi call phải có `customer_turns`, `success_if`, fact cần mang sang, fact không được hỏi lại và ground truth để kiểm claim; tham khảo [`scenario_format.md`](../../data/btc/schemas/scenario_format.md) và public sample. Không lấy 303 transcript làm 303 scenario: transcript chưa có đầy đủ nhãn chấm.
2. Dev/Test đã tách theo khách và số điện thoại. Các số phiên lặp giữa kịch bản của cùng khách là hợp lệ; chỉ chọn các call có cùng `scenario_ref` gốc cho một scenario eval. Kiểm identity, ngày hiệu lực và SHA256 trước khi khóa; không đổi `success_if`, `must_carry_over` hay gold sau khi xem kết quả.
3. Bổ sung audio để đạt cả **40 cuộc và 60 phút**; ghi manifest ID ↔ file ↔ customer/call ↔ kênh/vùng ↔ transcript gold ↔ duration/noise ↔ quyền sử dụng ↔ hash. Giữ MP3 gốc; nếu benchmark yêu cầu WAV/FLAC thì tạo bản chuyển đổi có log/hash riêng, không thay file gốc.
4. ASR BTC: chỉ chấm đủ 12 khi BTC cấp audio và gold tương ứng; 4 gold công khai hiện chưa có audio. ASR team: khóa ít nhất 20 file có gold độc lập, so ID và thời lượng. Không dùng ASR prediction làm gold. `scripts/run_parakeet_asr.py` hiện chỉ tìm `Dxx.wav/flac` theo 4 ID trong `asr/ground_truth.json`; **chưa** chạy được bộ team 20 file hoặc 12 BTC chỉ bằng một lệnh hiện tại.

## 4. Chạy Full và baseline trên cùng bộ frozen

Runner `eval.run_eval` gọi **FastAPI thật** trên hai instance/DB eval khác nhau, kiểm fingerprint DB và catalog, ghi từng lượt vào `*.raw.jsonl` cùng journal để resume an toàn. Raw trace còn thiếu nhãn câu hỏi/claim/fact dùng thật và TTFT trên nhánh không streaming, nên **chưa phải BTC TraceLog đủ điều kiện chấm**. Khi một request đã gửi nhưng chưa có kết quả trong journal, runner dừng để đối chiếu DB trước khi resume; không tự gửi lại một tool có side effect. Không dùng `eval/runs/full.jsonl`, `eval/runs/baseline.jsonl` hoặc fixture cũ làm kết quả mới.

Runner cần làm đúng các bước sau:

1. Chạy từng scenario theo thứ tự `call_1 → call_2 → call_3`, một `call_id` mới cho mỗi call, cùng identity đã khóa. Đóng call để episodic Memory được finalize.
2. Chạy `full` và `baseline_no_memory` trên **hai database/namespace eval cô lập** được nạp từ cùng snapshot; giữ model, tham số, corpus RAG, catalog, input, ngày và điều kiện mạng giống nhau. Baseline chỉ tắt Memory xuyên phiên, RAG và business tools vẫn bật.
3. Mỗi lượt ghi `scenario_id`, `call`, `turn`, input, output, `questions`, `facts_used`, `claims`, tool calls tên BTC dạng dotted, latency và lỗi/timeout theo schema. Có mapping rõ từ tên tool nội bộ (`catalog_search`, `order_create`, …) sang schema BTC. Chỉ ghi fact thật sự được dùng **đúng giá trị**, không điền key cho đủ chỉ số; audit claim và câu hỏi trên mẫu trace gốc.
4. Lưu `reports/eval/<run-id>/manifest.json`, `full.jsonl`, `baseline_no_memory.jsonl`, `coverage.json`, `latency.json`, `error_cases.csv`. Manifest ghi expected/actual/skip/error, backend/provider/model, hash, phần cứng, thời điểm và chính sách timeout. Thiếu lượt phải nằm trong mẫu số và có lý do.

Khi hai JSONL **đã có và được kiểm đúng schema/coverage**, dùng evaluator đã khóa (thay `runId` bằng ID run thực):

```powershell
$runId = 'm1-YYYYMMDD-01'
```

```powershell
$reportDir = Join-Path 'reports/eval' $runId
```

```powershell
.venv\Scripts\python.exe eval/reference_eval.py --scenarios test_set/m1_frozen --trace "$reportDir/full.jsonl" --baseline "$reportDir/baseline_no_memory.jsonl" --out "$reportDir/reference_score.json"
```

Lệnh scorer **chỉ chấm trace đã có**; nó không chạy agent và không tự kiểm mọi giá trị claim/fact. Không diễn giải điểm khi thiếu `questions`, `facts_used`, `claims`, tool mapping hoặc coverage.

## 5. Đọc chỉ số và đo latency đúng nghĩa

| Chỉ số | Mẫu số và kiểm bổ sung | Mốc M1 |
| --- | --- | --- |
| RQR | Câu hỏi thừa / tổng câu hỏi agent; câu xác nhận lần 2 của cùng slot trong call tính thừa. Đối chiếu `questions` với hội thoại. | `full` giảm ≥40% tương đối so baseline; baseline = 0 thì ghi N/A. |
| CCR | Fact từ call trước được **dùng đúng giá trị/thời điểm** / fact bắt buộc mang sang. `reference_eval.py` chủ yếu nhận key trong `facts_used`, nên kiểm tay giá trị và thời điểm trước khi công bố. | Báo `n/N` cho cả hai cấu hình và ca khó. |
| TSR | Scenario đạt toàn bộ `success_if` / tổng scenario khóa; báo riêng hard TSR. | Full ≥70%. |
| HR | Claim sai / claim kiểm chứng được; phân riêng giá/khuyến mãi, chính sách, claim thiếu nguồn và guardrail. Audit `claims` với catalog/policy tại ngày call. | HR giá/khuyến mãi ≤5%. |
| WER/CER và Entity Accuracy | ASR prediction so gold theo quy tắc chuẩn hóa BTC; entity số tiền/số điện thoại exact match sau ITN. Báo n file, n entity, clean/noisy, missing/error. | BTC 12 khi được cấp **cộng** ≥20 file team có gold; không lấy 23 MP3 chưa ghép gold làm kết quả. |

Đo Call Brief từ **nhận diện số điện thoại ở đầu call** đến brief sẵn dùng (≤5 giây); TTFT từ request chat tại backend đến **token trả lời đầu** (p95 ≤3 giây); Total đến token cuối (p95 ≤8 giây). Chạy ít nhất 100 lượt sau 3 warm-up trên cùng phần cứng/model, báo p50/p95/max, số mẫu và timeout theo [`hướng dẫn latency`](../../eval/huong-dan-do-latency.md). ASR file offline ghi thời gian riêng. `call_brief_loading_ms` hiện là thời gian retrieve trong lượt, chưa thay cho mốc đầu call; fast path không stream token nên không tự coi giá trị TTFT trống là 0. Cần bổ sung đo/trace chuẩn trước khi tuyên bố đạt ngưỡng.

## Trạng thái checklist

- [ ] **Dataset đủ M1:** chưa; thiếu audio, frozen scenarios, BTC audio/gold và coverage latency.
- [ ] **Khóa ≥20 multi-session + ≥5 hard:** đã có 25 bản nháp trong `test_set/m1_candidates/`; chưa duyệt gold, conditional replay và chưa có `test_set/m1_frozen`.
- [ ] **Chạy Full vs baseline:** đã có runner raw live và cơ chế kiểm hai DB; chưa chạy vì DB hiện không kết nối được và trace chưa được annotate.
- [ ] **Đo RQR, CCR, TSR, HR, Entity Accuracy:** scorer BTC có sẵn, nhưng chưa có paired trace/gold đủ; phải audit giá trị fact/claim.
- [ ] **Đo Call Brief, TTFT, Total:** một số mốc có trong API, chưa đủ định nghĩa và ≥100 lượt để nghiệm thu.

Chỉ đánh dấu ô khi có artifact, lệnh chạy/exit code và coverage tương ứng. Sau round0, M1 còn yêu cầu ít nhất hai nguồn feedback, một cơ chế cải tiến được duyệt và round1 trên **cùng** frozen set; xem [`M1_M2_EVAL_PLAN.md`](M1_M2_EVAL_PLAN.md).

## 6. Lệnh pipeline đã triển khai (PowerShell)

Chạy từ root repo với `.venv\Scripts\python.exe`. Các lệnh `--apply` cần `DATABASE_URL` trong **chính terminal đang dùng**, trỏ tới DB riêng do nhóm sở hữu. Các lệnh đã kiểm ở checkout hiện tại: hậu split, Dev dry-run, dựng draft, seed identity dry-run và pytest; lệnh ghi DB cần kiểm tiếp trên PostgreSQL thật.

```powershell
.venv\Scripts\python.exe -m scripts.validate_post_split
```

```powershell
Get-FileHash data/splits/dev.json,data/splits/test.json,data/splits/split_manifest.json -Algorithm SHA256
```

```powershell
.venv\Scripts\python.exe -m scripts.ingest_history --input data/splits/dev.json --dry-run
```

Lệnh kiểm tra hậu split ghi `reports/dataset/post_split_validation.{json,md}`; không tạo lại split. Sau khi tạo **DB Dev riêng** và đặt `DATABASE_URL` tới DB đó, chạy:

```powershell
.venv\Scripts\python.exe -m scripts.ingest_history --input data/splits/dev.json --apply
```

CLI ingest chỉ nhận Dev có hash khớp split manifest, dùng lại `SeedStore` và importer live hiện có, từ chối DB chứa history Test. Nó tạo episodic summary từ lời thoại đã lọc PII. **Profile facts = 0**: transcript chưa đủ xác minh để tự động ghi fact bền vững; không suy diễn gold/entity của agent gốc thành fact khách. Kiểm idempotency và Call Brief trên PostgreSQL thật trước khi dùng demo.

Khi áp dụng thành công, `memory.customers` sẽ nhận 57 hồ sơ Dev từ CRM, `memory.episodes` sẽ nhận 183 phiên đã lọc; các cuộc cùng ngày có thứ tự thời gian xác định. Chạy lại chính lệnh `--apply` trên DB Dev đó: `memory_seed` phải là `duplicate`, các trường `*_added` phải bằng 0. Sau đó kiểm số lượng, sự vắng mặt của Test và Call Brief qua MCP trên một khách Dev được chọn tự động:

```powershell
.venv\Scripts\python.exe -m scripts.check_dev_history
```

Nếu không có PostgreSQL/MCP đang chạy, chưa thể coi bước `--apply`, idempotency hay Call Brief là đã xác minh. Không dùng DB Dev cho eval.

```powershell
.venv\Scripts\python.exe -m eval.build_scenarios --input data/splits/test.json --level m1
```

Lệnh này tạo `test_set/m1_candidates/` và `reports/dataset/scenario_coverage.json`; không tạo frozen set. Người duyệt phải kiểm từng lượt khách có thể phát lại độc lập, bổ sung phản hồi có điều kiện khi cần, xác minh `facts_established`, `must_carry_over`, `must_not_ask`, `success_if`, tool args và claim sources tại ngày call. Một lượt phụ thuộc lời agent có thể dùng `{"if_agent_contains":"cụm đã duyệt","text":"lượt khách khi khớp","else_text":"lượt khách còn lại"}`; thiếu nhánh phù hợp runner sẽ dừng. Ghi `review_status: "approved"`, `reviewed_by`, `replay_reviewed: true` và `ground_truth_facts` ở các call sau khi duyệt. Khi đã đủ, khóa bằng:

```powershell
.venv\Scripts\python.exe -m eval.freeze_scenarios --apply
```

Lệnh freeze kiểm nguồn Test, số lượng, nhãn và chỉ tạo `test_set/m1_frozen/` một lần; không ghi đè gold đã khóa. Test hiện có 39 khách riêng, vì vậy chưa đủ 40 customer-disjoint scenario M2.

Trước khi thêm `--apply`, dùng `.venv\Scripts\python.exe -m eval.freeze_scenarios` để kiểm nhãn. Checkout hiện tại phải **từ chối** vì 25 draft chưa có `persona`, `facts_established`, `must_carry_over`, `must_not_ask`, `success_if`, `ground_truth_facts` và xác nhận replay đã duyệt. Không tự điền nhãn để qua cổng này.

### Public sample: smoke run

Tạo **hai DB eval mới, riêng biệt**. Ở mỗi terminal DB, đặt `DATABASE_URL` tương ứng; chạy các lệnh sau. Không nạp transcript hoặc Dev history. Lệnh `seed_identity` chỉ ghi danh tính, không ghi phiên cũ hay gold:

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py migrate
```

```powershell
.venv\Scripts\python.exe -m scripts.ingest_eval_catalog --apply
```

```powershell
.venv\Scripts\python.exe -m eval.seed_identity --dataset test_set/public_sample --smoke --apply
```

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py ingest --dense
```

Mở hai API với cùng model/provider và `AGENT_API_TOKEN`, mỗi API giữ `DATABASE_URL` của DB mình. Ví dụ ở terminal Baseline và Full tương ứng:

```powershell
.venv\Scripts\python.exe -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8001
```

```powershell
.venv\Scripts\python.exe -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8002
```

Trong terminal runner, đặt `EVAL_BASELINE_URL`, `EVAL_FULL_URL` và `AGENT_API_TOKEN` như bên dưới, rồi chạy:

```powershell
.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/public_sample --configs baseline_no_memory full --smoke --round 0 --run-id public-sample-smoke-01
```

`--smoke` cho phép 7 scenario public chưa khóa và chỉ xuất raw trace; `--score-only` từ chối smoke. Runner từ chối hai API cùng DB, snapshot catalog khác nhau hoặc DB có sẵn call/turn/history. Cần kiểm API và PostgreSQL thật trước khi xem đây là smoke run đã thực thi.

### Team M1: frozen run

Với **mỗi** DB eval mới (Full và Baseline), đặt `DATABASE_URL` riêng trong terminal của DB đó, rồi chạy các lệnh sau. Không nạp Dev history hoặc Test transcript vào DB eval:

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py migrate
```

```powershell
.venv\Scripts\python.exe -m scripts.ingest_eval_catalog --apply
```

```powershell
.venv\Scripts\python.exe -m eval.seed_identity --dataset test_set/m1_frozen --apply
```

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py ingest --dense
```

Mở hai FastAPI instance ở hai terminal riêng, mỗi terminal có `DATABASE_URL` của arm tương ứng và cùng provider/model/API token. Cấu hình URL và token trong terminal runner:

```powershell
$env:EVAL_BASELINE_URL = 'http://127.0.0.1:8001'
$env:EVAL_FULL_URL = 'http://127.0.0.1:8002'
$env:AGENT_API_TOKEN = '<token chung cho hai API>'
```

```powershell
.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --configs baseline_no_memory full --round 0 --run-id m1-round0-01
```

Runner ghi `reports/eval/m1-round0-01/` và chỉ chạy khi có ít nhất 20 scenario thường + 5 hard đã duyệt; hai API phải có DB khác nhau, catalog và corpus RAG dense giống nhau, cùng model/provider và DB chưa có call/history. Nếu ngắt giữa một request và kết quả, kiểm trạng thái DB trước khi dùng `--resume`.

Sau run, reviewer tạo `reports/eval/m1-round0-01/annotations/full.jsonl` và `baseline_no_memory.jsonl`: mỗi dòng cùng khóa `config, scenario_id, call, turn` với raw trace, có `annotation_reviewed_by`, mảng `questions`, `facts_used`, `claims` đã kiểm độc lập; thêm `memory_writes` nếu call có `memory_expectation`. Nếu raw thiếu TTFT hoặc Total, thêm số đo thật `ttft_ms`/`total_ms` và trường `ttft_ms_evidence`/`total_ms_evidence` chỉ ra log đo token. Không điền mảng rỗng cho lượt thực sự có câu hỏi, fact hay claim. Xuất BTC TraceLog và kiểm schema bằng:

```powershell
.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1-round0-01 --export-reviewed
```

Lệnh này từ chối thiếu annotation, thiếu mốc đo hoặc ghi đè trace đã xuất. Sau khi rà lại hai file `full.jsonl`, `baseline_no_memory.jsonl`, chạy:

```powershell
.venv\Scripts\python.exe -m eval.run_eval --dataset test_set/m1_frozen --run-id m1-round0-01 --score-only
```

Lệnh cuối kiểm schema/coverage rồi gọi `eval/reference_eval.py` nguyên bản. **Cổng thời gian còn mở:** backend live hiện dùng ngày máy cho policy, giá và tồn kho; scenario lịch sử có `call_date` khác hôm chạy. Runner tính cả `days_later`, ghi các ngày lệch vào manifest và chặn `--score-only` tới khi business tools/RAG nhận đúng ngày scenario cùng snapshot hiệu lực. Hiện không có frozen set hoặc điểm M1 chính thức. PostgreSQL đã kết nối được và Dev history đã được kiểm trên DB riêng; xem phần cập nhật bên dưới.

### Kiểm tra tích hợp đã chạy

```powershell
$btcPytestTemp = Join-Path $env:TEMP ('btc-m1-' + [guid]::NewGuid().ToString('N'))
```

```powershell
.venv\Scripts\python.exe -m pytest -q tests/test_prepare_m1_dataset.py tests/test_btc_history_import.py tests/test_live_mcp.py tests/test_live_agent_protocol.py tests/test_live_graph.py --basetemp $btcPytestTemp
```

Lần chạy local: 42 test qua. Kết quả này kiểm logic split, draft, scope Dev, xuất trace đã duyệt, MCP fake và graph/API ở phạm vi test; nó không thay cho DB thật, provider, audio hay public smoke. Trạng thái runner và cổng còn mở được ghi tại [`m1_runner_readiness.md`](../../reports/dataset/m1_runner_readiness.md).

## Cập nhật thực thi 28/11/2026: PostgreSQL và GPT-5 nano

- `.env` đã trỏ tới PostgreSQL đang chạy. Chỉ dùng các database đánh giá riêng ghi trong [`dbs.json`](../../reports/eval/m1-prep-20261128-741dc306/dbs.json); không chạy eval trên DB `telesale_memory` hiện có.
- Dev history đã nhập trên DB Dev riêng: 57 hồ sơ, 183 episode, 183 call, 543 lượt. Chạy lại `scripts.ingest_history --apply` thêm 0 bản ghi; `scripts.check_dev_history` xác nhận không có Test history và lấy Call Brief qua MCP. Log nằm trong thư mục [`m1-prep-20261128-741dc306`](../../reports/eval/m1-prep-20261128-741dc306/).
- Hai DB eval đã có cùng catalog 136 SKU và cùng corpus RAG dense, chưa seed transcript/Dev history. Để chọn model cho mỗi API, đặt trong **cả hai terminal** trước khi mở Uvicorn:

```powershell
$env:LLM_PROVIDER = 'openai'
$env:OPENAI_MODEL = 'gpt-5-nano'
```

- Streamlit vẫn có lựa chọn `gpt-6-luna` và nay có thêm `gpt-5-nano`. API nhận `model_id` cho từng lượt text, audio và stream; runner dùng model đã cấu hình ở cả hai API. OpenAI Responses API probe trả HTTP 200 cho `gpt-5-nano`. `EVAL_REQUEST_TIMEOUT_SECONDS` mặc định 420 giây; manifest ghi giá trị này. Timeout là lỗi hiệu năng cần báo, không phải lý do loại mẫu khỏi báo cáo.
- Public smoke dùng scenario tối thiểu ở [`smoke_minimal`](../../reports/eval/m1-prep-20261128-741dc306/smoke_minimal/), chỉ để kiểm đường live Full/Baseline; không phải frozen M1 và không được chấm điểm. Lần timeout 120 giây nằm trong [`public-smoke-gpt5nano-20261128-741dc306`](../../reports/eval/public-smoke-gpt5nano-20261128-741dc306/); không resume khi journal còn `turn_started` mà chưa có `turn_completed` nếu chưa đối soát DB. Lần chạy tiếp theo trên DB Baseline mới đã hoàn tất 2/2 lượt mỗi arm, không có lỗi runner; xem [`smoke_summary.md`](../../reports/eval/public-smoke-gpt5nano-long-20261128-741dc306/smoke_summary.md). Manifest vẫn là `needs_annotation` và `scoring: blocked`.

Vẫn cần review/khóa 20+5 scenario, bổ sung audio và gold, giải quyết ngày lịch sử, hoàn thiện annotation và đủ 100 lượt sau warm-up mới có thể tính điểm M1 chính thức.

Báo cáo ngắn để nộp tiến độ, gồm các số đo live có thật và trạng thái từng chỉ số M1: [`M1_SUBMISSION_STATUS_20261128.md`](../../reports/eval/M1_SUBMISSION_STATUS_20261128.md). Báo cáo này ghi rõ `needs_annotation`, không thay thế kết quả M1 đã nghiệm thu.
