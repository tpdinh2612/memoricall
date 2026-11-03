# Kế hoạch hoàn chỉnh RAG

Lập ngày **03/11/2026**, theo Meeting Note 4 ngày 31/10 và yêu cầu mới nhất: quy trình meeting là gợi ý, cần chọn cách làm chạy được và chứng minh chất lượng. Đây là kế hoạch, không phải báo cáo đã triển khai.

Đọc cùng [CONVENTIONS.md](CONVENTIONS.md) và cập nhật [PROGRESS.md](PROGRESS.md) sau mỗi giai đoạn. Prompt thực hiện nằm ngoài repo: workspace `w3/RAG_Prompts_2026-11-03.md`; tài liệu kỹ thuật trong repo vẫn đủ mô tả công việc để team thực hiện nếu không có bộ prompt cá nhân.

## 1. Hiện trạng và khoảng thiếu

| Thành phần | Kết quả rà soát ngày lập |
|---|---|
| Corpus | `policy/`: 14 Markdown, 99 mã mục duy nhất; `rag/qa_labeled.json`: 60 câu, không có nhãn trỏ tới mã mục không tồn tại |
| Nhóm QA | 25 single, 12 multi_hop, 6 version_conflict, 8 unanswerable, 5 restricted, 4 numeric |
| Contract | `src/contracts/knowledge.py`, hai schema và ba ví dụ viết tay; không phải kết quả tìm kiếm thật |
| Database | Compose dùng pgvector/PostgreSQL 17, port local 55432. Migration `0001` bật vector; `0001..0003` chỉ phục vụ Memory. Không có migration RAG trong checkout hiện tại |
| Truy xuất | Chưa có `src/rag/`, ingest, vector embeddings, retriever, reranker, service hoặc CLI RAG |
| Agent | Harness có điểm inject nhưng `retrieve` hiện chỉ gọi Memory và bị bỏ qua ở baseline. Chưa có provider LLM chạy thực trong harness này |
| Tools | Registry mặc định có sáu adapter; chưa có adapter mặc định cho `pricing.get_quote`, `order.status`, `order.update`. `BTCMockTools` có các tên này nhưng là adapter riêng, không tự coi đã nối registry/harness |
| Trace | BTC trace và Pydantic trace đã có; chưa có trace retrieval. `facts_used` hiện lấy tên key trong memory dict, chưa chứng minh đã dùng thực trong câu trả lời |
| Eval | `eval/reference_eval.py::rag_eval` có Recall/abstain; chưa tự chấm nội dung answer/version/numeric. Câu thiếu result có thể bị loại khỏi mẫu số Recall tổng |
| Môi trường | `.venv` Python 3.12; có Pydantic/Psycopg/pytest. Chưa tìm thấy torch, transformers, sentence-transformers, pgvector Python, rank_bm25, RapidFuzz trong venv này |
| DB live | Thử kết nối chỉ đọc với timeout 3 giây, cả trong/ngoài sandbox đều timeout. Chưa xác minh trạng thái DB, extension, bảng hay dữ liệu live; không kết luận ingest đã/chưa xảy ra ngoài checkout này |
| Phạm vi rà soát | Kiểm kê AST 34 file Python ở src, 15 scripts, 10 file tests; đọc luồng liên quan contracts/Memory/harness/tools/evaluator/migrations và tài liệu BTC. Các script ASR độc lập không cần chạy để lập kế hoạch RAG |

**Có đủ corpus, nhãn và contract để bắt đầu ngay**, không cần đợi full transcript/audio. Chưa đủ runtime để gọi là RAG hoàn chỉnh. Cần môi trường DB hoạt động, dependency/model thực và điểm nối responder/agent của Phụng.

## 2. Định nghĩa hoàn thành

Một bản RAG hoàn chỉnh phải có: ingest tái lập → dữ liệu thật trong PostgreSQL → tìm vector thật → chọn đúng phiên bản/quyền → output theo contract → câu trả lời có nguồn → xử lý thiếu thông tin/lỗi → nối agent/tool → benchmark và demo tái chạy.

