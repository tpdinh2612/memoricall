# Chạy agent hệ thống với dữ liệu thật

Agent live nhận text, file WAV hoặc luồng PCM từ microphone/WebSocket. Một lượt chạy đi qua **Perceive → Retrieve → Plan → Act → Observe → Respond → Remember**. PostgreSQL lưu khách hàng, sản phẩm, tồn kho, tài liệu chính sách, cuộc gọi, lượt thoại và đơn nội bộ. RAG lấy các đoạn chính sách từ PostgreSQL và trả `source`/`id` cho LLM. LLM sử dụng function calling để chọn tool và đọc kết quả trước khi trả lời.

Đường chạy live nằm ở `src/agent/live_system.py`, `src/tools/live_backend.py`, `scripts/run_live_agent.py` và `src/agent/api.py`. Các file `scripts/run_eval.py`, `scripts/run_comparison.py`, `src/agent/system_agent.py` là harness đánh giá BTC cũ, dùng scenario/fixture; **không dùng các lệnh đó để demo dữ liệu live**. File Excel `project_plan_sudo_code_2026.xlsx` mô tả kiến trúc và acceptance; ở đây dùng PostgreSQL theo yêu cầu mới của bạn.

## 1. Cài đặt

Yêu cầu Python 3.12, PostgreSQL 17 (hoặc Docker Desktop). Chạy ở thư mục gốc repo bằng PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .
docker compose up -d --wait
```

Với audio, cài riêng PyTorch phù hợp CUDA/CPU của máy theo tài liệu PyTorch, rồi cài:

```powershell
.venv\Scripts\python -m pip install -e ".[asr,api]"
.venv\Scripts\python src/download_models.py
```

Script download chỉ lấy file `.nemo` của `nvidia/parakeet-ctc-0.6b-Vietnamese` (~2.44 GB), không tải Whisper/PhoWhisper hay model LLM cục bộ. Text không cần cài ASR. Nếu chỉ dùng API text, cài `-e ".[api]"`.

## 2. Cấu hình `.env`

File `.env` đã có sẵn trong workspace, không được commit. Điền **một** API key tương ứng model muốn dùng:

```dotenv
DATABASE_URL=postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory
LLM_PROVIDER=openai
OPENAI_MODEL=gpt-6-luna
OPENAI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_API_KEY=
PARAKEET_MODEL_PATH=models/parakeet-ctc-0.6b-Vietnamese/parakeet-ctc-0.6b-vi.nemo
AGENT_API_TOKEN=choose_a_long_random_token_for_http
```

Đổi `LLM_PROVIDER=gemini` và điền `GEMINI_API_KEY` để dùng Gemini 2.5 Flash. Có thể đổi từng lượt bằng `--provider gemini` hoặc trường `provider` của API. Tên model OpenAI hợp lệ là **`gpt-6-luna`**; không có model ID “luna 5.6” trong danh mục API được kiểm tra. Key OpenAI API là key của OpenAI Platform, không phải đăng nhập ứng dụng Codex.

Nếu dùng PostgreSQL riêng, thay `DATABASE_URL`. Cấu hình `POSTGRES_*` trong `.env` dành cho Docker Compose và phải khớp `DATABASE_URL`.

## 3. Nạp dữ liệu nghiệp vụ thật

Agent **không tự nạp** `catalog/crm_seed.json`, `eval/mock_tools.py` hoặc fixtures BTC. Cung cấp file CSV/tài liệu hiện hành của bạn. Định dạng UTF-8 CSV:

| File | Cột bắt buộc | Ý nghĩa |
| --- | --- | --- |
| products.csv | `sku,name,description,price_vnd,stock_qty` | Giá VND số nguyên; tồn kho số nguyên; để trống nếu chưa xác minh |
| customers.csv | `customer_id,phone,name,notes` | ID duy nhất, số điện thoại đúng của khách |
| policy/*.md hoặc *.txt | Nội dung chính sách đã duyệt | Mỗi đoạn được index kèm đường dẫn nguồn; file có `HET-HIEU-LUC` trong tên bị bỏ qua |

```powershell
.venv\Scripts\python -m scripts.ingest_live_data --products D:\business\products.csv --customers D:\business\customers.csv --policy-dir D:\business\current_policy
```

Có thể nạp từng nguồn riêng bằng một trong ba cờ. Script tạo schema `migrations/0004_live_agent.sql`, ghi nguồn vào từng record và update SKU/khách hàng trùng ID. Mỗi lần dùng `--policy-dir`, chỉ số tài liệu chính sách được thay bằng nội dung thư mục đó; vì vậy file đã xóa sẽ không còn xuất hiện trong RAG. Chỉ đưa tài liệu hiện hành vào thư mục; RAG không tự phân biệt hiệu lực từ nội dung văn bản.

CSV sản phẩm có thể thêm cột `as_of` (`YYYY-MM-DD`) để ghi ngày chốt giá/tồn. Nếu thiếu, importer coi ngày nạp là ngày chốt. `order_create` chỉ cho phép ghi đơn khi cả giá và tồn kho có ngày chốt hôm nay.

### Dữ liệu mẫu BTC đang có trong PostgreSQL

Để thử luồng với dữ liệu dự án, chạy lại lệnh sau (idempotent với bản ghi BTC):

```powershell
.venv\Scripts\python -m scripts.ingest_btc_sample
```

Script nạp 6 máy lọc không khí, 3 khách hàng BTC và 13 đoạn từ 4 tài liệu chính sách; các bản ghi có nguồn `btc_demo:*`. Có thể thử số khách BTC `0984726714`. Đây là **fixture/snapshot BTC**, không phải tồn kho/CRM vận hành. Giá sản phẩm tham chiếu ngày `2026-10-15`; tồn kho từng SKU có ngày snapshot riêng. Agent có thể tra cứu và nói ngày dữ liệu, nhưng không khẳng định còn hàng hôm nay hay tạo đơn từ snapshot cũ. Importer không ghi đè sản phẩm/khách hàng có nguồn khác BTC.

Không có CSV/tài liệu thật thì bảng trống; agent sẽ nói chưa xác minh được. Seed trong repo là dữ liệu bài thi, không đại diện CRM hay tồn kho vận hành.

## 4. Chạy một lượt text hoặc audio

```powershell
.venv\Scripts\python -m scripts.run_live_agent --text "Máy lọc không khí nào còn hàng?" --phone 098xxxxxxx --provider openai
.venv\Scripts\python -m scripts.run_live_agent --audio D:\calls\call.wav --phone 098xxxxxxx --provider gemini
.venv\Scripts\python -m scripts.run_live_agent --microphone 10 --phone 098xxxxxxx
```

`--microphone 10` thu luồng microphone 16 kHz trong 10 giây rồi nhận dạng cả phát ngôn. `--audio` cần file WAV. ASR chỉ được load khi có audio; text không tải model. Lệnh trả JSON có `call_id`, `turn`, transcript đã che số điện thoại, câu trả lời, tool calls và latency. Kết quả nối vào `results/live_turn.jsonl`. Để hội thoại nhiều lượt, truyền `--call-id` UUID nhận được từ lượt trước; ký ức các cuộc gọi cùng số điện thoại lấy từ PostgreSQL.

Tạo **đơn nội bộ thật** chỉ khi khách đã xác nhận, có mã SKU, số lượng và địa chỉ giao hàng:

```powershell
.venv\Scripts\python -m scripts.run_live_agent --text "Tôi xác nhận mua 1 SKU-123" --phone 098xxxxxxx --call-id UUID_TU_LUOT_TRUOC --confirm-order --delivery-address "Địa chỉ khách đã xác nhận"
```

Lệnh này ghi `live_orders` và trừ `stock_qty` trong cùng transaction, **không gửi đơn tới hệ thống giao vận/thanh toán ngoài PostgreSQL**. Nếu chưa có tích hợp nghiệp vụ ngoài, coi đây là đơn trong DB của agent. Mỗi lượt tối đa một đơn.

## 5. HTTP upload và luồng audio

Đặt `AGENT_API_TOKEN` trong `.env`, rồi chạy API chỉ trên máy cục bộ:

```powershell
.venv\Scripts\python -m uvicorn src.agent.api:app --host 127.0.0.1 --port 8000
```

Text: `POST /turn/text`, header `X-Agent-Token`, body JSON:

```json
{"phone":"098xxxxxxx","text":"Cho tôi hỏi chính sách đổi trả","provider":"gemini","call_id":null}
```

File WAV: `POST /turn/audio` dạng multipart với `phone`, `audio`, `provider` (tùy chọn), `call_id` (tùy chọn), cùng header `X-Agent-Token`. Giới hạn 30 MB.

Luồng: WebSocket `/turn/stream`. Gửi JSON đầu tiên `{"token":"...","phone":"...","provider":"openai","call_id":null}`, tiếp theo là các binary frame PCM16 little endian, mono 16 kHz, rồi gửi text frame `end`. Server ghép một phát ngôn, chạy Parakeet rồi agent và trả một JSON. Đây là **stream input**; Parakeet CTC trong triển khai này trả transcript khi kết thúc phát ngôn, chưa có partial transcript từng chunk.

API chỉ có token chung, chưa có đăng nhập từng khách hàng. Không mở port ra Internet hoặc cho nhiều khách dùng chung token nếu chưa thêm lớp xác thực và phân quyền theo số điện thoại.

## 6. Tool, RAG và harness

Model chọn các function `catalog_search`, `inventory_check`, `crm_get_customer`, `order_status`, `policy_search`, `order_create`, `handoff_create`. Backend thực thi trên PostgreSQL, không trả giá/tồn kho/chính sách khi bảng không có dữ liệu. `policy_search` là RAG theo từ khóa trên chunks; kết quả có `id`, `source`, `title`, `text`. Không có embedding model tải về. Chất lượng retrieval tiếng Việt chưa được đo trên bộ `rag/qa_labeled.json` trong đường live.

Trong một lượt, vòng lặp cho phép tối đa 8 vòng function calling. Toàn bộ turns và tool trace được ghi vào PostgreSQL (`live_calls`, `live_turns`). Output gate chặn claim giá không có giá trong catalog, claim tồn kho/chính sách thiếu nguồn, và thông báo tạo đơn khi tool chưa tạo. Bộ lọc che số điện thoại và địa chỉ có nhãn `địa chỉ:`/`address:` trước khi gửi text lên API LLM; các kiểu PII khác cần được làm sạch ở nguồn trước khi dùng API ngoài. Đầu vào gốc vẫn lưu PostgreSQL để giữ lịch sử giao dịch. Cần hạn chế quyền truy cập DB và bảo vệ file `.env`.

Harness BTC cũ vẫn có thể chạy bằng `scripts/run_comparison.py` cho benchmark fixture theo hướng dẫn `README-AGENT-EVAL.md`. Báo cáo đó không đo chất lượng API live. Để kiểm tra live, xem `results/live_turn.jsonl` và truy vấn PostgreSQL; chỉ công bố metric khi đã chạy trên dữ liệu được gán nhãn và model/API thực tế.

## Khi gặp lỗi

- `DATABASE_URL missing` / DB lỗi: kiểm tra `.env`, Docker và `docker compose ps`.
- `Missing OPENAI_API_KEY` hoặc `GEMINI_API_KEY`: điền key đúng provider.
- Gemini trả `404` với `gemini-2.5-flash`: project/key không được cấp model này. Có thể đặt `GEMINI_MODEL=gemini-3.8-flash` nếu muốn dùng model mới; với key đã thử trong workspace, model đó trả `403` vì project chưa bật billing. Cần xử lý quyền truy cập/billing trên Google AI Studio hoặc chọn OpenAI API key.
- Audio lỗi: xác nhận `.nemo` ở đường dẫn cấu hình, NeMo/PyTorch cài tương thích, WAV đọc được.
- `items: []` hoặc `chunks: []`: kiểm tra dữ liệu đã import và query; agent không tự dùng fixture để lấp chỗ trống.
- HTTP `401`: thiếu hoặc sai `X-Agent-Token` / token WebSocket.

## Tài liệu API/model

- [OpenAI model IDs](https://developers.openai.com/api/docs/models) và [Responses function calling](https://developers.openai.com/api/docs/guides/function-calling)
- [Gemini 2.5 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash) và [Gemini function calling](https://ai.google.dev/gemini-api/docs/function-calling/)
- [NVIDIA Parakeet CTC 0.6B Vietnamese](https://huggingface.co/nvidia/parakeet-ctc-0.6b-Vietnamese) và [NeMo Speech installation](https://github.com/NVIDIA-NeMo/Speech/blob/main/docs/source/starthere/install.rst)
