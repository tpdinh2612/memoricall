# MemoriCall — agent telesale M1/M2

Luồng đang dùng: **Streamlit → FastAPI → LiveSystemAgent → PostgreSQL + business tools + policy RAG → GPT/Gemini**. Streamlit là giao diện duy nhất. FastAPI cung cấp API text, audio file, PCM stream, context và feedback; không còn trang HTML demo tại `/`.

## Chạy agent live

Yêu cầu Python 3.12, `.venv`, PostgreSQL và biến môi trường trong `.env` theo [`.env.example`](.env.example). Dùng database thử nghiệm riêng khi làm eval; không trỏ runner eval vào database khách hàng. Với RAG dense, cài dependency/model theo [hướng dẫn RAG](docs/rag/PROGRESS.md); `rag_cli` đọc `DATABASE_URL` từ **PowerShell hiện tại**, không tự đọc `.env`.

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

Nếu cần dữ liệu BTC **demo** trong database live riêng, chạy script này một lần và kiểm ngày snapshot; dữ liệu demo không chứng minh giá/tồn kho hiện tại:

```powershell
.venv\Scripts\python.exe scripts/ingest_btc_sample.py
```

Khởi động backend (terminal 1):

```powershell
.venv\Scripts\python.exe -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8001
```

Khởi động giao diện (terminal 2):

```powershell
.venv\Scripts\python.exe -m streamlit run scripts/streamlit_app.py
```

Nhập SĐT thử nghiệm để nối đúng lịch sử khách, chọn Gemini/GPT và gửi text hoặc WAV. Chế độ `full` đọc Memory xuyên cuộc; `baseline_no_memory` chỉ tắt phần Memory xuyên cuộc, vẫn có RAG. Nút đánh giá gửi `/feedback`. ASR mặc định dùng Parakeet local; adapter NeMo-Speech.cpp và giới hạn của nó ở [hướng dẫn voice](docs/voice/STREAMLIT_ORACLE.md). CLI agent live riêng là [`scripts/run_live_agent.py`](scripts/run_live_agent.py).

Câu trả lời text có thể được đọc thành tiếng bằng TTS tiếng Việt. TTS mặc định tắt để lượt chat đầu không phải chờ tải model giọng nói. Chọn bật TTS,
giọng nam/nữ và vùng Bắc/Trung/Nam trong sidebar. TTS dùng VieNeu lazy-load ở
lượt đầu; nếu model/dependency chưa có, text vẫn trả bình thường và response
ghi `tts_error: TTS_UNAVAILABLE`. Cài bộ voice theo `requirements.txt` hoặc
extra tương ứng trước khi bật `TTS_ENABLED=true`.

Khi câu hỏi có dấu hiệu lỗi gõ/viết tắt (`mún`, `cx`, `đc`, `bao hanh`, `thoi han`), agent gửi câu hỏi đã redacted qua bước LLM normalize trước khi tìm policy. Câu đã rõ bỏ qua lượt gọi này.
Nếu normalize lỗi hoặc trả JSON không hợp lệ, hệ thống dùng lại câu gốc, không
đoán thay nội dung.

Fast path chỉ trả lời trực tiếp câu chào/cảm ơn không có yêu cầu khác, đọc lại diện tích phòng đã xác nhận trong Memory, hoặc tra giá/tồn kho theo SKU chính xác bằng business tool. Các yêu cầu khác vẫn dùng agent và policy RAG. API chuẩn bị schema một lần khi khởi động và cache kiểm tra schema trong cùng tiến trình.

Log bên phải ghim trong khung nhìn desktop. `Call Brief Loading Time` đo ở lượt đầu của một cuộc gọi `full`, từ đầu xử lý API đến khi truy xuất lịch sử/fact xong; các lượt khác hiện `chưa đo`. `Chat Total Latency` đo đến khi lưu xong câu trả lời text. Hai số này là thời gian phía server, không bao gồm mạng và thời gian render Streamlit. `Chat TTFT` hiện `chưa đo` vì API/model chưa stream token tới web; `Voice TTFA` hiện `chưa đo` vì TTS trả WAV hoàn chỉnh, chưa stream byte âm thanh đầu. Không dùng thời gian câu trả lời hoàn tất để giả lập hai chỉ số này.

