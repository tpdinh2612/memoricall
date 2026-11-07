# R5 — Ablation development, chưa đạt nghiệm thu chất lượng

## Lượt tiếp nối 07/11 — policy9, giữ dense

`development-ef6b17a6d39148e1b1a49824a84df8e4.json` đo lại40dev/mode:
ranking/model_view/decisions không đổi so policy8,0operational errors. Source,
embedding inputs và request context cùng nhau; mỗi full config có corpus riêng.
Evidence Recall@5=67,95%, full6/8; dense raw80,77%, RRF raw87,18%.
Warm service p95 BM25/dense/RRF=172/312/360ms. Chưa đạt targets80/90/80;
không đổi default hoặc hạ target. Không có answer LLM để chấm.

Policy9 sửa phạm vi từng lần nhắc tên và ưu tiên nguồn sản phẩm đã nêu trước
offers bổ sung trong budget sau guidance bắt buộc. DB/E517paraphrase ngoài QA
chứng minh thêm nguồn cho sản phẩm thứ hai; đây là cải thiện selection, không
phải cải thiện ranking hoặc điểm40dev. So live trước/sau cùng request/ranking
ở `product-context-20261107/comparison-07c95bb24609415593ad92742f1342f3.json`.
Giữ artifact demo draft thất bại; không sửa fixture/labels để biến nó thành đạt.

Current config `66437775ac822ca4918e6b3fe5924d7a1ff7531a78dc5960b140840336efecea`,
corpus `4701275e26a84d881e4e5656d968e81e87f39322fdf85e254586be8370a57ad2`.
Readiness `readiness-b07857602752477e882c11ef39344999.json`:freeze_C=false.
Fuzzy/reranker/ANN không bật; snapshot/model/cache/source cũ được giữ.

## Mốc trước 07/11 — policy8 không đổi ranking

[DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md) và PROGRESS ghi
final `development-4034d96e8ec14e2b8109a3f7f958edc5.json`:40dev/mode,0errors;
policy source context giúp evidence Recall@5=67,95%, full6/8. Ranking từng parent
giữ nguyên so policy7. Cả3modes có cùng evidence/decisions; RRF vẫn là best
measured raw87,18% nhưng dưới80/90/80, chưa có lý do đổi default dense.

Candidate20/expanded60/deadline45000ms giữ nguyên; không bật fuzzy/reranker/ANN,
không tải model mới. Từng full config có corpus riêng; auxiliary products hash
được thêm có chủ đích, source/input/request context được đối chiếu. Metadata
anchors/SKU/category không lấy từ QA. Không xem Recall hoặc446tests là answer
correctness hay R4 passed; readiness freeze_C=false. Các quyết định và số đo
bên dưới giữ nguyên như lịch sử, không sửa artifact để khớp HEAD/code mới.

## Quyết định mới nhất 07/11 — RRF live vẫn là trial

[DEVELOPMENT_COMMERCE](DEVELOPMENT_COMMERCE.md) ghi số đo cuối:
`development-2a80d6794202480e89b4479ff97fbe26.json`,40dev/mode,0errors. RRF thật
k30/lexical0,5 đạt raw Recall@5=87,18%, cao hơn dense80,77%; full multi-hop75%
và R@3=75,64% vẫn dưới targets. Evidence sau policy cùng64,10%, không tự chọn
hybrid. Default dense20/60/45000ms, fuzzy/reranker/ANN vẫn off/not_run. Cùng
source/input/context, mỗi full config có corpus riêng; audit component gốc giữ.
Các số replay và ghi nhận dưới đây là lịch sử, không thay bằng run mới.

## Quyết định trước — 07/11/2026

Chọn policy `bound-claims/6`, giữ dense 20/60 và deadline45000ms. Đây là sửa
selection/conditional guidance, **không phải trial ranking**. So baseline mới
`development-ff9294216bd34289ad3415ce3be5a43b.json` với final
`development-fec54e08ed4a40319d835dd4662d0fef.json`: source/input/context khớp,
raw ranking không đổi,0 operational errors/40dev mỗi mode. Dense evidence R@5
46,15→56,41%, BM25 43,59→53,85%; full evidence multi-hop1/8→4/8 cả hai. Decision
counts không tăng answerable. Conditional evidence không phải answer correctness.

Giữ trial trung gian `development-61682f348d654b199421a1a9ca01476f.json` có lỗi
BM25 bỏ sót sibling bảng; bản cuối dùng manifest để bổ sung child cùng parent
trong budget, không sửa audit ranking. Chi tiết [DEVELOPMENT_GUIDANCE.md](DEVELOPMENT_GUIDANCE.md).
Không suy chất lượng từ số test; regression cuối377pass và live demo được
ghi riêng ở PROGRESS. Không thay mục tiêu để chọn cấu hình pass.

