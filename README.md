# Call Center E-commerce Telesale

Dự án SUDO CODE 2026 xây dựng harness agent telesale tiếng Việt, duy trì ngữ cảnh khách hàng qua
nhiều phiên và nhiều kênh. Hệ thống hướng tới nhận diện khách quay lại, tiếp nối tư vấn bằng Call Brief,
sử dụng công cụ nghiệp vụ và đánh giá hiệu quả so với baseline không có bộ nhớ xuyên phiên.

## Trạng thái triển khai

Phiên bản hiện tại triển khai **MEM-001, PM-003 và MEM-002** trên
**PostgreSQL + pgvector**.

| Thành phần | Khả năng hiện có |
|---|---|
| Data model | Customer, identity mapping, session, fact và provenance; contract nội bộ v1.0 |
| CRM seed adapter | Nạp dữ liệu BTC bằng transaction; import lặp không nhân bản; phát hiện seed thay đổi |
| Identity resolution | Tra phone/Zalo/Facebook; phân biệt resolved, not_found, ambiguous, invalid và conflict |
| PostgreSQL | Migration, khóa ngoại, ràng buộc fact, index lookup và namespace isolation |
| pgvector | Extension đã được khởi tạo và kiểm thử; chưa triển khai retrieval chính sách |
| Verification | Ruff, Pyright, JSON Schema validation, schema drift và tests PostgreSQL |
| PM-003 | Contract NLP–Memory–Harness v1, request/response và BTC-compatible fixtures |
| MEM-002 | Working từng lượt, Profile projection, Episodic store, atomic supersede/retract và retry |

Policy tự quyết định cập nhật fact, Call Brief generator và mcp-memory thuộc MEM-003 đến MEM-005.
Contracts đã có implementation và kiểm thử local; review provider/consumer với Vinh và Phụng Đình
đang chờ xác nhận. Pipeline agent hoàn chỉnh và các chỉ số RQR/CCR/TSR chưa thuộc phiên bản này.

## Kiến trúc Memory hiện tại

```mermaid
flowchart LR
    A[CRM seed BTC] --> B[Seed adapter và validation]
    B --> C[(PostgreSQL)]
    D[Phone / Zalo ID / Facebook ID] --> E[Identity resolver]
    E --> C
    E --> F[IdentityResult]
    C --> G[Seed history theo namespace]
    H[NLP observations / harness events] --> I[Memory repository]
    I --> C
    I --> J[Working / Profile / Episodes]
```

Customer ID là khóa hồ sơ; phone và channel ID là các định danh liên kết. Hai khách dùng chung SĐT
vẫn có hồ sơ riêng. Mỗi namespace gồm `run_id`, `config`, `scenario_id`, tách dữ liệu giữa các lần
chạy, kịch bản và cấu hình `full` / `baseline_no_memory`.

Seed history chỉ được truy xuất khi identity đã resolved và cấu hình cho phép memory xuyên phiên.
Lịch sử seed được giữ cùng nguồn và độ chính xác ngày; summary không tự chuyển thành active fact.

## Môi trường và khởi chạy