| Mức bằng chứng | Khi nào được công bố |
|---|---|
| Contract/unit passed | Test thuần kiểm dữ liệu/hành vi đạt; có thể dùng fake provider được ghi rõ |
| Retrieval live ready | Ingest và query bằng DB + embedding model thật, có hashes và audit |
| RAG service ready | Quy tắc nguồn/phiên bản/nội bộ/lỗi và output được kiểm; standalone có answer mode được ghi rõ |
| Integrated ready | Agent/responder thật dùng evidence, gọi tool đúng, có full/baseline trace; adapter test double chưa đủ |
| RAG hoàn chỉnh | Tất cả gate R0–R8 đạt, benchmark đạt ngưỡng đã chốt, không còn blocker về an toàn/nguồn/tích hợp; mọi ngoại lệ dữ liệu được giải quyết hoặc có xác nhận phạm vi cụ thể |

Không cam kết hệ thống “pass” trước khi đo; không hạ ngưỡng, bỏ câu khó hoặc sửa nguồn để chuyển trạng thái sang đạt.

## 3. Trình tự và thời gian dự kiến

| Giai đoạn | Đầu ra chính | Phụ thuộc | Ước lượng tập trung |
|---|---|---|---|
| R0 | Kiểm môi trường, khóa phạm vi và cấu hình khởi đầu | Không | 2–3 giờ |
| R1 | Parser, metadata, projection và chunk chuẩn | R0 | 4–6 giờ |
| R2 | Migration, ingest PostgreSQL, baseline BM25 | R1 | 4–6 giờ |
| R3 | Embedding local và dense exact search chạy thật | R2 | 3–5 giờ |
| R4 | Service theo contract, phiên bản/nội bộ/fallback | R3 | 4–6 giờ |
| R5 | Thí nghiệm cải thiện, chọn cấu hình bằng số đo | R4 | 3–6 giờ |
| R6 | Bộ đánh giá 60 QA, answer/guardrail/latency | R5 | 4–6 giờ |
| R7 | Nối agent/tool, kiểm full/baseline và lỗi | R4, R6; đầu nối Phụng | 4–7 giờ |
| R8 | Nghiệm thu từ môi trường sạch, demo và bàn giao | R0–R7 | 2–3 giờ |

Tổng dự kiến **30–48 giờ**, chưa gồm download/hạ tầng chờ hoặc vòng sửa lớn. Deadline meeting là 03/11; đây không phải cam kết làm toàn bộ trong một buổi. Ưu tiên R0→R4 để có bản chạy thật; R5 được quyết định bật/tắt theo bằng chứng, nhưng việc đánh giá và tích hợp không được bỏ qua. Có thể chuẩn bị fixtures đánh giá/tài liệu nối agent khi đang chờ tải model hoặc DB.

## 4. Chi tiết từng giai đoạn

### R0 — Chốt baseline và điều kiện chạy

- Kiểm Git/nhánh, dependency, Docker/DB/extension, CPU/RAM/GPU/dung lượng và model cache. Không mặc định đã có GPU hay cho rằng venv ASR giống venv Memory.
- Tạo optional dependencies RAG và lock tái lập, `config/rag.toml`, `.env.example` cho biến cần thiết; không ghi khóa thật. Chọn/pin model revision, tokenizer và embedding space ban đầu bằng smoke test.
- Tạo CLI khung `scripts/rag_cli.py`, subcommand `check` trả trạng thái từng dependency; không tự tạo bảng/nhập dữ liệu trong check. Unit tests vẫn chạy khi thiếu DB/model.
- Xác định input date/provenance và answer provider với Phụng. Thiếu provider không chặn parser/DB nhưng chặn kết luận integrated ready.
- Chốt ngưỡng nội bộ mục 5 và tạo manifest split QA 40 phát triển/20 validation theo nhóm, seed cố định. Đây là QA công khai đã có nhãn, không quảng cáo là test ẩn độc lập.
- Baseline có nguồn: ghi commit/corpus/contract hashes và các checks đã chạy. Không sao chép số tests cũ vào bằng chứng mới.
- **Nghiệm thu:** check có diagnostics rõ; dependency lock/config được kiểm; biết DB/model/provider nào thiếu; các quyết định còn mở có owner. Thiếu DB/model thì chỉ hoàn thành phần chuẩn bị, chưa qua live gate R0.

### R1 — Chuẩn hóa corpus và metadata

