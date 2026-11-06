---
title: "Docker & CI/CD"
description: "Docker Compose, deploy VPS bằng GitHub Actions và quy trình kiểm tra trước khi push"
weight: 1
---

# Docker & CI/CD

## Docker Compose

- `docker-compose.yml`: image build từ Dockerfile của `backend/`, `agent/`, `frontend/`, cùng Postgres 17 có pgvector. Service `migrate` chạy `alembic upgrade head` trước khi Backend khởi động. Postgres nằm trong profile `local-db`.
- `docker-compose.override.yml`: tự nạp khi chạy `docker compose up`; mount code và bật reload cho dev.
- Backend gọi Agent qua `http://agent:8100`, Agent gọi ngược Backend qua `http://backend:8000`. Cổng 8100 mở ra ngoài để Bridge kết nối `ws://<host>:8100/v1/bridge/ws`.

```bash
docker compose up --build                     # dev, có reload
docker compose -f docker-compose.yml up --build   # chạy đúng image như production
docker compose up -d --build backend migrate agent  # sau khi đổi requirements.txt
```

## Deploy VPS (GitHub Actions)

- `.github/workflows/deploy.yml`: push vào `main` (hoặc chạy tay) → self-hosted runner `[self-hosted, team-65]` trên VPS ghi `.env` từ secret `ENV_FILE`, chạy `docker compose -f docker-compose.yml up -d --build --remove-orphans`, rồi chờ health check của Backend, Agent, Frontend.
- `COMPOSE_PROJECT_NAME=p065` cố định, nên volume `p065_postgres_data` giữ nguyên qua các lần deploy.
- `ENV_FILE` không được có `DATABASE_URL`, phải có `COMPOSE_PROFILES=local-db` và `DB_PASSWORD`.
- `.github/workflows/openai-switch.yml`: bật/tắt key OpenAI hệ thống theo biến `OPENAI_ENABLED`.
- `.github/workflows/ci.yml`: mỗi push vào `main` và mỗi PR chạy trên runner GitHub: `ruff check` + `pytest --cov` cho `backend/`, `agent/` (cài thêm `xmllint` để kiểm XSD), `bridge/`; `tsc`, `eslint`, `next build` cho `frontend/`. Chạy tay trước khi push:

```bash
cd backend && ruff check app tests && pytest -q
cd agent && ruff check . && pytest -q
cd bridge && ruff check . && pytest -q
cd frontend && npx tsc --noEmit && npx eslint src && npx next build
```

Hook `pre-push` của repo không chạy test; nó gửi AI log lên máy chủ chấm điểm và không chặn push. Chi tiết: [docs/17-deploy-vps.md](../../17-deploy-vps.md).

## Health check

- Backend: `/health/live`, `/health/ready`. Lưu ý `/health/ready` hiện không kiểm tra kết nối DB, nên health check vẫn qua khi Postgres đang khởi động lại.
- Agent: `/health` trả trạng thái và tên model.