Môi trường local sử dụng Python 3.12, [uv](https://docs.astral.sh/uv/) và Docker Desktop với Linux
containers. PostgreSQL 17 + pgvector được khóa image digest trong [compose.yaml](compose.yaml);
dependencies Python được khóa trong [uv.lock](uv.lock).

Các lệnh PowerShell sau chạy từ thư mục gốc repository:

```powershell
uv sync --locked --python 3.12 --cache-dir .uv-cache
docker compose up -d --wait
.venv\Scripts\python -m scripts.import_crm_seed
.venv\Scripts\python -m scripts.demo_mem001
.venv\Scripts\python -m scripts.demo_mem002
```

### Cấu hình local

| Thuộc tính | Mặc định |
|---|---|
| Host / port | `127.0.0.1:55432` |
| Database | `telesale_memory` |
| User | `telesale` |
| Password local demo | `local_mem001_only` |
| Connection string | `postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory` |

Credential trên dành riêng cho local development. Cấu hình mẫu nằm trong [.env.example](.env.example).
Docker Compose sử dụng các biến `POSTGRES_*`; các script Python đọc `DATABASE_URL` và
`TEST_DATABASE_URL` từ environment, với connection string mặc định trong bảng. Python không tự nạp
file `.env`.

Script import tự chạy migration trước khi nạp seed. Namespace mặc định là
`mem001-local / full / crm-seed`; các tùy chọn `--run-id`, `--config`, `--scenario-id`, `--seed`
cho phép tạo lần chạy riêng. Import cùng seed vào cùng namespace trả `duplicate`; seed khác checksum
bị từ chối để tránh ghi đè memory hiện có.

`docker compose stop` dừng database và giữ dữ liệu trong volume.

## Kiểm chứng

```powershell
# Lint, typecheck, schema và tests trên PostgreSQL thật.
.venv\Scripts\python -m scripts.verify_mem002 --with-postgres

# Bộ contracts PM-003 và BTC-compatible fixtures.
.venv\Scripts\python -m scripts.verify_pm003

# Unit/schema tests; báo cáo ghi rõ database chưa được kiểm chứng.
.venv\Scripts\python -m scripts.verify_mem002
```

Bộ kiểm chứng bao gồm dữ liệu seed, import lặp và đồng thời, rollback, identity conflict/shared phone,
full-baseline isolation, typed facts và ràng buộc supersedes. Tests database sử dụng namespace riêng.

[Báo cáo MEM-001](reports/mem001_verification.json) ghi nhận lần kiểm chứng ngày 16/10/2026:
**71 tests pass, 0 failures, 0 errors, 0 skipped**, cùng lint, typecheck và schema drift pass.
Đây là kết quả của module MEM-001; các KPI của agent được đo ở giai đoạn tích hợp/evaluation.
Mỗi lần chạy verification cập nhật lại báo cáo theo phạm vi đã chọn.

[Báo cáo PM-003](reports/pm003_verification.json) và [báo cáo MEM-002](reports/mem002_verification.json)
ghi riêng kết quả contracts/store mới. Runner MEM-002 chạy cả regression MEM-001, database sạch/upgrade,
transaction, concurrency và demo hai phiên được đọc lại bằng process Python mới.

## Contract và tích hợp

Models Pydantic là nguồn sinh JSON Schema nội bộ `1.0`. Các schema BTC được giữ riêng và nguyên bản.

| Contract | Nội dung |
|---|---|
| [MemoryRecord](schemas/memory_record.schema.json) | Customer, identity mapping, session, fact, Working hoặc Episode trong một namespace |
| [IdentityRequest](schemas/identity_request.schema.json) | Namespace và các định danh phone/Zalo/Facebook |
| [IdentityResult](schemas/identity_result.schema.json) | Trạng thái nhận diện, customer ID hoặc candidate IDs nội bộ |
| [StructuredConversation](schemas/structured_conversation.schema.json) | Turns NLP có kiểu, đơn vị và nguồn; không chứa evaluator labels |
| [MemoryEvent](schemas/memory_event.schema.json) | Lifecycle, observation, advice, tool result và end session |
| [FactCommand](schemas/memory_fact_command.schema.json) | Set/supersede/delete từ caller Memory nội bộ |
| [WriteAck](schemas/memory_write_ack.schema.json) | Revision, writes và retry acknowledgement |
| [ContextRead](schemas/context_read.schema.json) | Lookup identity, current session, scope và as_of |

Ví dụ lookup bằng dữ liệu seed:

```python
import os
from pathlib import Path

from src.memory.database import SeedStore, migrate
from src.memory.models import IdentityRequest, Namespace
from src.memory.seed_adapter import load_seed

dsn = os.environ.get(
    "DATABASE_URL",
    "postgresql://telesale:local_mem001_only@127.0.0.1:55432/telesale_memory",
)
namespace = Namespace(run_id="example-01", config="full", scenario_id="crm-seed")
migrate(dsn)
store = SeedStore(dsn)
store.import_seed(namespace, load_seed(Path("data/btc/catalog/crm_seed.json")))
result = store.resolve(IdentityRequest(namespace=namespace, zalo_id="zalo_hoa73"))
print(result.model_view())
```

`model_view()` loại candidate IDs và không chứa raw identifiers. Resolver không tự liên kết alias
mới hoặc chọn một hồ sơ khi định danh mơ hồ/xung đột. Nhận diện bằng seed phục vụ môi trường mô phỏng;
repository kiểm tra binding bằng resolver khi mở/đọc phiên. Authentication từ xa thuộc lớp tích hợp.
Customer ID do client cung cấp không thay thế bước resolve.

Schema được sinh và kiểm tra đồng bộ bằng:

```powershell
.venv\Scripts\python -m scripts.generate_schemas
.venv\Scripts\python -m scripts.generate_schemas --check
```

## Dữ liệu BTC

[data/btc](data/btc/) chứa subset dữ liệu tham chiếu phục vụ MEM-001: catalog, CRM seed, schema,
mock tools và tài liệu điều chỉnh/giải đáp. [SOURCE_MANIFEST.json](data/btc/SOURCE_MANIFEST.json)
ghi checksum SHA-256; các file nguồn được giữ nguyên byte, bao gồm line endings.

Seed hiện có **50 customers, 92 identity mappings và 3 historical sessions**. Adapter không suy diễn
profile facts từ summary, nên số fact sau import là **0**. Dữ liệu có trường hợp C034/C035 dùng chung
SĐT để kiểm tra identity ambiguity.

Subset này chưa bao gồm audio, policy corpus, public scenarios và reference evaluator đầy đủ.
Nhãn ground truth/evaluator tách khỏi runtime Memory. Raw identifiers phục vụ lookup local;
CLI, model view và báo cáo kiểm chứng không xuất raw identifiers, lịch sử ứng viên hoặc DSN.

## Cấu trúc repository

| Đường dẫn | Nội dung |
|---|---|
| `src/memory/` | Models, seed adapter, identity resolver và transactional repository |
| `src/contracts/` | Contracts NLP/events/context/records và BTC fixture adapter |
| `migrations/` | SQL migration PostgreSQL và pgvector |
| `schemas/` | JSON Schema nội bộ sinh từ models |
| `fixtures/memory/v1/` | Request/expected response và record fixtures hợp lệ/không hợp lệ |
| `fixtures/contracts/v1/` | Flow hai phiên, request/response, negative cases và BTC samples |
| `data/btc/` | Dữ liệu nguồn BTC và checksum manifest |
| `scripts/` | Import, demo, sinh schema và verification |
| `tests/` | Contract, seed, identity và PostgreSQL integration tests |
| `reports/` | Báo cáo kiểm chứng |
| `docs/` | Thiết kế dữ liệu và đối chiếu yêu cầu BTC |

Tài liệu chi tiết: [Memory data model](docs/memory_data_model.md) và
[BTC compliance](docs/btc_compliance.md), [Contracts v1](docs/contracts.md) và
[Memory repository](docs/memory_repository.md).
