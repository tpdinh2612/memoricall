# Implementation Plan: Baseline System Agent + Metrics

**Status:** User đã duyệt triển khai ngày 2026-10-24. Code và local public-sample evaluation đã thực hiện; PostgreSQL/ASR audio vẫn chờ runtime và dữ liệu.

## 1. Mục tiêu

Hoàn thành các task `AGT-001`–`AGT-005` và `EVAL-001`–`EVAL-004` trong `project_plan_sudo_code_2026.xlsx`, tập trung vào một system agent baseline có thể chạy lại, sinh trace đúng hợp đồng BTC và đo metrics. Dùng **NVIDIA Parakeet-CTC 0.6B Vietnamese** làm ASR cho đường audio.

Đầu ra cần có một lệnh chạy agent/evaluation trên scenario set, trace JSONL cho cấu hình `baseline_no_memory` và `full`, cùng báo cáo metrics có thể tái lập bằng `eval/reference_eval.py`.

## 2. Phạm vi và quyết định thiết kế

- Dùng Python 3.12 và cấu trúc `src/` hiện có; giữ nguyên contract/schema BTC.
- Baseline là cùng một agent, planner, responder, tools, model và input với cấu hình full; khác biệt duy nhất là `baseline_no_memory` không đọc/ghi memory. Full dùng memory service hiện hữu. Không lấy hai pipeline khác nhau để so sánh.
- Agent chạy được offline, không cần API key LLM. Bản đầu dùng planner/responder xác định theo intent và tool results, để chạy demo và eval ổn định. Nếu repo đã có provider LLM usable khi implement, có thể nối qua interface tùy chọn; provider mặc định vẫn phải chạy offline.
- Tool data lấy từ `eval/mock_tools.py`; không hard-code giá, khuyến mãi hoặc tồn kho vào prompt/response rules.
- ASR dùng NVIDIA NeMo Parakeet-CTC 0.6B Vietnamese, có CLI chọn audio và model/cache path. Cho phép cung cấp transcript sẵn để chạy text scenarios mà không cài/tải model ASR.
- M1 MCP gồm memory server và catalog/CRM server, có client discovery/call. MCP không thay mock-tool adapter trong đường chạy mặc định nếu server chưa bật.
- Không tuyên bố đạt target trước khi chạy trên dữ liệu tương ứng. Báo cáo ghi rõ actual, target, pending và số mẫu.

## 3. Những phần repo đã có

- `src/agent/harness.py`, `src/agent/trace_schema.py`: harness 7 bước và trace models.
- `src/tools/{schemas,adapters,registry}.py`: schema, 6 adapters mock và registry.
- `src/memory/`: identity, repository, services và Call Brief.
- `eval/mock_tools.py`, `eval/reference_eval.py`, `test_set/public_sample/`, `asr/ground_truth.json`: nguồn tool, evaluator tham chiếu, sample và ASR gold data.
- Thiếu/ cần hoàn thiện: executable scenario runner, policy planner/responder thực tế, guardrail/fallback, MCP business server/client, nối ASR Parakeet với dữ liệu BTC, và pipeline metrics/feedback có output bền vững.

## 4. Kế hoạch theo task

| Task | Nội dung implement | Bằng chứng hoàn thành |
|---|---|---|
| **AGT-001** | Hoàn chỉnh harness Perceive → Retrieve → Plan → Act → Observe → Respond → Remember; đảm bảo trace xác định, đủ trường schema; hỗ trợ `full` và `baseline_no_memory`. | Mọi turn sinh trace hợp lệ; baseline không gọi read/write memory. |
| **AGT-002** | Rà soát/chốt registry và adapters CRM, catalog, inventory, order, callback, handoff; thống nhất `on`, args, timeout và error mapping theo schema. | Adapter contract rõ; lỗi/timeout chuyển thành kết quả an toàn có thể trace. |
| **AGT-003** | Tạo MCP server nghiệp vụ catalog/CRM và MCP client discovery/call; giữ `mcp-memory` làm server thứ hai; map lỗi MCP sang fallback. | Tối thiểu hai server; discovery và call được xác nhận; tool error không làm crash turn. |
| **AGT-004** | Context assembler nhận input, Call Brief/facts/tool results; hai config dùng cùng input và tham số; baseline bỏ toàn bộ memory context; ghi giới hạn ngân sách context. | Vertical slice call 1 → call 2; baseline độc lập; trace cho biết facts nào đã dùng. |
| **AGT-005** | Thêm guardrail/fallback cho claim giá/KM thiếu evidence, PII/tài liệu nội bộ, ASR transcript rác, LLM/provider lỗi và tool timeout; tạo `HandoffBrief` hợp lệ hoặc câu trả lời abstain. | Hard cases không lộ PII/nội bộ, không bịa giá/KM; handoff đủ trường; lỗi có response an toàn. |
| **EVAL-001** | Tạo `scripts/run_eval.py` đọc scenario schema, chạy config, ghi trace JSONL và summary. | Một lệnh chạy public sample ở `full` hoặc `baseline_no_memory`; không sửa trace bằng tay. |
| **EVAL-002** | Tạo metric aggregation và nối BTC reference evaluator khi tương thích; tính RQR, CCR, TSR, hallucination/guardrail, WER/CER và entity accuracy; xuất actual/target/pending. | `reports/metrics_v1.json` và summary; có counts, denominator, case failures và hard-case breakdown. |
| **EVAL-003** | Chạy hai config trên cùng scenario set/seed; so sánh metric và tính relative RQR reduction; lưu fixtures để phát hiện regression. | `reports/baseline_vs_full.json`; xác nhận scenario/input khớp và báo rõ khi delta không cải thiện. |
| **EVAL-004** | Feedback loop tối thiểu: gom failure thành knowledge-gap/exemplar candidate, yêu cầu human approval, thêm case regression, chạy round 0/1 và có rollback khi metric giảm. | `reports/feedback_rounds.json`, approval log và cùng bộ test trước/sau. |

