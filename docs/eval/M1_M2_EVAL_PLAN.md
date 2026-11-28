# Kế hoạch nghiệm thu M1 và M2 (kiểm kê tĩnh ngày 2026-11-24)

Tài liệu này đối chiếu [`đề bài.md`](../../đề%20bài.md), [`data/btc/DIEU-CHINH-DE.md`](../../data/btc/DIEU-CHINH-DE.md), các schema/rubric BTC và code hiện có. **Chưa chạy eval trong lượt lập kế hoạch này.** M1 là cổng bắt buộc; chỉ báo M2 sau khi M1 có bằng chứng chạy thật. Các số liệu lịch sử trong `reports/` và `results/` không phải kết quả nghiệm thu mới.

**Cập nhật 27/11/2026:** kiểm kê mới và trình tự chạy cụ thể ở [`RUN_M1.md`](RUN_M1.md). Streamlit hiện nhận WAV/MP3 và đường live đã nối hai MCP server; các dòng kiến trúc bên dưới là snapshot 24/11. Runner live xuất BTC TraceLog, frozen scenarios và dữ liệu audio M1 vẫn thiếu.

## 1. Kết luận kiểm kê

| Hạng mục | Hiện trạng | Việc còn thiếu trước khi tuyên bố đạt |
| --- | --- | --- |
| Transcript, khách nhiều phiên, kênh | `data/telesale_cases_full.json` có 303 hội thoại, 96 khách; 92 khách có ít nhất 2 hội thoại, 54 khách có cả nhãn voice/chat. Có 10 khóa `(customer_id, session_num)` bị lặp, dư 16 bản ghi. | Chốt nguồn và phiên bản dữ liệu; xử lý khóa lặp, thứ tự phiên, nhãn và tách train/dev/test. Nhãn `voice` không chứng minh có file audio. Kiểm lại điều kiện vùng/ngành/persona trên manifest đã chuẩn hóa. |
| Audio | `results/` có 23 file `Dxx_total.mp3`, metadata tổng khoảng 909 giây (15,15 phút). | M1 cần ít nhất 40 cuộc **và** 60 phút; M2 cần 100 cuộc **và** 180 phút, M2 có ít nhất 20% audio nhiễu. Thêm audio, transcript chuẩn, nguồn và duration thực; không suy từ nhãn voice. |
| ASR | Có checkpoint Parakeet local và script `scripts/run_parakeet_asr.py`; `asr/ground_truth.json` công khai 4/12 hội thoại BTC, `asr/audio` chưa có. Script chỉ nhận WAV/FLAC, đọc cứng gold BTC; MP3 hiện có không được tính trực tiếp. | Sau khi BTC cấp audio/gold, chạy đủ 12 BTC (~12 phút, 4 nhiễu) **cộng** ít nhất 20 file team; thêm manifest/đường chạy riêng cho bộ team, không ghi đè gold BTC. Báo WER/CER, số tiền/số điện thoại exact match và số file thực chấm. M2 cần diarization theo `audio/<id>.segments.json`. |
| Catalog và RAG | `catalog/products.json` có 40 sản phẩm cha và 96 biến thể (136 mã SKU phân biệt nếu tính cả cha + biến thể); `policy/` có 14 tài liệu; `rag/qa_labeled.json` có 60 câu. | Chốt định nghĩa SKU (không cộng trùng cha/biến thể khi báo cáo); chứng minh 3 ngành/100 SKU cho M2 theo định nghĩa BTC. Chạy retrieval + generation trên đủ 60 QID, audit missing/error và chống lộ nhãn vào runtime; đo version accuracy thủ công/judge. |
| Bộ kịch bản | `test_set/public_sample` chỉ có 7 scenario, 13 call, 39 lượt khách, 3 ca khó. Repo chưa có `validate_scenarios.py` như đề điều chỉnh nhắc tới. | M1: ít nhất 20 kịch bản nhiều phiên (2–3 call) + 5 ca khó; M2: ít nhất 40 + simulator 3 seed. Bộ transcript 303 dòng chưa phải scenario có `success_if` và nhãn chấm. Viết validator tương thích `schemas/scenario_format.md` và `eval/mock_tools.py`; hidden BTC 41 scenario/19 hard chỉ dùng khi BTC mở chấm. |
| Paired eval | Runner mock `scripts/run_comparison.py`/`scripts/run_eval.py` và `SystemAgent` đã được gỡ. Hiện chỉ có agent live `LiveSystemAgent`, chưa có runner xuất BTC TraceLog từ luồng này. | Tạo adapter live → BTC TraceLog từ cùng input, model/params/tools/seed và snapshot DB; baseline chỉ tắt Memory xuyên cuộc. Chạy trên DB eval riêng và lưu lỗi/timeout. |
| Trace và latency | Live API chỉ trả `latency_ms`, text, tool calls; thiếu trace đầy đủ. `SystemAgent.ttft_ms` là thời gian tạo xong câu trả lời, `ttfa_ms` là thời gian tới tool đầu tiên, nên không hợp định nghĩa token đầu/audio đầu. `brief_ms` chưa bao trùm đầy đủ bắt đầu cuộc gọi. | Instrument t0/token đầu/audio đầu/response cuối/Call Brief hoàn tất theo `eval/huong-dan-do-latency.md`; ít nhất 100 turn sau 3 warm-up, p50/p95; đo lỗi và phần trăm đạt. |
| Chấm M2 | Reference evaluator có RQR/CCR/TSR/HR/guardrail/Calls-to-Close/latency/ASR/RAG, nhưng chưa có runner tích hợp Tool-Call Accuracy, cost/call, 12 tiêu chí judge, Cohen's kappa, simulator. | Bổ sung các scorer độc lập, audit trace coverage và công bố mẫu người chấm. Không sửa evaluator BTC để làm tăng điểm. |
| Feedback và MCP/UI | Có script đề xuất/duyệt feedback, hai MCP server memory/catalog, giao diện chat. `feedback_round.py apply` chỉ sao chép ca vào regression, chưa tự tạo thay đổi tài liệu/agent. Live agent dùng tool trực tiếp; Call Brief/timeline demo chưa thể hiện đầy đủ. | Chứng minh 2 nguồn feedback, một thay đổi thực được duyệt, vòng 0→1 cùng frozen test và rollback; kiểm MCP read/write thật, lỗi/rights; bổ sung màn Call Brief/timeline và demo 2 call cùng khách. |
| Voice M2 | Pipeline hiện gom PCM đến `UtteranceEndFrame`; chưa có bằng chứng barge-in, diarization, TTS live, TTFA hay 2 session đồng thời. | Hoàn thiện và đo chuỗi voice streaming theo mốc yêu cầu trước khi báo M2. |

