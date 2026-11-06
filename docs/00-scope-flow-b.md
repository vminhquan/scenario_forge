# 00 — Phạm vi sản phẩm hiện tại
## Mục tiêu

Kỹ sư kiểm thử ADAS mô tả tình huống bằng tiếng Việt → hệ thống sinh nhiều test case `.xosc` đặt trên làn thật của map CARLA → Reviewer duyệt → chạy bằng ScenarioRunner → kết quả PASS / FAIL có truy vết.

Chỉ chạy trong mô phỏng CARLA. Không dùng xe thật, robot thật, dữ liệu cá nhân thật.

## Trong phạm vi

| # | Chức năng | Ghi chú |
|---|---|---|
| 1 | Tài khoản | Đăng ký, đăng nhập, mã xác minh email (Resend), quên mật khẩu, đăng nhập Google (tuỳ chọn) |
| 2 | Project và phân quyền | Vai trò `ADMIN` / `MEMBER`; nhiệm vụ `TESTCASE_CREATE`, `TESTCASE_REVIEW`, `TESTCASE_SELF_REVIEW`. Xem [16](16-phan-quyen-va-man-hinh.md) |
| 3 | Dữ liệu CARLA | Bridge đồng bộ map, waypoint, spawn point, blueprint, thời tiết thành snapshot catalog của project |
| 4 | ODD | Cấu hình ODD của project, kiểm tra và lập kế hoạch theo ODD (`/odd`, `/odd/check`, `/odd/plan`) |
| 5 | Sinh kịch bản | Test Case Builder: một mô tả → `target_count` biến thể (mặc định 10, tối đa 30). Agent LangGraph, xem [19](19-agent-sinh-kich-ban.md) |
| 6 | Kiểm tra khi sinh | Hình học, vật lý, XSD OpenSCENARIO 1.0; chạy thử trên CARLA của Bridge với ego vô tri (`AGENT2_CARLA_VALIDATION`) |
| 7 | Duyệt | Test case **không có version**: sửa ghi đè, về `PENDING`; Phê duyệt / Không phê duyệt; lịch sử quyết định lưu ở `test_case_decisions`. Xem [20](20-kich-ban-khong-version.md) |
| 8 | Khoá | Test case đưa vào phiên chạy bị khoá vĩnh viễn (`locked_at`) |
| 9 | Test suite và chạy | Chỉ test case `APPROVED`. Simulator Runner gửi phiên chạy xuống Bridge. Xem [21](21-simulator-runner-bridge.md) |
| 10 | Chế độ runtime | `SHARED` (máy CARLA mặc định) hoặc `OWN` (CARLA của người dùng). Xem [22](22-shared-runtime.md) |
| 11 | Kết quả và Replay | Pass / Fail / Error mỗi case, va chạm, TTC; `trace.json` để xem lại run |
| 12 | Tìm kiếm | RAG (pgvector) khi bật embedding hệ thống; tắt thì tìm theo từ khoá |
| 13 | Key OpenAI riêng | Mỗi user lưu key + model riêng. Xem [23](23-user-llm-key.md) |
| 14 | Tổng quan, báo cáo | Dashboard project; báo cáo sinh kịch bản và chi phí LLM |
| 15 | Nhật ký | Audit log các thao tác quan trọng |

## Ngoài phạm vi

- Xe thật, phần cứng thật.
- Nhân bản test case (để sau, [20](20-kich-ban-khong-version.md) §1).
- ADS khác ngoài `simple` (`ADS_OPTIONS` hiện chỉ có `simple`).
- Huấn luyện model, mutation tự động, preview 3D nhúng.
- Lưu trữ object riêng (MinIO/S3), hàng đợi riêng (Redis/Celery): không dùng.

## Ranh giới

| Thành phần | Sở hữu | Không làm |
|---|---|---|
| Backend | Toàn bộ dữ liệu nghiệp vụ, RBAC, audit, artifact | Không chạy CARLA |
| Agent | Sinh một kịch bản/lần gọi, đọc catalog qua API nội bộ của Backend | Không truy cập DB; ghi kết quả qua Backend |
| Bridge | Đồng bộ catalog, chạy ScenarioRunner, gửi kết quả | Không ghi DB trực tiếp; mọi thay đổi qua API/WS của Backend |
| Frontend | Giao diện | Không gọi Agent, CARLA hay DB |
