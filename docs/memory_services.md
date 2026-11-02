# Memory policy, freshness và Call Brief

Review dataset 20 scenario/40 cuộc, JSON mẫu bàn giao và bộ replay PostgreSQL:
[Memory scenario validation](memory_scenario_validation.md).

Các service bổ sung trên repository PostgreSQL gồm policy ghi fact (MEM-003), Call Brief/freshness
(MEM-004) và thao tác xóa memory hội thoại. API local sử dụng contracts v1 và dữ liệu BTC.

## Phạm vi theo kế hoạch dự án

| Task | Thành phần đã triển khai | Phạm vi tích hợp |
|---|---|---|
| MEM-003 | `MemoryPolicy`, confirmation queue, atomic set/supersede/reaffirm và policy receipts | Nhận Observation từ NLP theo contract v1 |
| MEM-004 | `CallBriefService`, Profile/history read, must_not_ask, opening, freshness, tool refresh và timeout fallback | Harness gọi khi nhận diện và đưa model view vào context |
| M2-002 (một phần) | Primitive xóa memory hội thoại và cấu hình tuổi fact/lịch sử | Chưa triển khai đầy đủ TTL intent/address, poisoning defense và workflow xóa tài khoản |

Các service cung cấp API Python với input/output có schema. Kết nối MCP, agent prompt và UI
chưa được tích hợp; contract xác định dữ liệu trao đổi tại các ranh giới này.

## Policy ghi fact

`MemoryPolicy.apply_observation(event)` xử lý Observation và các mutations phát sinh trong cùng
transaction, khóa namespace theo thứ tự của repository. Policy không đọc nhãn evaluator.

| Điều kiện | Hành vi |
|---|---|
| Confidence đạt ngưỡng, asserted, positive, source/scope hợp lệ | Ghi active fact |
| Có active fact cùng customer/scope/subject/key, giá trị thay đổi | Supersede, đóng bản cũ và giữ provenance |
| Khách xác nhận lại cùng giá trị | Tạo bản reaffirmation có source/thời điểm mới |
| Low confidence, giả định, phủ định, third-party hoặc scope không rõ | Giữ candidate trong confirmation queue |
| Một lượt chứa các giá trị xung đột cho cùng binding | Giữ các candidate để xác nhận |
| Order/payment từ lời khách | Giữ chờ business tool evidence |

Ngưỡng mặc định `min_confidence=0.85` là cấu hình nội bộ, thay đổi được qua `WritePolicyConfig`.
Đây không phải ngưỡng bắt buộc của BTC. Confirmation queue giữ candidate chưa giải quyết qua các
lượt; thông tin được xác nhận ở lượt sau cập nhật queue tương ứng.

Policy receipts lưu kết quả theo namespace/event ID. Retry cùng payload trả kết quả cũ với status
duplicate. Payload khác cùng ID bị từ chối. Nếu một mutation lỗi, cả Observation, facts, Working
và receipts của transaction được rollback.

## Freshness

`FreshnessConfig` xác định tuổi dữ liệu theo từng key. Freshness được tính khi đọc; các bản lịch sử
trong database vẫn giữ nguyên. Facts hết tuổi được loại khỏi `profile_facts`/`must_not_ask` của brief
và tạo cảnh báo xác nhận lại.

| Dữ liệu | Mặc định nội bộ |
|---|---|
| budget_vnd, size, color, blocker, selected_product | 30 ngày |
| room_area_m2, has_children | 180 ngày |
| Lịch sử phiên | Cảnh báo từ 180 ngày |
| Giá, promo, inventory và trạng thái order | Đọc lại từ business tools theo ngày cuộc gọi |

Các giá trị trên là cấu hình triển khai, không phải TTL do BTC quy định. Thời hạn fact dùng
`observed_at`; khoảng `valid_from/valid_to` vẫn được kiểm tra riêng. Xác nhận lại qua policy tạo
provenance mới để làm mới tuổi thông tin.

Lịch sử seed chỉ có ngày không được suy thành facts. Summary seed có thể chứa địa chỉ cũ; brief
sử dụng outcome template thay cho việc đưa nguyên văn summary này vào context. Ca lịch sử 8 tháng
vẫn được nhận là khách quay lại nhưng không tự sinh `must_not_ask` từ summary.

