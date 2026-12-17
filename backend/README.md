# Backend Scenario Forge

Backend là API FastAPI của Scenario Forge. Backend xác thực người dùng, phân quyền, lưu test case, điều phối phiên sinh (gọi agent) và phiên chạy (gửi tới Bridge).

Tài liệu chi tiết:

| Chủ đề | Tài liệu |
|---|---|
| Module, API, xác thực, RBAC, duyệt | [docs/03-backend.md](../docs/03-backend.md) |
| Bảng, enum, migration, tìm kiếm, audit | [docs/04-co-so-du-lieu.md](../docs/04-co-so-du-lieu.md) |
| Docker Compose, biến môi trường, script quản trị | [docs/09-van-hanh.md](../docs/09-van-hanh.md) |
| Bộ test và lệnh chạy | [docs/10-kiem-thu.md](../docs/10-kiem-thu.md) |

## Cấu trúc

```text
app/
├── main.py              # tạo app, middleware, mount router dưới /api/v1
├── shared/              # config.py, domain/ (lỗi, policy), infrastructure/ (ORM, DB, audit, bảo mật)
├── modules/<tên>/       # router.py, schemas.py, service.py
└── seed.py, seed_test_suite.py, register_shared_bridge.py, purge_behaviour.py
migrations/              # Alembic; versions/ là chuỗi đang dùng, legacy/ chỉ để tham khảo
tests/unit/              # test không cần PostgreSQL
```

Danh sách module và trách nhiệm: [docs/03-backend.md](../docs/03-backend.md).

## Chạy bằng Docker Compose

Tại thư mục gốc repo:

```bash
cp .env.example .env          # thay mọi giá trị replace-with-... bằng secret thật
docker compose up -d --build  # service migrate chạy alembic upgrade head trước khi Backend khởi động
```

API docs: `http://localhost:8000/docs`.

## Chạy không dùng Docker

```bash
cd backend
python -m venv .venv
.venv/bin/pip install -r requirements.txt
set -a && . ../.env && set +a     # DATABASE_URL phải trỏ tới PostgreSQL có extension pgvector
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Tạo Admin và project đầu tiên. Không có tài khoản hoặc mật khẩu mặc định.

```bash
INITIAL_ADMIN_EMAIL=admin@example.com INITIAL_ADMIN_PASSWORD='<mat-khau-manh>' .venv/bin/python -m app.seed
```

## Thay đổi schema

1. Sửa model trong `app/shared/infrastructure/models.py`.
2. Sinh migration: `.venv/bin/alembic revision --autogenerate -m "<mô tả>"`.
3. Đọc lại file sinh ra trước khi commit.
4. Chạy `.venv/bin/alembic upgrade head`, rồi `.venv/bin/alembic check`.

Autogenerate không sinh extension, trigger, function, dữ liệu seed hay giá trị enum mới. Viết tay các phần này bằng `op.execute`. Giá trị enum mới dùng `ALTER TYPE ... ADD VALUE` trong `autocommit_block()`.

DB còn ở chuỗi migration cũ: `migrations/legacy_bridge.py` chuyển revision cũ sang chuỗi hiện tại. Chi tiết: [docs/04-co-so-du-lieu.md](../docs/04-co-so-du-lieu.md).

## Kiểm tra

```bash
.venv/bin/python -m ruff check app tests
.venv/bin/python -m pytest -q
```
