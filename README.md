# MemoriCall — agent telesale M1/M2

Luồng đang dùng: **Streamlit → FastAPI → LiveSystemAgent → PostgreSQL + business tools + policy RAG → GPT/Gemini**. Streamlit là giao diện duy nhất. FastAPI cung cấp API text, audio file, PCM stream, context và feedback; không còn trang HTML demo tại `/`.

## Dataset của nhóm

[Mở thư mục dataset trên Google Drive](https://drive.google.com/drive/folders/1frPRZrRblUxhBYE3x2k3FKZBaWhGpIqE?usp=sharing).

## Báo cáo

- [Architecture document](reports/Architecture%20document.pdf): `reports/Architecture document.pdf`
- [Dataset report](reports/dataset/Dataset%20report.pdf): `reports/dataset/Dataset report.pdf`
- [Evaluation reports](reports/eval/Evaluation report.pdf): `reports/eval/Evaluation report.pdf`

## Chạy agent live

For dense RAG, install the dependencies/model in [the RAG guide](docs/rag/PROGRESS.md). `rag_cli` reads `DATABASE_URL` from the current PowerShell process; it does not load `.env`. Never point it at the preserved DEV database.

Khởi động PostgreSQL (một terminal):

```powershell
docker compose up -d --wait
```

For RAG ingestion, set `DATABASE_URL` only to the selected Baseline, Full, or Live database, never to `btc_m1_dev_741dc306`, then run the commands below:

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

Khởi động API theo đúng database (mỗi profile chạy trong một process riêng):

```powershell
.venv\Scripts\python.exe scripts/launch_agent.py --profile baseline
```

```powershell
.venv\Scripts\python.exe scripts/launch_agent.py --profile full
```

```powershell
.venv\Scripts\python.exe scripts/launch_agent.py --profile live
```

Baseline uses `BASELINE_DSN` -> `telesale_eval_baseline` on port 8002; Full
uses `FULL_DSN` -> `telesale_eval_full` on port 8003; Live uses `LIVE_DSN` ->
`telesale_memory` on port 8004. The launcher selects one DSN before importing
FastAPI, then sets `DATABASE_URL` and `RAG_DATABASE_URL` in that process. MCP
Memory, business tools and RAG receive the same selected DSN through the API.
The DEV database `btc_m1_dev_741dc306` is preserved and unavailable to the
application: PostgreSQL has disabled connections and set read-only transactions.
Do not launch an API against `DATABASE_URL` or run migrations/ingestion/evaluation
against DEV. Existing snapshot and evaluation utilities retain their DSN and
manifest interfaces.

Start the default Streamlit demo in a separate terminal; it points only to the
LIVE API at `127.0.0.1:8004`:

```powershell
.venv\Scripts\python.exe scripts/launch_streamlit.py --profile live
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

[M1 run guide](docs/eval/RUN_M1.md) includes historical audit, cleanup, customer split, DEV ingestion and scenario-preparation commands. Do not run its DEV ingestion commands; that database is preserved and disabled. Runtime evaluation uses the Baseline/Full API profiles described above.

Các báo cáo/trace eval cũ đã được dọn; audio M1 giữ lại theo yêu cầu. `artifacts/rag/` và các báo cáo ingest/smoke RAG lịch sử là bằng chứng phát triển, không được dùng như kết quả nghiệm thu agent.

### Database routing and DEV protection

Use the Baseline, Full, and Live API commands above to select the matching
canonical database. Do not launch the application or run migrations, ingestion,
or evaluation against `btc_m1_dev_741dc306`; PostgreSQL blocks connections at
the database level. Existing snapshot and evaluation utilities remain compatible.

**Runtime verification for these routing and protection changes was not performed.**