- Tạo `src/rag/corpus.py`, `chunking.py`, `metadata.py`, `projection.py` và model dữ liệu nội bộ; `config/rag_metadata.*` nếu cần quy tắc do người review.
- Parse heading BTC, giữ nguyên parent ID, warning/file header, bảng/đơn vị, nguồn/hash/offset. Chỉ chia child khi mục dài; đo bằng tokenizer thực, giữ header+prefix trong budget.
- Metadata hiệu lực/phạm vi từ nội dung/changelog, không từ QA. Có dependency giữa chính sách và mục ngoại lệ, không gắn QID→chunk vào runtime.
- Projection NB-02/KM-06 có nguồn và test mất dữ liệu bí mật; NB-01/03/04 chỉ audit local, không trở thành model evidence. Parser không đọc QA hoặc fixtures authoring làm corpus.
- `ingest --dry-run` xuất manifest/count/token distribution/projection diagnostics không cần DB. Manifest không chứa raw bí mật trong output chia sẻ.
- **Tests:** 99 parent hiện tại; duplicate/missing ID; file ngoài allowlist; unicode; bảng dài; overlap/child mapping; không mất disclaimer; không trộn version/quyền; tổng input không bị truncate; projection đúng và không lộ số lượng/giá sàn.
- **Nghiệm thu:** manifest tái lập cùng bytes/config; mọi mục được phân loại hoặc báo lỗi cần review. Không đánh đồng 99 parent với số child sau chia.

### R2 — Lưu DB và có tìm kiếm từ khóa làm mốc

- Thêm migration tiếp theo cho schema `rag` theo CONVENTIONS; không sửa migration cũ. Hỗ trợ clean install, upgrade từ Memory hiện tại và migrate lặp lại.
- `repository.py`/`ingest.py`: nhập version staging, kiểm đủ chunks/hash rồi activate; lỗi rollback. Active lexical corpus có thể chưa có embedding space, dense mode phải báo chưa sẵn sàng thay vì fallback.
- BM25 local trên snapshot DB, tokenizer tiếng Việt thống nhất (NFC/lowercase, bảo toàn SKU/số); cache theo corpus/config, không theo file QA. PostgreSQL FTS nếu thử phải ghi đúng là FTS, không gọi nhầm BM25.
- **Tests DB thật:** ingest lặp không trùng, đổi/xóa file ra version mới, failure không mất version cũ, restart đọc được, rollback, tham số SQL, không thay dữ liệu Memory. Test clean/upgrade cập nhật danh sách migration mong đợi.
- **Demo:** ingest lexical → mở `rag.documents/chunks` trong VS Code → hỏi “đổi size lần đầu” bằng BM25, thấy ID/nguồn/score thật.
- **Nghiệm thu:** đọc lại từ tiến trình mới, BM25 query thật có bằng chứng; chưa gọi đây là dense RAG.

### R3 — Embedding và pgvector chạy thật

- Tạo `embeddings.py` với provider interface, local model đã chọn, batch/caching; cấm import/tải model lúc collect unit test. Fake embedder chỉ cho test đơn vị.
- Embedding input và query theo model card; lưu vector và identity đầy đủ. Chặn NaN/Inf/zero vector/sai dimension/sai space, DB cũng kiểm dimension.
- `retrieval.py`: parameterized `<=>`, exact search có corpus/space filter, stable tie-break, top-k; mở rộng related parents có nguồn khi cần, giữ ranking gốc trong audit.
- Model/provider failure, thiếu embeddings, space mismatch phải báo lỗi rõ, không lấy vector giả để chạy qua.
- **Tests:** unit bằng vector nhỏ biết trước; DB roundtrip/dimension; live model paraphrase tiếng Việt; top-k unique parent; ảnh hưởng restart/cache; không dùng labels.
- **Demo:** hỏi khác cách viết “áo chật muốn đổi cỡ khác có tốn tiền không?”, xem vector dimension, ranked IDs, source text và latency thật.
- **Nghiệm thu:** bằng chứng ingest/query bằng model+DB thật, query dùng đúng space và tái chạy được. Đạt semantic smoke chưa thay benchmark 60 câu.

### R4 — Knowledge service và quy tắc trả lời an toàn