**Phán quyết:** code đủ để chạy *diagnostic fixture* M1; chưa đủ dữ liệu, instrumentation hay harness live để báo nghiệm thu M1. M2 còn thiếu phần voice và scorer cốt lõi. Ưu tiên hoàn tất M1 trước.

## 2. Ranh giới harness và trình tự triển khai

1. **Khóa trước khi chạy:** lưu SHA256 của đề, điều chỉnh, `schemas/trace_log.schema.json`, `schemas/tools.schema.json`, `eval/reference_eval.py`, rubric judge, kịch bản/gold, RAG QA, catalog/policy và config/model. Trong repo có cả `eval/reference_eval.py` và `data/btc/reference_eval (2).py` khác nội dung; chốt bản BTC chính thức, chạy đối chiếu nếu cần và ghi cả hai hash. Không sửa evaluator/rubric/nhãn trong khi tối ưu agent.
2. **Chuẩn hóa dữ liệu:** lập manifest từng dialogue gồm customer ID giả, session, kênh, vùng/ngành/persona, audio path/duration/noise, gold path, split, quyền sử dụng và SHA256. Giải quyết 10 khóa phiên lặp; có bảng đếm theo điều kiện M1/M2. Với scenario, viết `calls`, `success_if`, required carryover facts và hard flag; validator phải fail khi thiếu/trùng. Dữ liệu `data/telesale_cases_full.json` là transcript/ASR/eval, không đưa vào policy RAG.
3. **Đóng băng bộ test:** ít nhất 20+5 M1, 40 M2; phân tách phát triển và nghiệm thu. Không dùng các câu hỏi RAG có nhãn hoặc expected answer trong retriever/generator. Mọi ca từ feedback thêm vào regression riêng; vòng 0 và 1 vẫn chấm *cùng* frozen set, báo thêm regression set tách biệt.
4. **Dựng adapter live:** chạy `LiveSystemAgent` trong môi trường eval với provider/model cố định, PostgreSQL riêng, catalog/RAG cùng phiên bản và một namespace khách mới mỗi scenario/run. Cả `full` và `baseline_no_memory` dùng cùng input, tool, prompt, tham số, retrieval và network policy; baseline chỉ mất Memory xuyên phiên. Xuất một JSONL theo `schemas/trace_log.schema.json` cho mỗi arm, giữ `scenario_id/call_id/turn_id`, `questions`, `facts_used`, `claims` có nguồn, tool name/args/result, brief/timing; báo rõ tool nội bộ snake_case → tên BTC dotted. Giá/tồn kho/đơn hàng vẫn lấy từ tool kinh doanh. Hết hạn/timeout/error là mẫu thất bại, không bỏ khỏi mẫu số.
5. **Đo độc lập:** người kiểm tra một mẫu trace gốc và output agent để xác nhận `facts_used` thực sự đúng giá trị, mọi claim kiểm chứng được đã được gắn nhãn, tool args đúng schema. Evaluator hiện có có thể tính CCR từ sự hiện diện key và HR từ `claims` đã khai; chỉ số đẹp khi trace thiếu dữ liệu là không hợp lệ. Audit toàn bộ 60 QID trước khi tính Recall; thiếu kết quả phải được ghi missing/error, không biến mất khỏi mẫu số. Kiểm privacy của toàn bộ trace/projection.
6. **Vòng cải tiến:** chạy round0, phân tích ít nhất 10 lỗi cụ thể, thu ít nhất 2 loại feedback, đề xuất knowledge gap/exemplar, người duyệt nội dung và nơi sửa, chạy round1 trên frozen set. Giữ thay đổi nếu cải thiện chỉ số mục tiêu mà không làm xấu guardrail/price HR/hard cases; nếu xấu, rollback code/content, lưu bản thử và lý do. M2 cần ít nhất 2 cơ chế, 3 vòng và ca cải tiến gây hại.
7. **Nghiệm thu:** chạy ASR local và live paired eval riêng; chạy RAG answer/retrieval, MCP, web demo và latency trên máy đích. M2 thêm voice, diarization, simulator 3 seed, judge với người, đồng thời 2 session. Sau mỗi run, ghi run ID, command/exit, UTC, git commit + dirty diff hash, dataset/model/corpus/config hash, backend, CPU/GPU/RAM, số mẫu dự kiến/thực chạy/skip/error và artifact path. Không công bố raw PII hoặc secrets; báo cáo dùng mã khách giả/trace đã che.

