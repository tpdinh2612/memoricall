# Quy ước thực hiện trong repo

## Trước khi làm

1. Đọc `docs/rag/PLAN.md`, `docs/rag/CONVENTIONS.md`, `docs/rag/PROGRESS.md` khi làm RAG.
2. Kiểm tra `git status --short`, nhánh và code thực tế; không xem kế hoạch là implementation đã tồn tại.
3. Thực hiện đúng giai đoạn được yêu cầu. Nếu phát hiện lệch thiết kế, cập nhật quyết định và phần phụ thuộc; không dựng module thứ hai trùng chức năng hiện có.

## Ranh giới kỹ thuật

- RAG mới ở `src/rag/`; dùng lại `src/contracts/knowledge.py`, Psycopg 3, migration runner hiện có. CLI ở `scripts/`, tests ở `tests/rag/`.
- `policy/` là corpus; `rag/qa_labeled.json` chỉ cho evaluator. Không đưa nhãn, expected_answer, relevant_chunk_ids hoặc QID vào retriever/generator runtime.
- `data/btc/` là snapshot phục vụ Memory cũ; không tự thay nó thành corpus RAG chính.
- Giữ API `KnowledgeRequest -> KnowledgeResult`. Nếu cần đổi contract phải có lý do, version/migration, cập nhật schema qua generator, fixture và regression liên quan; không sửa JSON Schema sinh ra bằng tay.
- Bắt đầu bằng exact cosine search trong pgvector và baseline từ khóa. Hybrid/fuzzy/reranker/ANN là thí nghiệm có cấu hình, chỉ bật mặc định khi có kết quả tốt hơn theo kế hoạch.
- Raw nội bộ chỉ xử lý local. Chỉ nội dung đã được projection, kiểm quyền, kiểm nguồn và che PII mới được vào model/provider ngoài, trace công khai và responder.
- RAG có ở cả `full` và `baseline_no_memory`; baseline chỉ mất lịch sử Memory xuyên phiên. Không nhét RAG vào nhánh Memory bị tắt.
- Không viết lại business tools để làm đẹp kết quả. RAG không quyết định giá/tồn kho/thành công đặt đơn thay tool.

## Database, dependency và kiểm tra

- Không sửa migration `0001`–`0003` đã áp dụng. Thêm migration theo số còn trống tiếp theo, hiện dự kiến `0004`; kiểm lại khi bắt đầu.
- Không reset volume, không TRUNCATE/xóa Memory hay database người dùng. Test DB dùng database/bộ dữ liệu riêng, có định danh sở hữu; cleanup chỉ dữ liệu do test đó tạo.
- Dependency RAG tách bằng optional extras/lock riêng; không cài toàn bộ ASR/NeMo chỉ để chạy RAG. Model tải về/cache, keys và file kết quả thô không commit.
- Dùng `.venv\Scripts\python.exe`. Không import `src/test_pipeline.py` khi collect test: đó là script ASR có thao tác tải model/chạy inference ở cấp module.
- Test đơn vị deterministic được dùng fake embedder; test nghiệm thu dense phải dùng model thật và PostgreSQL thật, không fallback âm thầm.
- Test/benchmark phải ghi backend, corpus/model/config hash, thời điểm, số câu thực chạy, skip/error, phần cứng và latency thực. Không dùng latency 0 của fixture làm kết quả.
- Với pytest trên Windows, dùng thư mục tạm riêng mỗi lần; không tái sử dụng `--basetemp` chứa dữ liệu người dùng. Lỗi sandbox quyền thư mục không được che thành test pass.
- Chạy kiểm tra đúng phạm vi; mở rộng regression khi thay shared code. Không sửa lint/test không liên quan chỉ để toàn repo xanh.

## Kết thúc giai đoạn

Cập nhật `docs/rag/PROGRESS.md`: trạng thái, file thay đổi, lệnh/exit code, đường dẫn bằng chứng, phạm vi đã/chưa kiểm và bước tiếp theo. Đề xuất commit nhưng để người dùng thực hiện, trừ khi có yêu cầu khác. Không tuyên bố hoàn thành toàn bộ khi còn thiếu chạy DB/model/agent thật hoặc gate nghiệm thu chưa đạt.
