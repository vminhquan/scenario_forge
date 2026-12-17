# Test Backend

`unit/` chứa test không cần PostgreSQL: policy, quy tắc duyệt, phán quyết, tìm kiếm, phiên sinh, API key LLM, tài khoản khách. Test gọi service dùng bản giả cho session và hàm ghi audit.

Chạy: `.venv/bin/python -m pytest -q` trong `backend/`. Các lệnh khác: [docs/10-kiem-thu.md](../../docs/10-kiem-thu.md).

Chưa có integration test với PostgreSQL + pgvector thật (migration, enum, JSONB, khóa dòng, trigger `trg_suite_item_approved`).