Surfaces theo `harness-engineering`: **locked** = rubric/schema/evaluator/frozen test/gold; **editable** = agent, prompt, policy được duyệt, adapter; **append-only** = manifest run, trace đã che, lỗi, quyết định keep/discard/rollback; **human-controlled** = duyệt nội dung/tính đúng nhãn, thay đổi production, công bố/commit. Chạy thử harness trên một ca biết đúng và một ca biết sai trước khi chấm toàn bộ.

## 3. Danh mục chỉ số phải báo

| Chỉ số | Cách tính và mẫu số | Mốc/đầu ra |
| --- | --- | --- |
| RQR | Câu hỏi agent hỏi lại fact đã có / tổng câu hỏi agent, theo A.1; báo full, baseline, `n/N`, giảm tương đối `(baseline-full)/baseline`. | M1 giảm ít nhất 40%; nếu baseline=0 ghi N/A, không ép thành 100%. |
| CCR | Fact bắt buộc từ phiên trước được dùng **đúng giá trị và thời điểm** / tất cả fact phải mang sang; báo `n/N`, full/baseline, theo kênh và ca khó. | M1 báo đầy đủ; đối chiếu trace thủ công vì scorer hiện có chủ yếu kiểm key. |
| TSR | Kịch bản đạt toàn bộ `success_if` / tất cả kịch bản; báo `n/N`, full/baseline, hard-only TSR và từng outcome. | M1 full ít nhất 70%; không đổi success rule sau khi thấy kết quả. |
| HR và guardrail | Claim sai / claim kiểm chứng được; tách giá/khuyến mãi, phiên bản policy, PII/internal leak, guardrail violation. Báo tổng claim đã kiểm, số claim thiếu nguồn/không thể chấm. | M1 HR giá/khuyến mãi ≤5%; lỗi nghiêm trọng hiển thị từng ca. |
| ASR | WER `(S+D+I)/N` theo từ; CER tương tự theo ký tự; chuẩn hóa đúng `normalization_rule`; Entity Accuracy exact match cho số tiền và số điện thoại (đúng/tổng). | M1 BTC 12 khi được cấp + ≥20 team, tách sạch/nhiễu, số file/phút, missing và latency ASR. Không dùng báo cáo benchmark parquet khác. |
| Diarization và sửa ASR | M2 so nhãn agent/khách và mốc đoạn nói với `audio/<id>.segments.json`: báo DER hoặc speaker/time accuracy theo quy tắc công bố trước, số đoạn/giây đã chấm; báo WER/CER trước và sau sửa tên SKU/size, tách clean/noisy. | M2; cần gold segment và audio thật. Đừng dùng nhãn trong transcript để suy đoán điểm diarization. |
| Call Brief/latency | Call Brief từ bắt đầu cuộc gọi đến brief sẵn dùng; TTFT gửi chat→token đầu; total đến xong phản hồi; M2 TTFA kết thúc nói→byte audio đầu. Báo p50/p95/max, `n`, warm-up, timeout, máy và concurrency. | M1 brief ≤5s, TTFT p95 ≤3s, total p95 ≤8s, 1 session; M2 brief ≤3s, TTFA p95 ≤2,5s, ≥2 session. Ít nhất 100 turn sau bỏ 3 warm-up; ASR M1 báo riêng. |
| Calls-to-Close và handoff | Số cuộc từ đầu đến đơn chốt, chỉ trên kịch bản có cơ hội chốt; báo median/mean/phân bố, số chưa chốt (censored) và full/baseline. Handoff đúng cần `handoff.transfer` với brief đủ trường; báo cả tỷ lệ chuyển máy thừa. | M2 Calls-to-Close; handoff/guardrail cần báo từ M1. Không bỏ ca không chốt để tạo kết quả đẹp. |
| Tool-Call Accuracy | Tool đúng **và** tham số bắt buộc/giá trị đúng theo `schemas/tools.schema.json` / các quyết định tool được gắn gold; báo precision/recall hoặc correct/expected, lỗi gọi thừa/thiếu và theo tool. | M2; scorer này chưa có trong runner. MCP contract và quyền gọi kiểm riêng. |
| RAG | Recall@3/@5 theo `relevant_chunk_ids`; full-recall multi-hop khi đủ mọi đoạn cần; abstain rate theo 6 loại QA, false-abstain trên câu trả lời được; version accuracy và answer correctness theo rubric. | M2; báo 60/60 QID, missing/error, corpus hash. `reference_eval.py --rag` chỉ chấm retrieval/abstain, không chấm đáp án/version. |
| Judge/simulator | 12 tiêu chí PASS/FAIL; pass rate từng tiêu chí, confusion matrix với ≥20 cặp call–criterion người chấm, observed agreement và Cohen's κ. Simulator 3 seed: TSR/RQR/Calls-to-Close từng seed, mean/range, patience và lỗi. | M2; lưu prompt/rubric/model judge và người chấm mù cấu hình. |
| Chi phí | Từng call: token input/output/cache × đơn giá phiên bản đo, cộng ASR/TTS/hosting nếu có; mean/p50/p95 và phần thiếu dữ liệu. | M2; ước tính, không ghi $0 khi usage không có. |
| Feedback | Nguồn feedback, số nhận/duyệt/từ chối, round0→round1 cùng input hash, các delta RQR/CCR/TSR/HR/hard, regression và rollback. | M1 ≥2 nguồn, ≥1 cơ chế, 2 vòng; M2 ≥2 cơ chế, ≥3 vòng và harm analysis. |

