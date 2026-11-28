# Kết quả kiểm định M1 tại checkout ngày 28/11/2026

## Kết luận để đưa vào báo cáo

Đã chạy thử hệ thống live với `gpt-5-nano` trên PostgreSQL thật, hai cấu hình `full` và `baseline_no_memory`, cùng catalog 136 SKU và cùng policy RAG dense. Một kịch bản public gồm hai cuộc gọi liên tiếp đã hoàn tất 2/2 lượt cho mỗi cấu hình, không có lỗi runner. Cuộc gọi thứ hai của `full` lấy được Call Brief chứa tóm tắt cuộc trước; Baseline không có tóm tắt đó. Đây là **smoke eval**, chưa phải kết quả nghiệm thu M1: thiếu bộ 20+5 kịch bản đã khóa, nhãn đánh giá độc lập và audio/gold đủ ngưỡng.

## Số đo live đã có

| Cấu hình | Call | Call Brief (ms) | TTFT chat (ms) | Tổng thời gian chat (ms) | Memory MCP events |
| --- | --- | ---: | ---: | ---: | ---: |
| Baseline | 1 | 1.027 | 192.695 | 197.658 | 0 |
| Baseline | 2 | 968 | 15.760 | 18.755 | 0 |
| Full | 1 | 2.287 | 23.178 | 24.613 | 2 |
| Full | 2 | 570 | 19.590 | 21.474 | 2 |

Call Brief quan sát được 4/4 dưới mốc 5 giây. TTFT quan sát được 0/4 dưới mốc 3 giây; tổng thời gian quan sát được 0/4 dưới mốc 8 giây. Chỉ có hai lượt mỗi cấu hình, chưa đủ 100 lượt sau warm-up để công bố p95 M1. Lượt Baseline đầu tiên rất chậm và được giữ trong mẫu; không loại ngoại lệ này để làm đẹp kết quả. Trace và manifest: [`public-smoke-gpt5nano-long-20261128-741dc306`](public-smoke-gpt5nano-long-20261128-741dc306/).

## Chỉ số M1 bắt buộc

| Chỉ số | Trạng thái | Lý do |
| --- | --- | --- |
| RQR | Chưa chấm | Thiếu annotation độc lập cho từng câu hỏi và chưa có 20+5 scenario frozen. |
| CCR | Chưa chấm | Thiếu danh sách fact bắt buộc, giá trị/thời điểm gold và đánh dấu fact được dùng đúng. |
| TSR | Chưa chấm | Thiếu `success_if` đã duyệt cho 71 call trong bộ draft. |
| HR giá/khuyến mãi | Chưa chấm | Thiếu kiểm claim với nguồn catalog/policy tại ngày call; backend hiện dùng ngày máy. |
| WER/CER, Entity Accuracy | Chưa chấm | BTC có 4 gold công khai nhưng 0 cặp audio; chưa có ≥20 file team với gold độc lập được khóa. |
| Call Brief, TTFT, Total p95 | Chưa nghiệm thu | Có 4 số đo quan sát, cần ≥100 lượt sau warm-up và đúng định nghĩa đo. |

## Cổng dữ liệu vừa kiểm lại

- `scripts.validate_post_split`: exit 0; Dev 183 hội thoại, Test 120; 23 tệp audio đọc được, không lỗi file. Audio tổng 15,15 phút, còn thiếu tối thiểu 17 cuộc và 44,85 phút so với ngưỡng 40 cuộc/60 phút.
- `eval.freeze_scenarios`: exit 1 tại `M1-DRAFT-C002` vì chưa được duyệt. Có 25 candidate gồm 20 thường và 5 hard, nhưng 71 call thiếu nhãn `success_if`, ground truth, carry-over, must-not-ask và xác nhận replay. Không có `test_set/m1_frozen/_manifest.json`.
- Paired smoke manifest: `status=needs_annotation`, `scoring=blocked`, mỗi arm hoàn tất 2/2 lượt, 0 lỗi. Không điền giá trị giả cho RQR/CCR/TSR/HR hoặc dùng trace fixture cũ làm điểm M1.

## Việc cần làm trước khi có điểm M1 chính thức

1. Duyệt độc lập 25 candidate, bổ sung gold và khóa `test_set/m1_frozen/` trước khi xem kết quả chính thức.
2. Bổ sung audio/gold đủ ngưỡng; ghép ID, thời lượng, transcript và entity rồi chạy ASR local.
3. Sửa đường business tool/RAG nhận ngày lịch sử của scenario; chạy Full/Baseline trên hai DB eval sạch từ cùng snapshot.
4. Review trace theo schema BTC và chạy `--export-reviewed`, `--score-only`; đo ≥100 lượt sau 3 warm-up để báo p50/p95.

Nguồn kiểm chứng: [`post_split_validation.md`](../dataset/post_split_validation.md), [`scenario_coverage.md`](../dataset/scenario_coverage.md), [`RUN_M1.md`](../../docs/eval/RUN_M1.md), và manifest/JSONL trong thư mục smoke nêu trên.