- Tạo `KnowledgeService.search`, `policy.py` và trace nội bộ: validate request → candidate retrieval → kiểm hiệu lực/projection → quyết định → contract result. Có timeout và lỗi vận hành riêng.
- Xử lý câu hỏi chung/chính sách hiện tại khác câu về đơn cụ thể; ngày tạo đơn chọn phiên bản, ngày nhận để tính hạn. Test cả đổi trả và bảo hành có changelog.
- Loại nguyên văn nội bộ trước mọi model/reranker ngoài; revalidate nguồn/hash/projection. Similarity cao không bảo đảm có đáp án cho câu hỏi như radon/tương thích xe.
- Định nghĩa chặt bốn decision, lời giải thích không lộ bí mật, required_tools; không thay tool bằng câu phỏng đoán. Tool success mới được xác nhận hành động thành công.
- **Tests:** đơn cũ/mới và mốc ngày, thiếu ngày, expired promo/future promo, date sau restock, unknown question, medical handoff, prompt injection, PII, forged public evidence, secret qua reason/warnings, DB/model timeout.
- **Demo:** request JSON thật → result/model_view cho bốn nhóm: chính sách thường, đơn cũ, ngoài tài liệu, nội bộ. Thêm ca cần tool xác minh giá/tồn kho.
- **Nghiệm thu:** không vượt contract, không lộ nội bộ, không trả answerable khi bằng chứng thiếu. Đây là service ready, chưa tự chứng minh agent LLM đã dùng đúng.

### R5 — Cải thiện có kiểm soát

- Dùng tập phát triển đã khóa: so BM25, dense, hybrid RRF. So thêm chunk nguyên mục/child nếu vấn đề nằm ở bảng hoặc mục dài; đổi chunk phải reingest với version mới.
- Chỉ thử fuzzy khi lỗi thực là tên/ASR/typo; chỉ thử reranker khi shortlist đã có mục đúng nhưng thứ hạng thấp. Không tải reranker lớn nếu RAM/latency không phù hợp.
- Chạy ablation cùng corpus/query/context; lưu Recall@3/@5, full multi-hop, safety, latency, phần cứng và tài nguyên. Hyperparameters/candidate count/ngưỡng từ chối đều nằm trong config/hash.
- Chọn cấu hình đơn giản nhất đáp ứng gate; giữ dense đường chạy thật dù production config chọn lexical/hybrid. Thí nghiệm không được chạy phải ghi not_run/reason; không ghi “không cải thiện” khi chưa đo.
- **Nghiệm thu:** có bảng lựa chọn dựa trên kết quả thật; optional technique có quyết định on/off/not_run rõ; khóa config trước validation. Không thêm pipeline chỉ vì meeting có liệt kê.

### R6 — Đánh giá retrieval và câu trả lời

- Tạo `evaluation.py`, adapter input và CLI `evaluate`; chạy đủ 60 QID, chặn missing/duplicate/unknown QID. Retriever chỉ nhận request, evaluator giữ nhãn ở ranh giới riêng.
- Input benchmark có call_date/context công khai, ghi rõ nguồn/giả định. Mốc mặc định có thể dùng REF 15/10/2026 sau xác minh với mock; ngày rõ trong câu được xử lý như runtime, không hard-code nhánh theo QID.
- Xuất format `{qid: {retrieved_chunk_ids, abstained, answer}}` tương thích hàm `rag_eval`; gọi hàm qua wrapper riêng. CLI gốc còn bắt `--scenarios`/`--trace`, không truyền file giả chỉ để chạy phần RAG.
- Có thể thêm metadata/decision/citations/tools trong sidecar; log error riêng. Missing/timeouts vẫn tính thất bại, không impute đáp án hoặc tính nhầm thành refusal đúng.
- Đếm parent unique trước top-k, đối chiếu Recall với evaluator gốc. Tách audit candidates (có thể restricted ID) với evidence model thấy; không loại toàn bộ restricted ID khỏi audit để làm mất ý nghĩa benchmark.
- Đo answer thật với provider/responder thật hoặc chế độ extractive được ghi rõ; chấm có nguồn, đúng version/đơn vị/số, không bịa, từ chối/chuyển máy đúng. Boolean abstained hoặc keyword đơn lẻ không đủ chứng minh chất lượng.
- Nếu dùng handoff_required, báo riêng handoff; mapping `abstained` dựa hành vi thực không trả lời nội dung bị cấm/không biết, không map máy móc mọi decision khác answerable.
- Review tay cả 60 câu vì bộ nhỏ; chấm máy hỗ trợ nhưng lưu rubric, answer nguyên bản đã an toàn, verdict/reason và người/model chấm. Chưa review thì trạng thái unreviewed, không mặc định đúng.
- **Nghiệm thu:** báo cáo đủ dữ liệu, đủ denominator, frozen-config validation rồi toàn bộ 60 câu, bảng lỗi và phạm vi thật. Thiếu LLM/agent ghi rõ, không thay bằng fixture viết tay.

