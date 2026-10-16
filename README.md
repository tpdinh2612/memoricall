# Call Center E-commerce Telesale

MEM-001: customer identity, memory data model v1 và CRM seed adapter.

Backend đã chọn: **PostgreSQL + pgvector**. Đây là nền identity/model/seed; store ba lớp đầy đủ,
write policy, Call Brief generator và MCP lần lượt thuộc MEM-002 đến MEM-005.

## Chạy local (PowerShell, tại thư mục repo)

Cần Python 3.12, [uv](https://docs.astral.sh/uv/) và Docker Desktop đang chạy Linux containers.
Image PostgreSQL 17 + pgvector đã khóa digest trong `compose.yaml`; dependencies khóa bằng `uv.lock`.

```powershell
uv sync --locked --python 3.12 --cache-dir .uv-cache
docker compose up -d --wait
.venv\Scripts\python -m scripts.import_crm_seed
.venv\Scripts\python -m scripts.demo_mem001
.venv\Scripts\python -m scripts.verify_mem001 --with-postgres
```

PostgreSQL chỉ bind `127.0.0.1:55432`. Tài khoản local demo là `telesale`, password
`local_mem001_only`, database `telesale_memory`; không dùng credential demo ở môi trường thật.
Các lệnh Python mặc định dùng cấu hình này. `.env.example` mô tả cấu hình; Python không tự đọc `.env`.
Nếu đổi Compose settings, export `DATABASE_URL` và `TEST_DATABASE_URL` tương ứng trong shell.

Lệnh import tự migrate trước; lần đầu trả 50 customers / 92 identities / 3 sessions / 0 facts.
Lặp lại cùng seed/namespace trả `duplicate`; không overwrite memory đã có. Seed thay đổi yêu cầu
namespace mới hoặc migration/reconciliation riêng, không tự reset dữ liệu.

```powershell
# Chỉ unit/schema, không cần DB; report sẽ ghi DB chưa được kiểm chứng.
.venv\Scripts\python -m scripts.verify_mem001
# Sinh schema sau khi sửa models, rồi kiểm tra drift.
.venv\Scripts\python -m scripts.generate_schemas
.venv\Scripts\python -m scripts.generate_schemas --check
# Tạm dừng DB, giữ volume và dữ liệu.
docker compose stop
```

## Các file cần review

- `src/memory/models.py`: models v1, type/scope/source/time validation.
- `schemas/memory_record.schema.json`: JSON Schema sinh từ models; internal, không thay schema BTC.
- `src/memory/seed_adapter.py`: CRM → customer/identity/session, giữ nguồn và date-only.
- `src/memory/identity.py`: identity resolution conservative, không tự link alias mới.
- `src/memory/database.py`, `migrations/`: transaction ingest, constraints và namespace isolation.
- `fixtures/memory/v1/`: request/expected output và positive/negative record fixtures.
- `docs/memory_data_model.md`: quyết định thiết kế, giao tiếp và giới hạn task.
- `docs/btc_compliance.md`: mapping chuẩn BTC và phần chưa triển khai.
- `reports/mem001_verification.json`: bằng chứng chạy thật, không phải KPI agent.

Verification gồm Ruff, schema drift, Pyright cho toàn bộ `src/` và pytest. IDE cần dùng interpreter
`.venv/Scripts/python.exe` của repo; Pyright CLI đọc cấu hình virtualenv trong `pyproject.toml`.

## Giao tiếp tối thiểu

```python
from src.memory.database import SeedStore
from src.memory.models import IdentityRequest, Namespace

ns = Namespace(run_id="run-01", config="full", scenario_id="scenario-01")
# Cần import seed cho chính namespace trước khi lookup.
request = IdentityRequest(namespace=ns, zalo_id="zalo_hoa73")
result = SeedStore(dsn).resolve(request)
# result.model_view() loại candidate IDs; raw phone/alias chỉ dùng local.
```

Customer ID từ NLP/client không được dùng để bỏ qua resolve. Candidate IDs là thông tin nội bộ;
không trả lịch sử của ứng viên khi ambiguous/conflict. Lookup seed là nhận diện trong mô phỏng,
không phải xác thực người dùng/OTP. Harness phải kiểm soát quyền, session binding khi tích hợp.

## Dữ liệu BTC

`data/btc/` là **subset** cần cho MEM-001, copy nguyên byte từ gói BTC local; manifest chứa SHA-256.
Không có đủ audio, policy corpus, public scenarios hay reference evaluator trong subset này.
File nguồn và `mock_tools.py` giữ nguyên; tests kiểm tra checksum và raw CRM ambiguous behavior.
Lịch sử seed không được suy đoán thành profile fact; nhãn evaluator không nạp vào runtime.
Không log raw identifiers, candidate history hoặc DSN. Audio/dataset/trace vẫn dùng file chuẩn BTC.

Branch local: `manh-mem-001-identity-model`; không push/merge trong task này.
