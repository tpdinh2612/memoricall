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

Ba phần đã triển khai gồm nền định danh khách hàng (MEM-001), contract giao tiếp (PM-003) và
repository ba lớp bộ nhớ (MEM-002). Policy cập nhật fact, Call Brief generator và mcp-memory
là các thành phần tiếp theo trong lộ trình MEM-003 đến MEM-005.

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

## Môi trường và cấu hình

Môi trường local sử dụng Python 3.12, [uv](https://docs.astral.sh/uv/) và Docker Desktop với Linux
containers. PostgreSQL 17 + pgvector được khóa image digest trong [compose.yaml](compose.yaml);
dependencies Python được khóa trong [uv.lock](uv.lock).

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

Database lưu dữ liệu trong Docker named volume, độc lập với vòng đời container.

## Công cụ và kiểm thử

| Module | Chức năng |
|---|---|
| `scripts.import_crm_seed` | Migration và nạp CRM seed vào namespace |
| `scripts.demo_mem001` | Minh họa import, identity resolution và lịch sử seed |
| `scripts.demo_mem002` | Minh họa Working/Profile/Episodic qua hai phiên và đọc lại bằng process mới |
| `scripts.generate_schemas` | Sinh JSON Schema từ models; tùy chọn `--check` phát hiện schema drift |
| `scripts.verify_pm003` | Kiểm tra contracts, fixtures và schema BTC |
| `scripts.verify_mem002` | Kiểm tra repository và regression MEM-001; `--with-postgres` bổ sung database integration và demo |

Bộ kiểm chứng bao gồm dữ liệu seed, import lặp và đồng thời, rollback, identity conflict/shared phone,
full-baseline isolation, typed facts và ràng buộc supersedes. Tests database sử dụng namespace riêng.

Tests bao phủ database mới và nâng cấp từ migration 0001, cập nhật Working từng lượt, supersede/retract,
event retry, concurrent writers và phục hồi transaction khi có lỗi. Bộ kiểm tra mã nguồn gồm Ruff,
Pyright, JSON Schema validation và schema drift.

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

`model_view()` loại candidate IDs và không chứa raw identifiers. Resolver không tự liên kết alias
mới hoặc chọn một hồ sơ khi định danh mơ hồ/xung đột. Nhận diện bằng seed phục vụ môi trường mô phỏng;
repository kiểm tra binding bằng resolver khi mở/đọc phiên. Authentication từ xa thuộc lớp tích hợp.
Customer ID do client cung cấp không thay thế bước resolve.

## Dữ liệu BTC

[data/btc](data/btc/) chứa dữ liệu tham chiếu cho identity, Memory và contracts: catalog, CRM seed, schema,
mock tools và tài liệu điều chỉnh/giải đáp. [SOURCE_MANIFEST.json](data/btc/SOURCE_MANIFEST.json)
ghi checksum SHA-256; các file nguồn được giữ nguyên byte, bao gồm line endings.

Seed hiện có **50 customers, 92 identity mappings và 3 historical sessions**. Adapter không suy diễn
profile facts từ summary, nên số fact sau import là **0**. Dữ liệu có trường hợp C034/C035 dùng chung
SĐT để kiểm tra identity ambiguity.

Subset này chưa bao gồm audio, policy corpus, public scenarios và reference evaluator đầy đủ.
Nhãn ground truth/evaluator tách khỏi runtime Memory. Raw identifiers phục vụ lookup local;
CLI và model view loại raw identifiers, lịch sử ứng viên và thông tin kết nối database.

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
| `docs/` | Thiết kế dữ liệu và đối chiếu yêu cầu BTC |

Tài liệu chi tiết: [Memory data model](docs/memory_data_model.md),
[BTC compliance](docs/btc_compliance.md), [Contracts v1](docs/contracts.md) và
[Memory repository](docs/memory_repository.md).