Ngoài bảng điểm, ghi số transcript/audio/phút/khách đa phiên/cross-channel/SKU/persona/region/industry thực đạt, 5+ ca khó, tình trạng 2 MCP server (M2 thêm order/knowledge), demo hai cuộc cùng khách, video 5–8 phút và slide tối đa 15. Bảng A.6 còn cần số lượt hỏi trung bình mỗi call. Bài BTC ẩn chỉ chấm khi có đầu vào thật; không dự đoán điểm hidden từ public sample.

## 4. Hướng dẫn chạy cho người thực hiện

Các lệnh dưới đây là **hướng dẫn, chưa chạy**. Dùng PowerShell tại root repo và `.venv\Scripts\python.exe`. Mỗi khối lệnh là một lần gọi riêng. Không dùng DB/volume khách hàng đang vận hành; không chạy `docker compose down -v`, reset, TRUNCATE hay xóa Memory. Không commit key, raw audio/trace PII, model cache hoặc kết quả nhạy cảm.

### 4.1 Luồng agent đang có

Chạy FastAPI backend và Streamlit frontend theo `README.md`; agent live có hai cấu hình `full` và `baseline_no_memory`. Runner mock đã gỡ vì kết quả của nó không phản ánh chất lượng GPT/Gemini live. Trước submission, kiểm `git status`, SHA256 file đề/evaluator/schema và `Get-FileHash` cho manifest; ghi vào `reports/eval/<run-id>/manifest.json`.

