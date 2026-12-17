# 01 — Tổng quan

Tài liệu này mô tả Scenario Forge dùng để làm gì, gồm những thành phần nào, ai làm gì và luồng từ mô tả tới kết quả chạy.

Nguồn code: [backend/](../backend/), [agent/](../agent/), [bridge/](../bridge/), [frontend/](../frontend/), [backend/app/shared/domain/policies.py](../backend/app/shared/domain/policies.py).

## Mục đích

Scenario Forge sinh kịch bản corner case chạy được trên CARLA để kiểm tra một ADS có tránh được va chạm hay không.

- Đầu vào: mô tả tiếng Việt hoặc tiếng Anh, form chọn map, loại xe, môi trường và mức độ khó.
- Đầu ra: các test case đã được kiểm tra trên CARLA, mỗi test case gồm một file OpenSCENARIO 1.0 (`.xosc`) và đặc tả.
- Kết quả chạy: mỗi job nhận một phán quyết: Xử lý được, Không xử lý được, Không hợp lệ hoặc Lỗi.

Phán quyết chỉ dựa trên va chạm. Ego va chạm tác nhân gây sự cố thì ADS không xử lý được. Chi tiết: [07](07-bridge-va-chay-kich-ban.md).

## Thành phần

| Thành phần | Thư mục | Vai trò |
|---|---|---|
| Frontend | [frontend/](../frontend/) | Giao diện web Next.js cho người dùng |
| Backend | [backend/](../backend/) | API FastAPI, xác thực, phân quyền, lưu dữ liệu, điều phối phiên sinh và phiên chạy |
| agent | [agent/](../agent/) | Service LangGraph: đọc mô tả, lập bảng case kế hoạch, sinh và kiểm tra kịch bản |
| Bridge | [bridge/](../bridge/) | CLI chạy cạnh CARLA: đồng bộ catalog map, chạy kịch bản bằng ScenarioRunner, ghi trace |
| PostgreSQL | — | Lưu dữ liệu, artifact và vector tìm kiếm (pgvector) |
| CARLA + ScenarioRunner | ngoài repo | Mô phỏng và chạy file `.xosc` |

Kiến trúc và luồng dữ liệu: [02](02-kien-truc.md).

## Luồng end-to-end

```mermaid
flowchart LR
  A[Người dùng nhập mô tả + form] --> B[Backend tạo phiên sinh]
  B --> C[agent: assess + bảng pairwise]
  C --> D[agent: sinh kịch bản từng họ]
  D --> E[Bridge: chạy với ego không phản ứng]
  E -->|ego va chạm tác nhân gây sự cố| F[Lưu test case PENDING]
  E -->|không va chạm| D
  F --> G[Người duyệt: APPROVED / REJECTED]
  G --> H[Chọn test case APPROVED + phiên chạy]
  H --> I[Bridge: chạy với ADS]
  I --> J[Phán quyết + trace + Preview]
```

1. Người dùng tạo phiên sinh trên Frontend. Người dùng chọn mức độ khó bằng checkbox; mặc định là Rất khó (`HIGH`).
2. agent đọc mô tả và lập bảng case kế hoạch pairwise. Số case do bảng pairwise quyết định. Chi tiết: [06](06-agent-sinh-kich-ban.md).
3. agent sinh kịch bản. Bridge chạy kịch bản với ego không phản ứng. Kịch bản chỉ hợp lệ khi ego va chạm tác nhân gây sự cố.
4. Backend lưu kịch bản hợp lệ thành test case trạng thái `PENDING`.
5. Người có quyền duyệt chuyển test case sang `APPROVED` hoặc `REJECTED`. Chi tiết: [08](08-vong-doi-test-case.md).
6. Trên màn hình Test Suite, người dùng chọn các test case `APPROVED` và tạo phiên chạy. Test case vào phiên chạy thì bị khóa vĩnh viễn.
7. Bridge chạy từng job với ADS được chọn, chấm phán quyết và gửi trace về Backend.

## Vai trò và trách nhiệm

Mỗi thành viên của project có một vai trò và có thể có thêm các trách nhiệm. Nguồn: `ROLE_PERMISSIONS`, `RESPONSIBILITY_PERMISSIONS` trong [policies.py](../backend/app/shared/domain/policies.py).

| Vai trò / trách nhiệm | Quyền thêm |
|---|---|
| Mọi thành viên | xem test case, xem và chạy test suite, xem thành viên |
| `ADMIN` | quản lý thành viên, sửa project, xem audit, import catalog, quản lý ODD |
| `MEMBER` | không có quyền thêm |
| Người tạo project | xóa project (người tạo luôn là `ADMIN`) |
| `TESTCASE_CREATE` | tạo, sửa, loại bỏ test case; quản lý test suite; import catalog; quản lý ODD |
| `TESTCASE_REVIEW` | sửa test case; duyệt test case của người khác |
| `TESTCASE_SELF_REVIEW` | duyệt test case của chính mình |

Ma trận quyền đầy đủ: [03](03-backend.md).

## Nơi chạy CARLA

Một project dùng một trong hai runtime:

| Runtime | Giá trị | Mô tả |
|---|---|---|
| Máy CARLA mặc định | `SHARED` | Máy CARLA chung của hệ thống. Không cần ghép đôi Bridge. Các phiên chạy xếp hàng. |
| CARLA của người dùng | `OWN` | CARLA trên máy người dùng, kết nối qua Bridge đã ghép đôi với project. |

Chi tiết: [07](07-bridge-va-chay-kich-ban.md).

## Ngoài phạm vi theo code hiện tại

- agent không sinh kịch bản xe tới từ phía sau ego. Hành vi `rear_approach` đã bị bỏ.
- Phán quyết không đánh giá giữ làn, đèn đỏ hay khoảng cách. Các tiêu chí đó chỉ lưu trong metrics để chẩn đoán.
- ADS có sẵn trên Bridge: `no-brain` và `simple` (`ADS_CONTROLLERS` trong [runner.py](../bridge/scenario_forge_bridge/runner.py)).
