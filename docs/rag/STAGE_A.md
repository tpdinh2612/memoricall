# Chặng A — sửa evidence policy, 04/11/2026

**Bản tiếp nối mới nhất:** [DEVELOPMENT_PRODUCT_CONTEXT](DEVELOPMENT_PRODUCT_CONTEXT.md),
policy9 và live40dev67,95% evidence R@5. Sửa multi-mention/source budget đã có
demo17ca, không tăng điểm dev hoặc đổi ranking. Phần dưới giữ số liệu chặng A
ban đầu, không phải trạng thái runtime hiện tại.

Phạm vi: hoàn thiện R4/thí nghiệm R5 trên 40 development. Không chạy B–D,
validation 20 hoặc benchmark đủ 60, không có responder/answer LLM. Contract
knowledge/1.0 và bốn decisions giữ nguyên. Không đổi ranking, hybrid/fuzzy/
reranker/ANN vẫn tắt. Kết quả thực và run IDs ở PROGRESS.

## Baseline tái kiểm

`scripts/rag_r5_development.py`, report
`artifacts/rag/r5-20261103/development-7dd60973c8c447e0aaf60abd48d26ba0.json`, exit 0.
40 request mỗi backend, 0 errors. Dense fraction R@5 80,77%, any-hit R@5 84,62%,
full multi-hop 75%; evidence fraction R@5 26,92%, evidence full multi-hop 0%.
BM25 fraction R@5 78,21%, full multi-hop 62,50%, evidence fraction R@5 26,92%.
Warm p95 BM25 204ms, dense 672ms; latency khác các lần trước theo tài nguyên.
Không suy semantic correctness từ các chỉ số này.

`artifacts/rag/stage-a-20261104/baseline.json` giữ hash report, context/source/
inputs và Memory trước sửa. DB precheck hiện tại chỉ đọc thành công; không suy
DB sống từ artifact cũ. Model cache pin được dùng offline; không tải mới.

## Thiết kế sửa

- Policy `bound-claims/3` xử lý lựa chọn tool trước các từ đa nghĩa đổi/trả:
  trade-in, gift/combo promotion, tổng giá, callback và hàng đang hết. Đây là
  khuyến nghị tool, không phải gọi tool hoặc xác nhận nghiệp vụ.
- Bổ sung claim cho bảng size, COD confirmation và recommendation phòng/CADR.
  Claims từ body nguồn, header chỉ định phạm vi; bộ matcher vẫn hữu hạn.
- Chuẩn hóa cú pháp/quan hệ có kiểu: conjunction, xóa dữ liệu cá nhân→xóa hồ sơ,
  câu chọn size và thông tin đầu vào đo đạc. Không tăng tập stop words cũ để
  làm từng câu pass. Tên sản phẩm/thuộc tính lạ vẫn là content bắt buộc.
- Giá trị đề xuất trong câu hỏi sửa tiền đề về thời hạn refund hoặc COD không
  là evidence. Chỉ bỏ vai trò giá trị đó trong scope của claim đã định kiểu;
  body nguồn vẫn phải chứng minh predicate/unit. Không sửa đáp án, không dùng
  ngày giữ đơn cho refund/đổi trả/thanh toán. Service không tự xuất con số trả lời.
- Thuộc tính văn xuôi ràng buộc vào block của subject; nhiều entity hoặc subject rút gọn không bind được thì fail closed; không lấy pin AA/cân nặng
  của sản phẩm bên cạnh. Table friendly-name→SKU chưa có provenance/mapping đủ
  thì clarification/catalog, không tin sku_refs caller như kết quả tool.
- Trace local bổ sung claim witness IDs/body hash; không có raw text hoặc query
  trong witness. Model_view chỉ chứa evidence đã kiểm quyền/ngày/nguồn/PII.

## Đánh giá và giới hạn

`scripts/rag_stage_a_compare.py --before <baseline> --after <candidate>` kiểm
đúng 40 IDs ở evaluator, request context/source/input set khớp; báo raw ranking
giữ nguyên hay thay đổi, metrics trước/sau và decision/evidence thay đổi.
QIDs chỉ ở evaluator/report, không đi vào service. Cải thiện policy và ranking
phải được quy về đúng tầng, không dùng một loại score làm xác suất answerable.