## Call Brief

`CallBriefService.build_call_brief(ContextRead)` trả payload theo schema BTC, gồm số phiên trước,
last_session của lịch sử liên quan, facts có nguồn, sản phẩm/giá đã tư vấn, blockers, must_not_ask,
suggested_opening, generated_at và latency_ms. Số phiên trước đếm các phiên đã kết thúc của khách;
lịch sử dùng trong context được lọc theo scope và giới hạn của ContextRead.

Câu mở đầu được tạo bằng template từ facts còn hiệu lực, ví dụ nối tiếp phòng 25 m² và ngân sách
6 triệu. Mỗi SKU giữ giá lịch sử riêng và `current_quote` riêng. Giá hiện tại dùng quantity/basket
từ lời gọi service; region lấy từ CRM và được ghi rõ trong quote context, không thay cho xác nhận
địa chỉ hoặc tổng đơn hàng.

Business reader hỗ trợ `execute(name, args, call_date=...)`, mặc định dùng adapter mock BTC.
Service nhận business reader qua dependency injection, hỗ trợ dùng chung instance với các tool
nghiệp vụ của Harness trong cùng run/config để giữ trạng thái orders nhất quán.
Full/baseline sử dụng các instance độc lập.

Phone dùng chung được xử lý theo hai mức: identity chưa resolved không đọc history; identity đã
resolved qua alias nhưng phone vẫn chung không gọi customer-specific pricing/order lookup bằng
phone đó. Inventory lookup theo SKU vẫn hoạt động và brief có cảnh báo cần kiểm tra thêm.

`model_view()` che identifiers trước khi đưa brief vào context model. Output local gốc phục vụ schema
BTC và giao tiếp nội bộ. Tool result được ánh xạ theo allowlist, không mang internal price floor,
địa chỉ hoặc raw CRM object vào brief.

Deadline mặc định 4,5 giây bao gồm đọc memory và business tools; timeout/lỗi trả minimal brief với
cảnh báo. Tối đa bốn worker đọc cùng lúc, worker quá hạn không ghi database. `request_started_at`
nhận clock monotonic từ harness để tính từ thời điểm nhận diện; khi omitted, latency bắt đầu tại
service entry. Benchmark local bao gồm identity recheck, SQL, mock tools và schema validation.
Benchmark hiện tại chưa bao gồm latency của transport, agent và UI.

## Xóa memory hội thoại

`delete_memory(repository, DeleteMemoryRequest)` là primitive local cho caller tin cậy. Request
gồm identity, request_id và effective_at trong cùng clock nghiệp vụ với events.

Một transaction xóa facts, sessions, Working, Episodes, event/policy receipts và write audit thuộc
khách trong namespace. CRM customer/identity, seed import receipt và dữ liệu BTC gốc được giữ lại.
Một deletion receipt tối thiểu giữ customer ID, thời điểm, request ID và aggregate counts; không
giữ nội dung hội thoại/fact đã xóa.

Retry cùng request trả duplicate mà không xóa dữ liệu mới phát sinh sau đó. Deletion barrier chặn
phát lại session cũ trước effective_at; phiên mới sau thời điểm xóa vẫn hoạt động. Import lại cùng
seed không khôi phục lịch sử khách đã bị xóa trong namespace đó. Shared phone chưa resolve bị từ chối.

Đây là xóa memory hội thoại, không phải xóa tài khoản, business orders, file nguồn hoặc backups.
Authentication/authorization qua MCP, xác nhận yêu cầu của khách và account deletion thuộc workflow
tích hợp của M2-002.

## Demo và kiểm thử

`scripts.demo_memory_services` minh họa Observation → policy → Working/Profile/Episode → Call Brief
qua hai phiên, sửa budget 5→6 triệu, retry và đo latency local. Ví dụ đã che identifiers nằm tại
`artifacts/call_brief.json`. `scripts.verify_memory_services` kiểm tra toàn bộ regression, schema
drift, lint, format, typecheck và demo PostgreSQL khi bật tùy chọn `--with-postgres`.

`tests/test_memory_services.py` bao phủ conflict/low-confidence, confirmation queue, retry/concurrency,
rollback, freshness/8-month history, business-date refresh, timeout, shared-phone isolation và xóa memory.
