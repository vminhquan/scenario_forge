# Tài liệu Scenario Forge

Tài liệu kỹ thuật và sản phẩm của Scenario Forge. Giới thiệu và cách chạy local: [README gốc](../README.md). Cài và dùng Bridge: [bridge/README.md](../bridge/README.md).

Stack: Next.js 16 · FastAPI · LangGraph · PostgreSQL 17 + pgvector · Bridge CLI (CARLA 0.9.15 / 0.9.16). Không dùng MinIO, Redis hay worker riêng: artifact lưu trong Postgres, CARLA chạy qua Bridge.

## Thiết kế hệ thống

| # | Tài liệu | Nội dung |
|---|---|---|
| 00 | [Phạm vi sản phẩm](00-scope-flow-b.md) | Làm gì, không làm gì, ranh giới giữa các service |
| 01 | [Kiến trúc hệ thống](01-system-architecture.md) | Service, luồng dữ liệu, Bridge, chế độ SHARED / OWN |
| 02 | [Backend FastAPI](02-backend-clean-architecture.md) | Module, cấu trúc, quy tắc phụ thuộc |
| 03 | [Frontend Next.js](03-frontend-architecture.md) | Route, feature, gọi API, xác thực |
| 04 | [Cơ sở dữ liệu](04-database-design.md) | Bảng, quan hệ, pgvector, danh sách migration |
| 05 | [API contract](05-api-contract.md) | Endpoint REST, WebSocket, định dạng lỗi |
| 06 | [Xác thực, RBAC, duyệt](06-auth-rbac-approval.md) | Đăng nhập, token, ma trận quyền, luồng duyệt |
| 07 | [Test Suite và phiên chạy](07-test-suite-and-run.md) | Tạo run, trạng thái job, kết quả, giới hạn |
| 08 | [Search, Audit, lưu trữ](08-search-audit-storage.md) | Bộ lọc, semantic ranking, nhật ký, artifact |
| 13 | [RAG / Semantic Search](13-rag-search-filter.md) | Các endpoint tìm kiếm và embedding |
| 16 | [Phân quyền và màn hình](16-phan-quyen-va-man-hinh.md) | Ai thấy màn nào, làm được gì |
| 19 | [Agent sinh kịch bản](19-agent-sinh-kich-ban.md) | Nguồn catalog, planner → LangGraph, kiểm tra CARLA |
| 20 | [Kịch bản không version](20-kich-ban-khong-version.md) | Sinh một lần, sửa ghi đè, khoá khi chạy |
| 21 | [Simulator Runner qua Bridge](21-simulator-runner-bridge.md) | Giao thức `run.assign` → `job.*` → `run.completed` |
| 22 | [Shared runtime và Run Replay](22-shared-runtime.md) | Máy CARLA mặc định, trace, xem lại run |
| 23 | [API key LLM của người dùng](23-user-llm-key.md) | Key và model OpenAI riêng, chế độ hệ thống |
| 24 | [Tài khoản khách](24-guest-accounts.md) | Dùng thử không cần đăng nhập, quota, dọn dữ liệu |

Số thứ tự giữ nguyên theo lịch sử nên có khoảng trống (11, 12, 15, 18 đã bỏ vì thiết kế cũ không còn dùng).

## Vận hành

| # | Tài liệu | Nội dung |
|---|---|---|
| 09 | [Docker Compose](09-docker-deployment.md) | Service, profile `local-db`, file dev override, biến môi trường |
| 10 | [Kiểm thử và nghiệm thu](10-testing-and-acceptance.md) | Bộ test từng thành phần, bản giả, tiêu chí nghiệm thu |
| 14 | [Dữ liệu mẫu](14-mock-test-case-data.md) | `seed.py`, `seed_test_suite.py` |
| 17 | [Deploy lên VPS](17-deploy-vps.md) | GitHub Actions self-hosted runner, secret, health check, rollback |

## Sản phẩm và quản lý dự án

| Thư mục | Nội dung |
|---|---|
| [product/](product/) | Product Brief, PRD, scope, User Guide, UI flow, proposal |
| [research/](research/) | Đối thủ, niche, dữ liệu, tính khả thi |
| [project-management/](project-management/) | Phân vai, gate deliverables, checklist MVP, AI log |
| [meeting-notes/](meeting-notes/) | Biên bản họp, bộ câu hỏi phỏng vấn |
| [guide/](guide/) | Technical Book (đồng bộ lên trang sách của chương trình, do book-maintainers duyệt) |
| [readme-media/](readme-media/) | Ảnh dùng trong README gốc |