Unit tests dùng fake ranking/repository để kiểm cơ chế; compiler/tokenizer thật.
Nghiệm thu phần live dùng DB/E5 thật và demo request→result→model_view. Report
Codex review là kiểm nguồn của agent, không phải review answer độc lập bởi người.

Nguồn ngày nhận/SKU trên đơn chưa có: vẫn cần B. Quote/inventory/callback/
trade-in cần backend xác minh, không nằm trong phép đo service độc lập A.
Q57 và Q43 giữ tranh chấp; COD scoring theo Q&A câu 9 đã giải đáp, giao dịch vẫn
theo tool. R4/R5 chỉ được đóng gate nào có bằng chứng; chưa phải full RAG pass.

## Kết quả build cuối

Baseline trên đây được so trực tiếp với
`artifacts/rag/r5-20261103/development-b7cfea476e804bea8e26af35090ad7b7.json`.
Comparison: `artifacts/rag/stage-a-20261104/comparison-4afcca84141c4e63b2dfc14377880f0b.json`.
Hai backend đều đúng 40 requests, 0 operational errors, 0 validation. Request/
context, source và embedding input hashes khớp; ranking giữ nguyên từng parent.
Code/config khác nên corpus mới riêng, không tái sử dụng sai version cùng space.

| Mode | Ranking fraction R@3 / R@5 | BTC any-hit@5 | Full ranking multi-hop@5 | Evidence fraction R@5 trước → sau | Warm p95 sau |
|---|---:|---:|---:|---:|---:|
| BM25 | 71,79% / 78,21% | 84,62% | 62,50% | 26,92% → 42,31% | 234 ms |
| Dense | 73,08% / 80,77% | 84,62% | 75,00% | 26,92% → 44,87% | 610 ms |

Evidence any-hit@5 BM25 46,15%, dense 48,72%; evidence full multi-hop vẫn 0%.
Denominator 39 có retrieval labels, 8 multi-hop; vẫn thực thi cả 40 mỗi backend.
Không đổi sang any-hit để vượt target fraction recall. Dense 13 answerable,
20 clarification, 6 abstain, 1 handoff; BM25 14/19/6/1. Q41 BM25 dùng QT-01
answerable như guidance sửa tiền đề, dense dùng VC-03+related và đề nghị quote;
độ thận trọng theo selection còn khác, không suy số answerable là số answer đúng.
Q14 BM25 chọn hai parent, dense chọn child bảng; cả hai còn cần catalog binding.

Cold request đầu warm-up BM25 13328ms, dense 13562ms. Ba warm-up loại khỏi p95.
Số đo phụ thuộc tài nguyên/process cùng chạy trên máy, không phải benchmark
latency cô lập hoặc bằng chứng thay policy giúp tăng tốc. Không so TTFT/total
agent với service latency. Không thêm model/reranker/ANN hoặc bật hybrid.

Regression cuối **265 passed, không skip/error/failure, 245,22s**, report
`reports/rag/r4/9d761e606fe944ee9f3ec45417afe116/`. Demo cuối DB/E5 thật:
`artifacts/rag/stage-a-20261104/live-ec70f411bd304628803c1f447475c454.json`,
**34 service cases + 4 smoke + 5 failures**, exit 0. Lượt này active đã đúng version
nên không có failure reingest-required ở live DB; các lượt trước trong thư mục
giữ case đó. Recompute 97 passage sai số 0,0. Chỉ failure DB UUID do run sở hữu
được thay/lock/corrupt để thử lỗi; không reset Memory/DB người dùng.

Nguồn cuối dense `53fc9d1d0f6bf337476b0fb9cf274425d77da053c489f707047f008009a5837b`,
config `db10c5319ed104287d5e4f40b5c32c0698f922483f1a1c17e68488904fc8668b`.
BM25 corpus riêng `cc84ffffa36bfa708dcd3e3ea09959fcde8998764888f6b5dc5d6eb9bce5a696`.

## Review đủ 40, readiness và việc còn mở