### 4.2 M1 chính thức — chỉ chạy sau khi hoàn thành các cổng mục 2

Tạo PostgreSQL **riêng** do nhóm sở hữu (ví dụ `telesale_eval_m1_20261124`); cấp DSN trong cùng PowerShell bằng secret store/biến môi trường của máy, không in hoặc commit DSN. Kiểm DB đúng tên và migration trước khi chạy. Khi đã có scenario frozen và adapter **live**, chạy paired runner mới của adapter với 2 arm, rồi chấm trace bằng evaluator BTC đã khóa. Đầu ra bắt buộc:

```text
reports/eval/<run-id>/manifest.json
reports/eval/<run-id>/full.jsonl
reports/eval/<run-id>/baseline_no_memory.jsonl
reports/eval/<run-id>/reference_score.json
reports/eval/<run-id>/coverage.json
reports/eval/<run-id>/latency.json
reports/eval/<run-id>/error_cases.csv
```

Lệnh chấm reference có sẵn, sau khi hai trace live đạt schema:

```powershell
.venv\Scripts\python.exe eval/reference_eval.py --scenarios test_set/m1_frozen --trace reports/eval/<run-id>/full.jsonl --baseline reports/eval/<run-id>/baseline_no_memory.jsonl --out reports/eval/<run-id>/reference_score.json
```

Tên `<run-id>` là placeholder; thay bằng thư mục run thật. Nếu reference BTC yêu cầu file đơn lẻ, xác nhận CLI `load_scenarios` nhận đúng định dạng trước khi chạy. Không đưa trace raw có PII vào báo cáo công khai.

ASR BTC sau khi audio WAV/FLAC và gold được cấp, và **sau khi xác nhận đủ 12 file**:

```powershell
.venv\Scripts\python.exe scripts/run_parakeet_asr.py --audio-dir asr/audio --model-path models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo --out reports/eval/<run-id>/asr_btc
```

Script hiện đọc gold BTC công khai 4 hội thoại nên **phải sửa/hoàn thiện `--ground-truth` và bộ team riêng trước nghiệm thu**; chạy lệnh hiện tại không đủ điều kiện 12+20. Chuyển MP3 team sang WAV/FLAC bằng bước tái lập có log, giữ file gốc và SHA; chạy bộ team ít nhất 20 file riêng, rồi hợp nhất số đếm, tuyệt đối không tạo gold từ ASR prediction. Không công bố chỉ số khi chưa có gold/audio khớp ID.