## 5. ASR Parakeet và metric ASR

1. Bổ sung module adapter ASR tách biệt khỏi agent text runner; backend mặc định là NVIDIA NeMo Parakeet-CTC 0.6B Vietnamese.
2. CLI nhận audio, sample limit, device (`cuda`/`cpu`/`auto`), batch size và cache/checkpoint path; ghi rõ model ID/version, device, runtime và lỗi tải model.
3. Chuẩn bị decoder output theo schema conversation/turn, giữ mapping sang sample/turn IDs trong `asr/ground_truth.json`.
4. Chuẩn hóa text nhất quán rồi tính WER/CER và entity accuracy (các entity được gán nhãn); lưu prediction chi tiết và aggregate report.
5. Text-only sample chạy không phụ thuộc NeMo. Audio benchmark được đánh dấu `pending` nếu không có audio/checkpoint/runtime tương thích; không thay bằng transcript giả.

## 6. CLI và artifact dự kiến

Tên cờ cuối sẽ theo schema repo khi implement; interface mục tiêu:

```powershell
python scripts/run_eval.py --scenarios test_set/public_sample --config baseline_no_memory --out artifacts/runs/baseline.jsonl
python scripts/run_eval.py --scenarios test_set/public_sample --config full --out artifacts/runs/full.jsonl
python scripts/run_comparison.py --scenarios test_set/public_sample --seed 2026 --out reports/baseline_vs_full.json
python scripts/run_metrics.py --scenarios test_set/public_sample --trace artifacts/runs/full.jsonl --baseline artifacts/runs/baseline.jsonl --out reports/metrics_v1.json
```

Artifact dự kiến: trace JSONL từng config; `reports/metrics_v1.json`; `reports/baseline_vs_full.json`; ASR predictions và `reports/asr_benchmark.json`; feedback round report/approval record; README cập nhật lệnh setup/run và dependency phần ASR riêng.

## 7. Cách đo và tiêu chí acceptance

- Reference: chạy được trên 7 public sample; trace validate với `schemas/trace_log.schema.json`; metrics tái lập bằng `eval/reference_eval.py` nếu format tương thích.
- So sánh: cùng scenarios, thứ tự, seed, planner/responder/tool implementation và cấu hình model; chỉ bật/tắt memory. Báo actual và mẫu số, không điền số chưa chạy.
- Bắt buộc báo: RQR, CCR, TSR tổng và hard-case riêng, hallucination/guardrail violations, latency trace; WER/CER/entity accuracy khi audio/gold data khả dụng.
- Targets workbook: RQR giảm tương đối ≥40%, TSR ≥70%, price hallucination ≤5%; đây là target cần đo, không phải điều kiện để bịa/ép kết quả. Các chỉ số không đạt vẫn được ghi trung thực.
- Guardrail: chạy bộ hard cases tối thiểu gồm claim giá/KM không có tool evidence, PII, tài liệu nội bộ, input ASR rác, tool timeout/malformed result, unanswerable và handoff.
- Feedback: round 0/1 dùng cùng test; không promote thay đổi nếu human chưa duyệt hoặc metric/regression gate giảm.

## 8. Trình tự triển khai

1. Đối chiếu scenario/trace schemas và chốt mapping metrics với `eval/reference_eval.py`.
2. Hoàn thiện harness, agent rules và tool adapters; tạo đường chạy text-only trước.
3. Nối context/memory, baseline config và MCP server/client.
4. Thêm guardrail, fallback và handoff.
5. Tạo runner; chạy public sample ở hai config và lưu trace.
6. Thêm metric aggregation, comparison và regression artifacts.
7. Nối Parakeet audio path, WER/CER/entity report.
8. Thêm feedback round/approval/rollback và hoàn thiện hướng dẫn chạy.

## 9. Rủi ro và phụ thuộc cần theo dõi

- Parakeet cần NeMo/PyTorch và checkpoint lớn; tương thích CUDA/Windows, thời gian tải và VRAM có thể khác máy. Giữ ASR dependencies tách khỏi nhóm core để text eval vẫn chạy được.
- `reference_eval.py` là evaluator BTC; metric nội bộ cần khớp định nghĩa/trace và được đối chiếu, đặc biệt RQR/claims để tránh extractor bỏ sót.
- `eval/reference_eval.py` đọc JSON scenarios; cần xác nhận layout của public sample lúc implement, không giả định workbook phản ánh mọi file trong checkout.
- MCP SDK/version và cách chạy hai server cần pin trong dependency/lockfile sau khi xác nhận môi trường.
- Trạng thái memory hiện có thể yêu cầu database service; phải giữ baseline/text smoke độc lập với service, và ghi hướng dẫn khởi động khi chạy full.
- Benchmark Parakeet đã có trong `results/REPORT_ASR_BENCHMARK.md` là kết quả lịch sử trên tập/phần cứng ghi trong report, không phải kết quả của pipeline triển khai mới.

## 10. Trạng thái triển khai

Code, lệnh chạy và các giới hạn thực tế nằm trong [README-AGENT-EVAL.md](README-AGENT-EVAL.md). Kết quả local hiện tại nằm trong [results/AGENT_EVAL_REPORT.md](results/AGENT_EVAL_REPORT.md). Feedback round 0 đã sinh candidate; round 1 cần phê duyệt của reviewer theo yêu cầu EVAL-004. Không đổi contract BTC để khớp số kỳ vọng của fixture.
