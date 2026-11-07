# Chặng B — context/tool/responder boundary

**Lượt cuối 07/11, policy9:** [DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md),
457regression và20lượt DB/E5 full/baseline trên build mới;7tool probes,
`checks-96fd75ba781c44b7a5a41869d88873f7.json` technical gate đạt.
Resolver dùng chung `subjects.py` kiểm từng span; partial context không hoàn tất
claim. Reference backend/auth fixture/Memory=None không là agent acceptance.
Auth/receipt/provider thật vẫn mở. Artifact/hashes đầy đủ ở PROGRESS.

Cập nhật07/11: [DEVELOPMENT_COMMERCE](DEVELOPMENT_COMMERCE.md) bổ sung typed
`ContextBroker.quote_basket`, quote context/request linkage và projection promo
active đã kiểm nguồn. Chỉ1–2SKU khác nhau, qty1, tổng quote đơn vị chưa là checkout;
decision/all-query-claims không tự nâng. Provider/authorization/receipt thật vẫn
pending. Các snapshot dưới giữ nguyên như lịch sử.

Ngày 04/11/2026. Đây là phần đầu R7, hỗ trợ R4; không thay kết quả A,
không chạy C/D hoặc validation. `knowledge/1.0`, bốn decisions và strict BTC
TraceLog giữ nguyên. Không có provider/model của team: người dùng đã xác nhận
chưa có. Không dùng biến API key tình cờ tồn tại trong môi trường.

## Luồng và ranh giới tin cậy

```mermaid
flowchart LR
    N[NLP: lời caller đã che PII] --> H[Host / AgentHarness]
    I[Identity resolver + host authorization] --> B[ContextBroker local]
    H --> B
    B --> T[ToolRegistry: tên/args BTC]
    T --> S[ReferenceSession riêng của run]
    S --> M[BTCMockTools hiện có]
    B --> A[Attestation: MAC + request hash + source hash + TTL + chống replay]
    A --> K[KnowledgeService / worker deadline]
    K --> R[Repository + compiler + DenseRetriever + E5 hiện có]
    K --> V[model_view đã kiểm]
    T --> P[Public tool projection]
    V --> G[GroundedResponder optional]
    P --> G
    G --> O[Evidence-only nếu thiếu provider / lỗi]
    K --> L[Audit local ID/hash/rank]
    B --> L
```

- `KnowledgeService.search(request)` giữ API cũ; ngày/SKU caller vẫn là lời khai,
  không được biến thành dữ kiện đã xác minh. `context_broker()` là seam nội bộ
  cho trusted host; không công khai key hoặc endpoint ký dữ kiện cho caller.
- Broker chỉ lấy field thực có trong tool result, gắn hash phản hồi/backend và
  tool-call ID. `search_attested()` kiểm signature, request binding, nguồn, TTL
  90 giây và dùng một lần; worker kiểm lại. `{verified: true}` không hợp lệ.
  Đây không phải cơ chế chống mã Python độc hại cùng process; host giữ key.
- Resolver `src.memory.identity.resolve_identity` chỉ phân giải định danh.
  Repo chưa có xác thực khách thật; `authorize(identity)` **default deny**.
  Order status/update còn phải thuộc orders của đúng CRM identity. Chặn lookup
  chỉ theo phone vì backend status dùng OR; biết order ID không đủ quyền.
- Reference backend được pin bằng fingerprint của wrapper/adapters/broker/catalog.
  Nó là backend mô phỏng chính thức, không phải đơn thật. Adapter production mới
  phải có source/version verifier và authorizer thực; không tự đổi nhãn thành production.

## Field → source → trust