Raw dense R@3/5 73,08/80,77% và full multi-hop75% vẫn dưới targets80/90/80.
Không có bằng chứng mới để chọn runtime hybrid. Fuzzy/reranker not_run, ANN off;
không tải model mới trên máy16GB đang ít RAM khả dụng. RRF lịch sử chỉ là replay.
Không freeze C, không validation. Các đoạn bên dưới là lịch sử, giữ nguyên.

**Bàn giao mới nhất chặng A (04/11):** xem [STAGE_A.md](STAGE_A.md). Baseline
được tái đo trên 40 dev trước sửa, so cùng request/context/input set sau sửa.
Raw ranking giữ nguyên; dense evidence fraction R@5 tăng 26,92% → 44,87%,
BM25 → 42,31%. Evidence full multi-hop vẫn 0%; không có cấu hình đạt target.
Policy hiện tại bound-claims/3, dense giữ 20/60, 45000ms; không bật kỹ thuật mới,
không chạy validation. Các bảng bên dưới là lịch sử trước A, không ghi đè.

## Kết quả mới nhất — tiếp tục 04/11/2026

Policy hiện tại `source-claims/2`, config hash `504d89bd…`, dense corpus
`ba1094b4…`. Xem [BTC_CLARIFICATIONS.md](BTC_CLARIFICATIONS.md).
Report mới: `artifacts/rag/r5-20261103/development-0a9bf3a30bd84e06929d316d1fa08ba2.json`.
Mỗi mode chạy đủ 40 development, 0 operational error, 0 validation. Source sets,
input sets và request/context hashes khớp giữa hai trial. Manifest đầy đủ và
model_view thật được lưu; không có answer LLM/agent. Báo cáo cũ bên dưới giữ
nguyên để đối chiếu baseline trước khi sửa policy.

| Trial mới | Fraction R@3 | Fraction R@5 | BTC any-hit@5 | Full multi-hop@5 | Evidence fraction R@5 | Warm p95 |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 71,79% | 78,21% | 84,62% | 62,50% | 26,92% | 750 ms |
| Dense | 73,08% | 80,77% | 84,62% | 75,00% | 26,92% | 719 ms |
| Weighted RRF k=30, dense=1/BM25=0,5, offline | 75,64% | 87,18% | 92,31% | 75,00% | chưa đo | chưa đo |

RRF grid cố định: k=10/30/60, lexical weight=0,25/0,5/1; giả thuyết là giảm
ảnh hưởng lexical để tránh mất multi-hop như equal RRF trước. Cả 9 replay đều
không đạt mục tiêu nội bộ fraction Recall@5 90% / full multi-hop 80%. Không
chọn runtime hybrid chỉ vì BTC any-hit vượt 90%; không hạ metric/targets.
Replay dùng ranking thật, chưa chứng minh safety/latency của hybrid service.

Mỗi backend: 10 answerable, 21 abstain, 8 needs_clarification, 1 handoff.
Evidence Recall cải thiện do sửa policy, raw ranking không đổi. Full multi-hop
evidence vẫn 0%. Cold request đầu warm-up: BM25 29719 ms, dense 34937 ms;
warm p95 tính sau 3 warm-up. Đây là phép đo trên máy hiện tại, không phải SLA.

Review 40 ca ở `artifacts/rag/btc-review-20261103/development-review.json`:
15 ca còn lỗi coverage/intent; không tính chúng là refusal đúng. Review của
Codex dựa nguồn/service, không phải review answer độc lập bởi người. Ví dụ lỗi:
size hết hàng, COD nhiều ý, chọn size, quy trình xóa, thu cũ đổi mới, tư vấn phòng,
lịch callback, bundle, sửa tiền đề hoàn tiền, tổng giá cần tool. Không thêm nhánh
theo QID. Q57/Q43/provenance vẫn mở; COD scoring đã được nguồn mới giải đáp.

**Quyết định cuối:** giữ dense baseline 20/60, deadline 45000 ms; chưa có cấu hình
đạt chất lượng. Fuzzy/reranker not_run, ANN off; RAM khả dụng lúc precheck khoảng
1,1 GB không phù hợp tải thêm reranker lớn. Cần xử lý claim/scope/entity rộng hơn
và đo lại development trước R6; không tuyên bố hoàn chỉnh R0–R5. Lần tiếp tục đầu
gặp DB dừng đã bị precheck chặn (exit 1), sau đó khởi động container hiện có và
chạy lại exit 0. Memory/checksum/bytes BTC giữ nguyên theo final-state.json.

## Baseline lịch sử ngày 03/11

Lệnh đã chạy, exit 0:

