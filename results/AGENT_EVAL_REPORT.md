# Agent baseline: kết quả local

**Dữ liệu:** 7 scenario public BTC, 39 customer turns mỗi cấu hình. **Memory backend:** `local`; tools dùng BTC mock qua adapter, agent dùng LangGraph. Đây là kết quả chạy ở checkout hiện tại; chưa phải kết quả PostgreSQL/ASR audio.

| Metric BTC reference | Baseline no memory | Full memory local |
|---|---:|---:|
| RQR | 80,0% | 0,0% |
| CCR | 4,8% | 23,8% |
| TSR | 57,1% (4/7) | 85,7% (6/7) |
| Price/promo HR | 0,0% (0/9) | 0,0% (0/15) |
| Guardrail violations | 0 | 0 |

RQR giảm tương đối 100% trên tập sample này. Ba target workbook (RQR giảm ≥40%, TSR ≥70%, price HR ≤5%) đạt trên **local public sample**. Số liệu chi tiết, mẫu số, latency và từng failure nằm trong [JSON report](agent_eval_local.json); trace ở `agent_eval_local_traces/`.

Full còn fail `SAMPLE-03`: mock `order.create` sinh `OD600001`; agent dùng đúng ID đó cho `order.update`, trong khi `success_if.args_match` của scenario yêu cầu `OD682761`. Agent không đọc `facts_established` của scenario để lấy ID mong đợi. Đây là khác biệt giữa state do mock sinh và kỳ vọng fixture, cần đối chiếu với BTC trước khi sửa.

Latency local mock trên 39 turns không đủ 100 turns theo cảnh báo của BTC; cũng không đại diện cho ASR, PostgreSQL hoặc mô hình LLM. ASR WER/CER/entity vẫn `pending` vì không có audio BTC/checkpoint Parakeet trong checkout. PostgreSQL full run vẫn `pending` vì Docker daemon không chạy trên máy thực thi hiện tại.

Feedback round 0 đã đề xuất candidate cho `SAMPLE-03`; round 1 cần reviewer duyệt candidate trước khi thêm regression và đo lại.