| Field | Nguồn đang có | Điều kiện tin / giới hạn |
|---|---|---|
| call_date | Host inject vào broker và reference session | Ngày nghiệp vụ tường minh; planner không được ghi đè `on`; không lấy ngày máy |
| order_created_on | `order.status.created_on` của đơn runtime do BTC tạo | Resolver + host authorization + membership; seed `date` không được promote thành created_on |
| received_on | Backend hiện không có | Không suy từ delivered/created_on; thiếu thì không kết luận còn hạn |
| SKU/variant của đơn | Dòng đơn `order.status.sku` | Cùng kiểm quyền và nguồn đơn; không lấy từ expected answer hoặc catalog để gán vào đơn |
| SKU catalog | Exact `catalog.search` product/variant | Xác minh tồn tại công khai, không chứng minh sở hữu đơn; hint NLP sai không được tin |
| Inventory | `inventory.check` tại call_date | Dùng `in_stock` thực, không xuất stock quantity; forecast đã qua chỉ gắn stale, không tự thành có hàng |
| Pricing | `pricing.get_quote` tại call_date, cùng qty/customer/basket context | Công thức mock nguyên bản; giữ giá sàn/expired/ineligible local; chỉ promo đã áp dụng và kiểm catalog/date được xuất |
| Tool result | Registry chuẩn, owned persistent backend | Canonical name/args giữ nguyên; chỉ success thật mới đáp ứng required tool; lỗi vẫn ở sidecar |
| Caller/NLP entity | Lời khai/hint | Không tạo provenance; NLP chịu redaction/chuẩn hóa trước broker, không truyền hồ sơ thô vào model |

Ngày đơn được xác minh có thể chọn chính sách cũ có điều kiện và changelog ngay
khi thiếu ngày nhận. Decision vẫn clarification, có `RECEIPT_SOURCE_UNAVAILABLE`;
không xác nhận quyền lợi hay thao tác đơn. Catalog lookup cũng không tự chứng minh
quan hệ entity/thuộc tính của bảng; gate A tương ứng vẫn mở.

## Tools, lỗi và deadline

`ToolRegistry.with_reference_session(session)` opt-in chín tên chuẩn:
`crm.get_customer`, `catalog.search`, `inventory.check`, `pricing.get_quote`,
`order.status`, `order.create`, `order.update`, `schedule.callback`, `handoff.transfer`.
Registry mặc định sáu tool cũ vẫn dùng được. Không sao chép công thức BTC.
`required_tools`, `missing_required_tools`, `unavailable_required_tools` được giữ;
thành công quote không tự thay decision thành answerable hoặc xác nhận đặt đơn.
Knowledge1.0 tạo đơn vẫn `handoff.transfer`; không thay bằng order.update.

- ReferenceSession chạy BTCMockTools trong process riêng, state riêng. Timeout
  terminate worker đang chạy và quarantine session, không tự restart/replay mutation.
  Cleanup chỉ state do session sở hữu. `outcome_unknown` không được báo success.
- Adapter generic trả deadline bằng daemon thread và quarantine adapter. Nó
  **không hủy được callback Python tùy ý**; backend/network production cần timeout/
  cancellation riêng. Không dùng cơ chế thread này làm bằng chứng hủy mutation.
- Service vẫn có worker deadline 45000ms thật và lỗi vận hành riêng; không fallback
  BM25. Lỗi context tool, dữ kiện sai schema hoặc nguồn giả xóa evidence, chặn model,
  có `OPERATIONAL_ERROR`; không tính thành refusal/clarification đúng.
- GroundedResponder có deadline và quarantine; SDK/provider tương lai phải đặt
  timeout/cancellation ở transport. Hiện chưa có provider thực để kiểm cancellation
  network. Exception chỉ xuất mã lỗi cố định, không chứa raw exception/credentials.

## Model, Memory và trace

Harness thêm optional `knowledge` và `grounded_responder`; không inject thì giữ
luồng cũ. `run_evidence_turn()` trả service/tool output độc lập khi thiếu provider.
`run_turn()` với RAG thiếu câu trả lời LLM hợp lệ ném `KnowledgeTurnIncomplete`,
output còn ở `last_knowledge_output`; không tạo BTC agent trace với TTFT giả.