```powershell
.venv/Scripts/python.exe scripts/rag_r5_development.py
```

Report: `artifacts/rag/r5-20261103/development-36689f75614f4bbdbcf032b519fc115c.json`.
Hai cấu hình DB/model thật, cùng 40 development theo manifest 40/20, cùng query/
context và input set hash. Không gửi QID/nhãn/SKU gold/expected answer vào service.
Ngày gọi REF 15/10 từ catalog, không bịa ngày đơn/nhận. 20 validation không chạy;
không benchmark 60 QA hoặc sinh answer/agent. Lỗi/missing vẫn ở mẫu số.

| Cấu hình | Recall@3 ranking | Recall@5 ranking | Multi-hop full@5 | Evidence Recall@5 | Warm service p95 |
|---|---:|---:|---:|---:|---:|
| BM25 thật | 71,79% | 78,21% | 62,50% | 2,56% | 109 ms |
| Dense thật | 73,08% | 80,77% | 75,00% | 2,56% | 297 ms |
| RRF k=60, fusion ranking offline | 75,64% | 84,62% | 62,50% | chưa đo | chưa đo |

Mẫu số retrieval 39 câu có nhãn, multi-hop 8; mỗi trial chạy đủ 40, 0 lỗi vận
hành. Ranking gộp parent trước top-k; Recall là tỷ lệ relevant parents tìm được,
không phải any-hit. Ba warm-up không nằm trong p95; cold request đầu của warm-up
BM25 5922 ms, dense 7782 ms. RSS là mẫu sau request, không phải peak liên tục.
Số đo trên máy/hardware trong artifact, không chứng minh full acceptance trên
60 câu hoặc agent latency. Không cộng latency fixture vào số đo thật.

## Quyết định

Giữ **dense baseline** và cấu hình hiện tại, chưa chọn cấu hình production đạt
chất lượng. Dense tốt hơn BM25 ở Recall@5/multi-hop trong development này;
BM25 nhanh hơn nhưng không đạt mục tiêu retrieval. RRF có lợi Recall tổng nhưng
làm multi-hop giảm, vẫn dưới target Recall@5 90%/multi-hop 80%. RRF chỉ là phép
fusion thử trong evaluator từ ranking thật; **chưa có hybrid service/safety/
latency được nghiệm thu**, không bật mặc định và không gọi là service hybrid.
Không cần tích hợp runtime một cấu hình chưa đủ bằng chứng chọn.

Fuzzy not_run: chưa có thí nghiệm lỗi ASR/typo riêng đủ căn cứ. Reranker not_run:
nút thắt lớn là coverage/evidence policy, chưa có cơ sở tải model mới để chữa
lỗi đó. ANN off: chỉ 97 vectors, exact search hiện tại. Không nói các kỹ thuật
chưa chạy “thất bại”; không tự hạ target hoặc tune validation.

30 abstain và 10 needs_clarification ở **mỗi** trial; 0 answerable. Đây không
phải 30 refusal đúng: không có verdict answer/decision đầy đủ. Evidence sau
policy chỉ 2,56% cho thấy Recall của ranking không phản ánh service trả lời được.
Các nhóm nguyên nhân cần xử lý riêng: intent chưa hỗ trợ, scope lexical quá
hạn chế, thiếu ngày/provenance, version/disclosure hợp lệ bị loại, evidence
multi-claim/dependency budget. Không vá nhánh theo QID hoặc nới an toàn để nâng số.

`demo.json` là query thật hai backend trên cùng corpus: dense vẫn có bản cũ
đứng đầu; BM25 với paraphrase này cũng có distractor. Không có demo cải thiện
service được công bố. Lỗi baseline được giữ nguyên để trình bày.

Config hiện tại được giữ bytes/hash trong report (mode dense, budget 20/60,
deadline 45000 ms); config/model/lock/split/targets không đổi. Corpus BM25 riêng
`b2e5bae6…`, dense `4fe775cd…`; cùng input set, cả hai có vectors đúng space.
Active cuối trả về dense; Memory fingerprint không đổi. Không reuse version
chỉ vì cùng model. Không dùng commit HEAD mới thay vào artifact lịch sử.

R5 đã thực hiện so baseline và thí nghiệm RRF ranking; **gate chọn cấu hình đạt
chất lượng chưa đạt**. R4 vẫn in_progress. Không bắt đầu R6–R8. Bước tiếp theo
là thiết kế lại kiểm claim/evidence tổng quát và review nguồn/context độc lập,
đồng thời giữ clarification cho dữ kiện đơn chưa xác minh. Chỉ khóa cấu hình
để nghiệm thu R6 sau khi có căn cứ chất lượng; bản baseline hiện tại chỉ khóa
để tái lập thí nghiệm này.