## Host giao diện trên Render Free

[`render.yaml`](render.yaml) triển khai **giao diện Streamlit** lên một Render Free Web Service với dependency gọn trong [`requirements-render-web.txt`](requirements-render-web.txt). Backend FastAPI, PostgreSQL, RAG/model và ASR/TTS cần được chạy ở nơi khác có URL HTTPS truy cập được; địa chỉ `127.0.0.1` trên máy của bạn không truy cập được từ Render. Blueprint này không tự tải model lớn hoặc nhập corpus vào database cloud. Trước khi tạo service, backend phải chạy được với `DATABASE_URL`, `AGENT_API_TOKEN`, provider key và policy corpus đã ingest theo các bước local ở trên.

1. Commit/push các file muốn triển khai lên repository Git mà tài khoản Render của bạn có quyền truy cập. Trong Render Dashboard chọn **New → Blueprint**, kết nối repo và chọn `render.yaml`.
2. Điền `AGENT_API_BASE_URL` bằng URL HTTPS của backend, `AGENT_API_TOKEN` trùng với backend, `WEB_ACCESS_PASSWORD` là mật khẩu mạnh cho demo, `AVAILABLE_MODELS` là `gemini`, `openai` hoặc `gemini,openai` theo provider backend đã cấu hình. Không đặt API key LLM trong service frontend.
3. Sau khi trạng thái deploy là **Live**, mở URL `https://<tên-service>.onrender.com`, đăng nhập bằng mật khẩu demo và gửi một lượt test. Kiểm tra log Render và log backend nếu có lỗi. URL thật chỉ có sau khi bạn tạo service trong tài khoản Render.

Render Free có thể ngủ sau 15 phút không có request và lần mở lại cần thời gian khởi động; vì vậy số liệu cold start của bản cloud cần đo riêng. Render Free PostgreSQL hết hạn sau 30 ngày, nên không dùng làm kho Memory lâu dài. Giao diện công khai cần mật khẩu; chỉ dùng số điện thoại và dữ liệu thử nghiệm đã được phép đưa lên cloud.

## Thành phần cần giữ cho M1/M2

| Thành phần | Đường dẫn |
| --- | --- |
| Agent và API live | `src/agent/live_system.py`, `src/agent/api.py`, `src/agent/voice_pipeline.py` |
| Giao diện | `scripts/streamlit_app.py`, `.streamlit/`, logo `src/agent/static/memoricall-mark.svg` |
| Tool, Memory, RAG | `src/tools/live_backend.py`, `src/tools/mcp_memory_server.py`, `src/tools/mcp_catalog_server.py`, `src/memory/`, `src/rag/` |
| ASR và audio M1 | `src/agent/asr.py`, `scripts/run_parakeet_asr.py`, `results/Dxx/`, `results/generation_manifest.json` |
| Hợp đồng chấm BTC | `schemas/`, `eval/reference_eval.py`, `eval/mock_tools.py`, `test_set/public_sample/` |

`eval/mock_tools.py` là **logic tham chiếu do BTC cung cấp** cho giá, tồn kho và các điều kiện chấm; nó không phải agent chạy demo. MCP catalog hiện bọc logic tham chiếu này. Luồng Streamlit/FastAPI dùng `LiveSystemAgent` và `LiveTools`, không dùng agent quy tắc hoặc runner mock cũ.

## Nghiệm thu

[Kế hoạch M1/M2](docs/eval/M1_M2_EVAL_PLAN.md) nêu mọi chỉ số, dữ liệu còn thiếu và cách chấm. Hiện **chưa có runner live xuất BTC TraceLog cho 2 cấu hình**; chưa thể công bố điểm M1/M2 từ các lượt chat hoặc các báo cáo fixture cũ. Cần tạo runner đó, bộ scenario frozen, audio/gold khớp và đo latency thật trước khi chấm bằng `eval/reference_eval.py`.

Các báo cáo/trace eval cũ đã được dọn; audio M1 giữ lại theo yêu cầu. `artifacts/rag/` và các báo cáo ingest/smoke RAG lịch sử là bằng chứng phát triển, không được dùng như kết quả nghiệm thu agent.