`artifacts/rag/stage-a-20261104/development-review-b7cfea47.json` liên kết query,
before/after, evidence/tools/warnings, ranking và ghi chú nguồn từng ca. Hash
nguồn của mọi evidence được đối chiếu lại. Reviewer là Codex, không phải human
review độc lập. Không có verdict final answer vì không có responder trong A.

Đã sửa nhận dạng/selection cho size hết hàng, chọn size, COD nhiều ý, privacy
guidance, trade-in/quote/stock/callback/combo routing và correction thời hạn.
Negative cases chặn mượn pin AA/cân nặng Medela cho Spectra, source/projection giả,
ngày phiên bản, unknown attribute, PII/injection, timeout. Yêu cầu xóa thực tế
handoff, không nói đã xóa. Ngoại lệ CL-04 chỉ được đánh dấu cho brand có trong
scope nguồn, không áp dụng warning Karofi/Kangaroo cho Xiaomi.

Recommendation kiểm cả bounds và dấu `<` ở “dưới 15 m²”, chuẩn hóa số/đơn vị
liền/rời. Không tự lấy 2,7m khi thiếu chiều cao. Nguồn có điểm cần đối chiếu:
FAQ-01 nói dưới 15m² có Mini, trong khi SP-AIR-01 và catalog cho Mini tối đa 12m².
Theo quy tắc `room_area_m2` trong FAQ, phải kiểm catalog, không tự sửa nguồn BTC.
Guard room/catalog và caller SKU chưa verified giữ clarification có evidence.

**Chặng A đã triển khai và đo phần độc lập; quality gate R4/R5 vẫn mở.**
Giữ dense là best measured service, không phải cấu hình production đạt target.
Không có source-grounded bằng chứng để đóng các phần sau bằng số tests/Recall:

- Table row/column/entity binding chưa hoàn chỉnh: Q14/Q34 có thể clarification
  thừa; cần mapping/catalog thực và kiểm từng thuộc tính, không tin caller SKU.
- Q23/Q33/Q37/Q59 còn partial claim coverage: tool routing tốt hơn abstain nhưng
  chưa là giải thích đầy đủ policy/calendar/combo/math và chưa hoàn thành tool.
- Q30 thiếu chiều cao/capacity verification; Q42/Q43 cần ngày/receipt có provenance.
- Q57 semantics basket/quote vẫn mở; numeric result phải đến từ backend nguồn.
- Full multi-hop evidence 0%, raw ranking chưa đạt target; chưa có answer/agent.

Có thể sang **B để giải quyết nguồn/tool/provider** khi được yêu cầu. **Chưa sẵn
sàng freeze để chạy validation C.** Không tiêu validation để chữa những lỗi đã
biết từ development. Source/date/provider thiếu không được bịa hoặc dùng test
double để đóng gate; matcher cục bộ hiện tại vẫn không là entailment tổng quát.

## Lệnh demo và tái lập

```powershell
# DB URL qua môi trường; model cache đã pin, dùng offline.
.venv/Scripts/python.exe scripts/rag_r4_demo.py --output-dir artifacts/rag/stage-a-20261104
.venv/Scripts/python.exe scripts/rag_stage_a_compare.py --before artifacts/rag/r5-20261103/development-7dd60973c8c447e0aaf60abd48d26ba0.json --after artifacts/rag/r5-20261103/development-b7cfea476e804bea8e26af35090ad7b7.json
```

Demo tạo report UUID mới. Chỉ thêm `--ingest` khi cần activate build mới và
`--failures` khi chạy DB UUID negative với quyền CREATE DATABASE. Runner regression
dùng RAG_TEST_ADMIN_URL; log UTF-8 (`PYTHONIOENCODING=utf-8`).

Lịch sử lượt warm-up operational failure giữ ở `operational-attempts.json`.
Một regression trước sửa unit spacing có 1 failure; runner gặp lỗi in cp1258
nhưng XML/log đã lưu. Không dùng lượt failed đó làm gate đạt. Build cuối đã
chạy lại với UTF-8 và source normalization đúng; checks-locked-build.json ghi bằng chứng.

Commit đề xuất, không tự thực hiện:
`fix(rag): bind evidence to query subjects`,
`test(rag): compare development policy trials`,
`docs(rag): record stage A evidence`.