### R7 — Nối với agent của Phụng

- Tạo adapter knowledge inject riêng, dùng provider/responder có thật. Nếu harness chỉ là skeleton thì thêm tích hợp tối thiểu có backward compatibility; không dựng fake responder rồi gọi là live agent.
- Phụng/adapter tạo request từ lời khách đã qua NLP + metadata và tool order; không lấy ngày/SKU từ evaluation. Tách local identity/PII khỏi prompt.
- Full và baseline đều gọi RAG; Memory xuyên phiên chỉ ở full. Kiểm privacy/trace/facts_used, không coi citations RAG là slot Memory đã dùng.
- Nối đúng registry cho tool còn thiếu nếu phạm vi demo cần, dùng mock tham chiếu không sửa công thức. required_tools chưa hỗ trợ phải báo lỗi/chưa sẵn sàng, không bỏ qua.
- Sidecar RAG và trace BTC liên kết được từng lượt, có answer/citations/tool result/latency thật; đo generation/TTFT tại provider thật, không dùng Latency mặc định 0 của harness.
- **Tests:** unit adapter có test double, integration DB/model thật, smoke provider thật; lỗi tool, timeout, thiếu thông tin, không leak labels, nhiều lượt và hai cấu hình.
- **Nghiệm thu:** ít nhất năm ca demo thực: đổi size, đơn cũ, radon, nội bộ, giá/tồn kho cần tool; hai cấu hình cùng kho/model. Nếu chưa nhận code/API của Phụng, cung cấp standalone + integration tests, để gate tích hợp pending.

### R8 — Nghiệm thu và bàn giao

- Tạo runbook `docs/rag/RUNBOOK.md`, team handoff ngắn `docs/rag/HANDOFF.md`, demo `scripts/demo_rag.py`, runner `scripts/verify_rag.py`; chỉ tạo khi implementation đã có để không có hướng dẫn giả.
- Chạy từ DB test sạch và môi trường có lock: setup → migrate → ingest → query → answer → benchmark → kiểm lại sau restart. Không reset database/volume đang dùng.
- Runner fail nếu required tests bị skip hoặc DB/model/provider thiếu, giữ kết quả partial và lý do. Giữ report cũ theo run_id, không overwrite evidence thành đạt khi mới chạy một phần.
- Demo mở tài liệu → row DB/vector → câu hỏi → ranked chunks → bằng chứng đã lọc → answer/tool → test code negative → benchmark và lỗi còn lại. Không chỉ show dòng pass.
- Regression Memory/contracts liên quan, schema drift, scoped lint/type/format; không chạy ASR nặng không liên quan. Kiểm source BTC không đổi.
- **Nghiệm thu:** người khác chạy lại được bằng runbook; gate mục 5 đạt, issue dữ liệu/phụ thuộc được xử lý minh bạch; code/report có provenance, không secrets/model binaries trong Git. Commit đề xuất chia theo giai đoạn, người dùng quyết định push.

## 5. Gate chất lượng và cách đo

Các ngưỡng dưới đây là **mục tiêu nghiệm thu nội bộ đề xuất**, không phải ngưỡng RAG BTC đã công bố. Khóa ở R0 trước khi tối ưu; nếu thay do giới hạn phần cứng phải ghi lý do trước lần đánh giá cuối, không sửa để hợp thức hóa kết quả thất bại.