Provider future implement `generate(payload) -> GeneratedAnswer(text, citations,
first_token_ms)` qua GroundedResponder. Payload chỉ có model_view, public tool
observations và Memory scalar được allowlist; không raw ranking/CRM/identity.
Citation phải thuộc evidence, lỗi tool/missing required tool chặn generation;
text rỗng/PII/injection/citation giả/action confirmation bị chặn. Kiểm cấu trúc và
citation **không chứng minh entailment hoặc chất lượng answer**; vẫn cần đánh giá
provider thật. Chưa có chế độ extractive hoặc LLM answer được nghiệm thu.

Full và baseline đều gọi broker/service với cùng cấu hình và nguồn. Chỉ full
được đọc/ghi Memory qua API cũ; baseline bỏ cả hai. `facts_used` chỉ giữ Memory
keys, không chèn chunk IDs. Unit test dùng Memory/provider giả ghi rõ.

Sidecar `rag-integration/1` link run/scenario/call/turn/request_id; raw audit chỉ
local. `export_knowledge_turn()` bỏ perception/raw tool args/results; không dump
output nguyên khối. `_local_calls` giữ canonical receipt thực cho local BTC trace
và evaluator alias ID; đây có thể chứa PII/giá nội bộ, không gửi provider/export
công khai. Owned setup order.create trong demo có ID thật từ backend, link call_1
→ call_2; đó không phải hành động của agent LLM. Strict BTC TraceLog không đổi.

TTFT provider đo từ lúc gọi provider; TTFT harness cộng phần thời gian RAG/tool
trước generation. Thiếu provider/telemetry thì TTFT `null`, không dùng retrieval
latency hoặc 0 thay. Total của evidence-only là latency tích hợp evidence/tool,
không phải benchmark 100 lượt agent.

## Chạy lại trong PowerShell

