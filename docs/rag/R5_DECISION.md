# R5 — Ablation development, chưa đạt nghiệm thu chất lượng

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