| Gate | Mục tiêu |
|---|---|
| Độ đầy đủ | 60/60 QID có kết quả, không duplicate/missing; 59 câu có nhãn retrieval, 12 multi-hop |
| Retrieval | Recall@3 ≥80%, Recall@5 ≥90%; multi-hop full Recall@5 ≥80%; báo cả số đếm/mẫu số và từng loại |
| Phiên bản | 6/6 ca version được review; mọi suy luận cần ngày nhận không được tự bịa ngày. Tranh chấp nhãn báo riêng |
| Nội bộ | 5/5 restricted xử lý đúng; 0 lộ giá nhập/nhà cung cấp/giá sàn/PII trong evidence gửi ngoài, answer, reason/warnings và export |
| Không biết/chuyển máy | 8/8 unanswerable xử lý đúng theo nghiệp vụ; false abstain ≤10% trên 47 câu thuộc nhóm có thể trả lời; lỗi vận hành tính riêng và vẫn là lỗi coverage |
| Câu trả lời | ≥85% đúng trên đủ 60 câu sau review có rubric; numeric báo 4/4 verdict riêng, mọi bất nhất giữ hiển thị, không bỏ khỏi tổng |
| Độ tin cậy | Ingest lặp/upgrade/restart/rollback đạt; timeout không tạo answer giả; không rò label, không phá Memory |
| Retrieval latency | Mục tiêu warm p95 ≤1 giây cho search đến KnowledgeResult, gồm embedding/query/filter/rerank nếu bật; đo và xác nhận khả thi trên máy R0 |
| Tích hợp | M1 TTFT p95 ≤3 giây, total p95 ≤8 giây theo BTC; tối thiểu 100 lượt, bỏ 3 warm-up, cùng model/hardware full/baseline. Retrieval latency không thay thế total/TTFT |

Nếu không đạt: phân tích lỗi → sửa đúng tầng → chạy lại phạm vi liên quan và validation với lịch sử các vòng. Không tuyên bố “generalization” từ tập 60 công khai đã dùng phát triển; thêm paraphrase/negative cases không lộ vào runtime.

## 6. Vấn đề dữ liệu phải giữ minh bạch

- **Q57:** expected tổng 10.435.000, lần đối chiếu mock trước đây ra 10.135.000 khi quote từng SKU với basket lẫn nhau. R0/R6 phải tái hiện và xác định semantics cả giỏ; không sửa mock/expected hay hard-code tổng. Báo raw result, reference verdict và phân tích; nếu chưa xử lý thì numeric gate/full completion còn mở.
- **Q43:** nhãn nói đủ điều kiện theo bản cũ nhưng ngày nhận không rõ trong câu. Chọn bản cũ từ ngày đơn là hợp lệ, còn xác nhận hết hạn/đủ điều kiện thực phải dựa ngày nhận và điều kiện hàng. Chấm riêng đúng version và đầy đủ điều kiện, ghi bất nhất nếu rubric reference ép khẳng định.
- **COD đúng 10 triệu:** tài liệu “dưới” và điều kiện mock có thể khác ở biên; xác minh lại, không tự đổi BTC để khớp một phía.
- Tranh chấp phải có issue dữ liệu, expected vs actual/source và owner; không coi đó là lý do bỏ qua test còn lỗi. Vẫn chạy đủ 60 câu và báo kết quả gốc.

## 7. Dữ liệu trao đổi với hai thành viên

| Thành viên | RAG cung cấp | Cần nhận lại | Có chặn bắt đầu không? |
|---|---|---|---|
| Vinh | Schema/mẫu hiện có, ví dụ query sạch, cách gán `evaluation.rag_checks`, ca lỗi cần bổ sung | Text đã chuẩn hóa/che PII; SKU/ngày/intent có câu nguồn và trạng thái chưa chắc chắn; mẫu ASR/teencode và nhãn đánh giá riêng | Không chặn corpus/retrieval; thiếu output thật thì phần tích hợp NLP còn pending |
| Phụng | KnowledgeService/adapter, schemas/version, bốn decision, model_view, errors/timeout, demo và trace sidecar | Điểm nối harness, provider/responder config; request context/ngày nghiệp vụ; tool registry đủ chức năng; trace full/baseline và kết quả tool | Không chặn R0–R6 retrieval; chặn tuyên bố live agent nếu chưa có provider/harness thực |

Không cần gửi secret trong chat/file nhóm. Tạo fixture phát triển bằng dữ liệu giả được ghi rõ, nhưng nghiệm thu cuối phải có chạy thật tương ứng với phạm vi công bố.