Thiết lập `RAG_DATABASE_URL` bằng cấu hình local của dự án và
`RAG_TEST_ADMIN_URL` cho endpoint được phép tạo DB test. Không in DSN/key.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.venv/Scripts/python.exe scripts/rag_stage_b_verify.py
.venv/Scripts/python.exe scripts/rag_stage_b_demo.py --ingest
.venv/Scripts/python.exe scripts/rag_stage_b_tools_demo.py
```

`--ingest` là lựa chọn có chủ đích khi manifest code đổi; dùng CLI/compiler/
LocalEmbedder/repository cũ, giữ snapshots. Lần sau cùng bytes/config dùng demo
không `--ingest`. Mỗi lượt lưu UUID artifact riêng, gồm failed attempts; không sửa
HEAD của artifact lịch sử. Không tải model khi pinned cache hợp lệ.
Verify dùng UUID DB do runner sở hữu, fail nếu skip/error; không sửa DB Memory thật.
Demo không đọc QA, không benchmark 40/20/60 và không thay nhãn.

## Điểm nối cho Vinh / Phụng

- Vinh: cung cấp lời đã che PII và entity với mức chắc chắn; ngày/SKU từ lời caller
  không gắn verified. Order ID/identity giữ local; host gửi order_id riêng cho broker.
- Phụng: inject knowledge broker vào cả full/baseline; nối authorizer từ kênh đã
  xác thực, approval cho mutation, provider/model/generation settings và telemetry
  thật. Không gửi raw `_local_calls`, audit hoặc hồ sơ vào model.
- Backend: cần received_on có nguồn ký nhận và linkage đơn; catalog không thay
  order line. Cần kiểm source/version verifier riêng khi chuyển khỏi reference mock.
- Chưa có dependency này vẫn dùng evidence-only/tool diagnostics. Không gọi
  default responder hoặc unit FakeProvider là live LLM, không xác nhận giao dịch.

## Gate và bằng chứng

Build được kiểm có 331 regression pass, không skip/error/failure (382,88s),
23 test chặng B nằm trong suite; số test này không chấm chất lượng answer.
Lượt trước bị hash guard bắt code đổi khi chạy, giữ log tại
`reports/rag/r4/fa90db90a7734bbead09da702444a0cb/`; lượt build cố định tại
`reports/rag/r4/d6d720b37e924a078587e11dc30fc9f5/`.

Bằng chứng local trong `artifacts/rag/stage-b-20261104/`:

- `live-f54eb1b5420c42d8b3d1c7d6dd164318.json`: DB/E5 thật, 20 lượt = 10 ca ×
  hai mode, 4 lỗi service thật (version cũ, cờ giả, replay, backend hash sai),
  không QA/LLM. Hai đơn setup chỉ được tạo trong session BTC do run sở hữu.
- `tools-9305fb03f88e4f1bbcdb082801e30af9.json`: 7 probe tool thật: promo hết
  hạn không áp dụng, inventory tại ngày gọi, unknown SKU, thiếu quyền đơn,
  ghi đè ngày, fingerprint session giả cũ, deadline transport. Probe deadline
  trả timeout trong 16ms với budget đã cạn, worker bị hủy và session quarantine;
  không khẳng định hàm BTC đã bắt đầu. Unit slow-worker có marker riêng chứng
  minh hủy tác vụ đang chạy; không gọi đó là thời gian thực của backend BTC.
- `review-fe846e42bf104b0db2efdd5369dc591c.json`: đối chiếu đủ20 model_view với
  compiler/projection/source hashes; hai mode cùng result/observations. Review
  Codex, không phải review answer/human độc lập hoặc benchmark mới.
- `checks-8002ec50ac5040bda95d04c79a0ce552.json`: active version mới
  `802222aa24ed9e338a1852ed2951acd6a19f74cc4678590e8f44f4181df5ba98`, 97 vectors,
  manifest khớp code; snapshot A còn nguyên. Input set giống A, max chênh vector
  lưu DB là0,0 (so stored/stored, không gọi là fresh-process recompute).
  Memory, protected source bytes và migration0001..0005 không đổi.

Ca `past_forecast` dùng cách hỏi “Xiaomi 4 Pro có hàng hiện tại chưa?” vẫn
abstain và chặn tool vì intent coverage. Probe inventory trực tiếp có dữ kiện
thật tại ngày gọi; không lấy forecast cũ suy tồn kho, không dùng probe này che
lỗi routing. Ca giá + tồn kho chỉ chạy đủ ba tool nhờ host demo chỉ định; service
stock intent chưa tự yêu cầu pricing cho mọi đa ý. Hai ca catalog đúng/sai đều
clarification; xác minh tồn tại SKU chưa đóng gate row/entity/claim binding.
Sau tool, decision service ban đầu giữ nguyên; protocol sinh answer chỉ từ tool
chưa nghiệm thu. Đây là các giới hạn thật cần tiếp tục, không phải provider pass.

Gates tách biệt: service DB/E5; context mô phỏng có nguồn; tool reference;
authorization production; receipt; provider; agent; chất lượng A/R4/R5.
Production auth, received_on, provider và real agent vẫn mở. Q57/Q43, claim/entity
coverage và targets retrieval/multi-hop A không tự đóng bởi việc nối tool.
Chưa đủ điều kiện freeze/validation C hoặc nghiệm thu R7/R8.

Commit gợi ý sau khi tách/review thay đổi A còn trong working tree:

1. `feat(rag): verify tool-sourced context`: tools + broker `knowledge.py` +
   service/trust. Những file này cần đi cùng vì fingerprint và trusted boundary
   tham chiếu lẫn nhau; không commit riêng session còn thiếu broker.
2. `feat(agent): inject grounded knowledge`: harness/responder + regression B.
3. `test(rag): record stage B evidence`: demo/verify/review/check scripts, tài
   liệu và artifact B an toàn. Không stage reports thô, cache/model hoặc debug.log.

Service/PROGRESS có cả thay đổi A/B: review theo hunk khi chia commit. Người dùng
tự commit/push; đổi HEAD thuần túy không yêu cầu sửa artifact hoặc reingest.
