# AGT-001 và AGT-002

## Chạy nhanh

Dùng Python 3.12 từ thư mục project (thư mục chứa `pyproject.toml`):

```powershell
$env:PYTHONIOENCODING = "utf-8"
python -m compileall -q src
python -c "from src.tools import ToolRegistry; print(ToolRegistry.with_default_tools().execute('catalog.search', {'query': 'máy lọc'}))"
```

Pydantic 2.x là dependency cần có:

```powershell
python -m pip install "pydantic>=2,<3"
```

## Trace schema và harness

[`src/agent/trace_schema.py`](./src/agent/trace_schema.py) định nghĩa `TraceLog` và các model con
bằng Pydantic. Các trường bắt buộc của một turn là `run_id`, `config`, `scenario_id`, `call`,
`turn`, `customer_text`, `agent_text`, `questions`, `claims`, `tool_calls` và `latency`.
Model dùng `extra="forbid"`, enum cho configuration, ràng buộc số không âm và pattern cho
`call`/question type để args và output có thể kiểm tra được. `to_jsonl()` dùng serialization của
Pydantic để tạo một record ổn định; caller cung cấp `run_id` và clock/latency nếu cần tái lập
hoàn toàn trong evaluation.

[`src/agent/harness.py`](./src/agent/harness.py) tách bảy bước thành các method có type hint:
`perceive`, `retrieve`, `plan`, `act`, `observe`, `respond`, `remember`. Planner, responder,
memory và tool registry đều được inject để team thay implementation mà không đổi trace contract.
Ở `full`, harness gọi Retrieve và Remember. Ở `baseline_no_memory`, cả hai bước trả về rỗng và
không gọi memory backend. Mỗi lần `run_turn()` luôn trả về một `TraceLog` hợp lệ, kể cả khi chưa
gắn planner/tool backend.

## Tool adapters và registry

- [`src/tools/schemas.py`](./src/tools/schemas.py): schema strict cho CRM, catalog, inventory,
  order, callback và handoff. `extra="forbid"` bảo đảm tên args sai không bị nuốt.
- [`src/tools/adapters.py`](./src/tools/adapters.py): sáu adapter tối thiểu. Mỗi adapter có
  `enabled`, timeout, validation và mapping lỗi (`tool_disabled`, `invalid_args`, `timeout`,
  `backend_error`, ...). Adapter gọi trực tiếp các mock function trong
  [`eval/mock_tools.py`](./eval/mock_tools.py), vì vậy giá, tồn kho và dữ liệu CRM không bị
  hard-code trong prompt hay adapter.
- [`src/tools/registry.py`](./src/tools/registry.py): `ToolRegistry.with_default_tools()` tạo
  registry mặc định; `register`, `set_enabled` và `execute` cung cấp lifecycle/router thống nhất.

Ví dụ:

```python
from src.tools import ToolRegistry

registry = ToolRegistry.with_default_tools(timeout_seconds=2)
result = registry.execute(
    "inventory.check",
    {"sku": "SKU-AP-Y", "on": "2026-10-15"},
)
registry.set_enabled("inventory.check", False)
```

Các adapter chỉ nhận những args được khai báo trong [`schemas/tools.schema.json`](./schemas/tools.schema.json)
(cùng trường `on` cho các mock hỗ trợ ngày). Các giá trị ngày, giá và trạng thái đều do mock trả về.
