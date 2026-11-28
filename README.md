# MemoriCall — agent telesale M1/M2

Luồng đang dùng: **Streamlit → FastAPI → LiveSystemAgent → PostgreSQL + business tools + policy RAG → GPT/Gemini**. Streamlit là giao diện duy nhất. FastAPI cung cấp API text, audio file, PCM stream, context và feedback; không còn trang HTML demo tại `/`.

## Dataset của nhóm

[Mở thư mục dataset trên Google Drive](https://drive.google.com/drive/folders/1frPRZrRblUxhBYE3x2k3FKZBaWhGpIqE?usp=sharing).

## Báo cáo

- [Architecture document](reports/Architecture%20document.pdf): `reports/Architecture document.pdf`
- [Dataset report](reports/dataset/Dataset%20report.pdf): `reports/dataset/Dataset report.pdf`
- [Evaluation reports](reports/eval/Evaluation report.pdf): `reports/eval/Evaluation report.pdf`

## Chạy agent live

Yêu cầu Python 3.12, `.venv`, PostgreSQL và biến môi trường trong `.env` theo [`.env.example`](.env.example). Backend live cần cài MCP extra (`.venv\Scripts\python.exe -m pip install -e ".[mcp]"`) để mở hai kết nối stdio khi khởi động; nếu thiếu server hoặc kết nối MCP lỗi, API sẽ báo lỗi thay vì đọc/ghi Memory hay catalog trực tiếp. Dùng database thử nghiệm riêng khi làm eval; không trỏ runner eval vào database khách hàng. Với RAG dense, cài dependency/model theo [hướng dẫn RAG](docs/rag/PROGRESS.md); `rag_cli` đọc `DATABASE_URL` từ **PowerShell hiện tại**, không tự đọc `.env`.

Khởi động PostgreSQL (một terminal):

```powershell
docker compose up -d --wait
```

Trong PowerShell dùng để ingest RAG, đặt `DATABASE_URL` cho đúng database của phiên đó rồi chạy từng lệnh:

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py migrate
```

```powershell
.venv\Scripts\python.exe scripts/rag_cli.py ingest --dense
```

Nhập toàn bộ catalog và lịch sử BTC demo vào PostgreSQL (xem trước rồi áp dụng):

```powershell
.venv\Scripts\python.exe -m scripts.ingest_btc_all
```

```powershell
.venv\Scripts\python.exe -m scripts.ingest_btc_all --apply
```

```powershell
.venv\Scripts\python.exe -m scripts.check_btc_ingest
```

Importer lưu đủ 5 file `catalog/`, 136 SKU gồm biến thể, 303 phiên/892 lượt thoại đã
lọc PII và 303 episodic memory. `memory.working_states` được tạo/cập nhật khi
web bắt đầu một cuộc gọi `full`; nút **Cuộc gọi mới** đóng phiên hiện tại thành
episodic memory trước khi mở phiên sau. Working State lưu trạng thái của phiên,
không phải bản sao toàn bộ lịch sử. Các số điện thoại dùng chung bởi nhiều mã khách không
được dùng để tự nhận dạng khách. Không nhập `entities`, nhãn tình huống hoặc đáp
án đánh giá vào agent. Dữ liệu giá/tồn kho/khuyến mãi là snapshot lịch sử, không
xác nhận giá hôm nay. Dùng database khác cho đánh giá độc lập.

Khởi động backend (terminal 1):

```powershell
.venv\Scripts\python.exe -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8001
```

Khởi động giao diện (terminal 2):

```powershell
.venv\Scripts\python.exe -m streamlit run scripts/streamlit_app.py
```

Nhập SĐT thử nghiệm để nối đúng lịch sử khách, chọn Gemini, GPT `gpt-6-luna` hoặc GPT `gpt-5-nano`, rồi gửi text, thu âm hoặc tải WAV/MP3 trong khung giọng nói. Hai lựa chọn GPT cần `OPENAI_API_KEY`; model được gửi theo từng lượt mà không đổi `OPENAI_MODEL` mặc định của server. MP3 được backend chuẩn hóa thành WAV 16 kHz trước ASR; cần extra `asr` chứa `soundfile` và `scipy`, tối đa 30 MB/5 phút cho MP3. Chế độ `full` đọc Memory xuyên cuộc; `baseline_no_memory` chỉ tắt phần Memory xuyên cuộc, vẫn có RAG. Nút đánh giá gửi `/feedback`. ASR mặc định dùng Parakeet local; adapter NeMo-Speech.cpp và giới hạn của nó ở [hướng dẫn voice](docs/voice/STREAMLIT_ORACLE.md). CLI agent live riêng là [`scripts/run_live_agent.py`](scripts/run_live_agent.py).

Câu trả lời text có thể được đọc thành tiếng bằng TTS tiếng Việt. TTS mặc định tắt để lượt chat đầu không phải chờ tải model giọng nói. Chọn bật TTS,
giọng nam/nữ và vùng Bắc/Trung/Nam trong sidebar. TTS dùng VieNeu lazy-load ở
lượt đầu; nếu model/dependency chưa có, text vẫn trả bình thường và response
ghi `tts_error: TTS_UNAVAILABLE`. Cài bộ voice theo `requirements.txt` hoặc
extra tương ứng trước khi bật `TTS_ENABLED=true`.

Mỗi lượt web gọi Query Processor một lần để chuẩn hóa, viết lại theo lịch sử và
`working_states`, phân loại ý định rồi chọn route. JSON được kiểm schema và quy
tắc nghiệp vụ; lỗi provider/JSON đi vào complex path với câu gốc. Fast path xử
lý chào hỏi, thông tin Memory rõ ràng, SKU trực tiếp và FAQ policy có bằng chứng
RAG xác minh. Complex path dùng Memory, business tools, policy RAG và LLM trả lời.
Out of scope có phản hồi cố định, không gọi thêm LLM. Agent không đoán thời tiết.
API chuẩn bị schema một lần khi khởi động và cache kiểm tra schema trong tiến trình.

Log bên phải hiển thị Query Processor, path, tool và revision của Working State.
`Call Brief Loading Time` đo thời gian đọc lịch sử/Memory ở mỗi lượt `full`.
`Chat TTFT` đo token trả lời đầu tiên qua SSE ở complex path; Query Processor
không stream và không được tính là token trả lời. `Chat Total Latency` đo đến
khi lưu xong câu trả lời text. `Voice TTFA` đo khi WAV TTS hoàn chỉnh sẵn sàng
để phát; TTS chưa stream từng đoạn âm thanh. Các số đo ở server, không gồm thời
gian mạng và hiển thị trên giao diện Streamlit.

## Thành phần cần giữ cho M1/M2

| Thành phần | Đường dẫn |
| --- | --- |
| Agent và API live | `src/agent/live_system.py`, `src/agent/api.py`, `src/agent/voice_pipeline.py` |
| Giao diện | `scripts/streamlit_app.py`, `.streamlit/`, logo `src/agent/static/memoricall-mark.svg` |
| Tool, Memory, RAG | `src/tools/live_backend.py`, `src/tools/mcp_memory_server.py`, `src/tools/mcp_catalog_server.py`, `src/memory/`, `src/rag/` |
| ASR và audio M1 | `src/agent/asr.py`, `scripts/run_parakeet_asr.py`, `results/Dxx/`, `results/generation_manifest.json` |
| Hợp đồng chấm BTC | `schemas/`, `eval/reference_eval.py`, `eval/mock_tools.py`, `test_set/public_sample/` |

`eval/mock_tools.py` là **logic tham chiếu do BTC cung cấp** cho giá, tồn kho và các điều kiện chấm; nó không phải agent chạy demo. MCP catalog/CRM bọc `LiveTools` và dữ liệu PostgreSQL live. Luồng Streamlit/FastAPI giữ `LiveSystemAgent` và `LiveTools`; Memory, catalog search, inventory check và CRM lookup đi qua MCP client trong đường live. `baseline_no_memory` không đọc/ghi Memory xuyên phiên. Execution trace ghi `transport: "mcp"` và tên server/tool cho các lần gọi này.

## Nghiệm thu

[Hướng dẫn chạy M1](docs/eval/RUN_M1.md) có lệnh audit, làm sạch, split theo khách, ingest Dev và tạo bản nháp scenario Test. Runner `eval.run_eval` đã gọi hai FastAPI/DB riêng và ghi raw trace có journal; trace chỉ được chấm bằng `eval/reference_eval.py` sau khi gold scenario và annotation trace được duyệt, TTFT thật được đo. [Kế hoạch M1/M2](docs/eval/M1_M2_EVAL_PLAN.md) nêu mọi chỉ số và dữ liệu còn thiếu. Hiện chưa có bộ scenario frozen, audio/gold khớp hay paired run được nghiệm thu, nên chưa có điểm M1/M2 công bố.

Các báo cáo/trace eval cũ đã được dọn; audio M1 giữ lại theo yêu cầu. `artifacts/rag/` và các báo cáo ingest/smoke RAG lịch sử là bằng chứng phát triển, không được dùng như kết quả nghiệm thu agent.