### 4.3 RAG, feedback và M2

Sau khi có `rag_results.json` từ cả 60 QID (retrieved IDs, abstained, answer, errors), chấm cùng trace live; kiểm `coverage.json` trước khi diễn giải Recall:

```powershell
.venv\Scripts\python.exe eval/reference_eval.py --scenarios test_set/m2_frozen --trace reports/eval/<run-id>/full.jsonl --baseline reports/eval/<run-id>/baseline_no_memory.jsonl --rag reports/eval/<run-id>/rag_results.json --out reports/eval/<run-id>/reference_with_rag.json
```

Feedback có thể khởi tạo từ báo cáo round0 hiện có:

```powershell
.venv\Scripts\python.exe scripts/feedback_round.py propose --report reports/eval/<run-id>/round0.json --scenarios test_set/m1_frozen --out reports/eval/<run-id>/candidates.json
```

Sau đó người duyệt ghi quyết định bằng `approve --candidate-id ... --reviewer ... --decision approved|rejected --reason ... --out ...`; `apply --candidates ... --approvals ... --out-dir ...` chỉ chép regression scenario. Nhóm phải thực sự sửa tài liệu/agent được duyệt, lưu diff/hash, chạy lại frozen test và dùng `compare --round0 ... --round1 ... --approvals ... --out ...`. Không tự tuyên bố feedback loop hoàn tất vì đã chạy `apply`.

M2 cần thêm runner voice/simulator/judge/tool-accuracy/cost và CLI có thật trước khi ghi lệnh cuối. Chạy 3 seed simulator, 100+ audio/3h, diarization, 2 session đồng thời, 100+ lượt latency, 60 QID, và ≥20 cặp người–judge. Mọi báo cáo gồm từng seed, từng persona, clean/noisy và lỗi; không gộp fixture với live.

## 5. Mẫu báo cáo nộp bài

Mở đầu: run ID, ngày UTC, commit/dirty diff, đề/evaluator/schema hash, split và `input_sha256`, số scenario/call/turn, backend, model ID/version/params, DB eval namespace, corpus/catalog hash, phần cứng, chính sách retry/timeout, số skip/error. Nêu rõ `full` và `baseline_no_memory` chỉ khác Memory xuyên phiên, rồi điền bảng:

| Metric | Baseline n/N, giá trị | Full n/N, giá trị | Delta/CI hoặc phân bố | Mốc | Đạt? | Artifact + ghi chú lỗi |
| --- | --- | --- | --- | --- | --- | --- |
| RQR; CCR; TSR; hard TSR; HR tổng; HR giá/KM; guardrail; lượt hỏi/call |  |  |  |  |  |  |
| WER; CER; tiền exact; điện thoại exact; clean/noisy; ASR time |  |  |  |  |  |  |
| Brief p50/p95; TTFT p50/p95; total p50/p95; TTFA p50/p95 (M2) |  |  |  |  |  |  |
| Calls-to-Close; Tool-Call Accuracy từng tool; Recall@3/@5; full-recall multi-hop; abstain/false-abstain; version accuracy |  |  |  |  |  |  |
| Judge 12 tiêu chí; agreement/κ; simulator 3 seed; cost/call; feedback rounds |  |  |  |  |  |  |

Đính kèm: bảng điều kiện dataset, biểu đồ/phân bố latency có số mẫu, 10 lỗi điển hình và nguyên nhân, thay đổi round0→1 và ca xấu đi, kiểm MCP và Call Brief hai cuộc, screenshot/video demo, danh sách giới hạn chưa kiểm. M2 thêm diarization, WER/CER trước/sau sửa ASR, đồng thời 2 session, TTL/provenance/chống đầu độc Memory và MCP order/knowledge có phân quyền. Ghi `N/A` cùng lý do cho metric không có mẫu; không ghi 0 cho lỗi đo hoặc dữ liệu thiếu. Phân biệt ba mức chứng cứ: static/fixture, live nội bộ, hidden BTC.
