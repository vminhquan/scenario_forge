# 17 — Deploy production lên VPS (GitHub Actions)

Render không còn dùng. Production chạy Docker Compose trên VPS của team, deploy bằng self-hosted runner. Compose: [09](09-docker-deployment.md).

## 1. Workflow

| File | Kích hoạt | Việc |
|---|---|---|
| `.github/workflows/ci.yml` | `push` vào `main`, mọi PR | Lint + test + build trên runner GitHub |
| `.github/workflows/deploy.yml` | `push` vào `main`, hoặc chạy tay (`workflow_dispatch`) | Checkout → ghi `.env` → kiểm tra DB → `up -d --build` → health check |
| `.github/workflows/openai-switch.yml` | Chạy tay | Bật/tắt key OpenAI hệ thống, không build lại |

`deploy.yml` và `openai-switch.yml`:


- chạy trên runner có nhãn `[self-hosted, team-65]` (runner `team-65-minhnq-chc`);
- dùng chung `concurrency: deploy-team-65`, không huỷ lượt đang chạy → các lượt xếp hàng;
- đặt `COMPOSE_PROJECT_NAME=p065` → container `p065-<service>-1`, volume `p065_postgres_data` giữ nguyên qua các lần deploy;
- chỉ dùng `docker compose -f docker-compose.yml` (không nạp `docker-compose.override.yml`).

## 2. Cấu hình trên GitHub

Settings → Secrets and variables → Actions.

| Loại | Tên | Nội dung |
|---|---|---|
| Secret | `ENV_FILE` | Toàn bộ nội dung `.env` production (mẫu: `.env.example`). Trống → deploy lỗi |
| Variable | `OPENAI_ENABLED` | `true` = dùng key hệ thống. Khác `true` hoặc không đặt = tắt |

`ENV_FILE` bắt buộc:

| Điều kiện | Lỗi nếu sai |
|---|---|
| **Không** có dòng `DATABASE_URL=` | `ENV_FILE sets DATABASE_URL (external DB)` |
| Có `COMPOSE_PROFILES=…local-db…` | `ENV_FILE must set COMPOSE_PROFILES=local-db` |
| Có `DB_PASSWORD=` không rỗng | `ENV_FILE must set DB_PASSWORD` |

Nên đặt thêm (theo `.env.example` và `app/shared/config.py`):

| Biến | Giá trị production |
|---|---|
| `APP_ENV` | khác `development` → backend bắt buộc `JWT_SECRET`, `WORKER_SERVICE_TOKEN` không phải mặc định |
| `NEXT_PUBLIC_API_BASE_URL` | `https://api.c4-app-065.io.vn/api/v1` (theo `.env.example`) |
| `AGENT_BRIDGE_WS_URL` | `wss://bridge.c4-app-065.io.vn/v1/bridge/ws` (theo `.env.example`) |
| `CORS_ORIGINS` | Domain frontend |
| `AGENT_API_KEY`, `BRIDGE_AGENT_SECRET` | Chuỗi ngẫu nhiên dài |
| `RESEND_API_KEY`, `MAIL_FROM` | Bắt buộc để đăng ký / quên mật khẩu chạy ngoài `development` (thiếu → 503) |

[Chưa xác minh] Reverse proxy (Caddy theo ghi chú trong `.env.example`) và TLS cho các domain `c4-app-065.io.vn`, `api.…`, `bridge.…` cấu hình trên VPS, không có trong repo.

## 3. Các bước của `deploy.yml`

1. `actions/checkout@v4`.
2. Ghi `ENV_FILE` ra `.env` (`chmod 600`).
3. Xoá mọi dòng `SYSTEM_LLM_ENABLED=`, thêm `SYSTEM_LLM_ENABLED=true|false` theo `OPENAI_ENABLED`. Nếu tắt: `OPENAI_API_KEY=` bị xoá giá trị.
4. Kiểm tra DB (mục 2).
5. `docker compose -f docker-compose.yml up -d --build --remove-orphans`.
6. Health check: tối đa 40 lần × 5 giây, cả ba phải trả 2xx:
   - `http://localhost:8000/health/ready`
   - `http://localhost:8100/health`
   - `http://localhost:3000`
   Lỗi → in `ps` và `logs --tail=150 migrate backend agent frontend`, job fail.
7. Luôn in `ps`; thành công thì `docker image prune -f`.

Timeout job: 40 phút.

## 4. Deploy

| Cách | Làm |
|---|---|
| Thường | Merge / push vào `main` (Deploy chạy song song với CI, không chờ CI) |
| Chạy lại | Actions → **Deploy** → Run workflow |

Đổi `ENV_FILE` không tự deploy: chạy lại **Deploy** (hoặc **OpenAI switch** nếu chỉ cần nạp lại `.env` cho `agent` và `backend`).

`NEXT_PUBLIC_API_BASE_URL` đóng vào image frontend lúc build → đổi giá trị phải chạy **Deploy**, không dùng OpenAI switch.

## 5. Bật/tắt key OpenAI hệ thống

1. Đặt variable `OPENAI_ENABLED` = `true` hoặc `false`.
2. Actions → **OpenAI switch** → Run workflow.

Workflow không checkout: dùng `docker-compose.yml` và image của lần deploy trước trong workspace runner (không có → lỗi `Run the Deploy workflow first`). Nó ghi lại `.env` như mục 3, rồi:

```bash
docker compose -f docker-compose.yml up -d --no-build --no-deps --force-recreate agent backend
```

Health check: `http://localhost:8100/health` (24 × 5 giây); báo `OpenAI ON/OFF` theo `docker exec p065-agent-1 printenv OPENAI_API_KEY`.

Deploy sau đó đọc cùng variable nên trạng thái được giữ. Hệ quả cho người dùng: [23](23-user-llm-key.md).

## 6. Kiểm tra trên VPS

Chạy trong thư mục workspace của runner (nơi workflow checkout; [Chưa xác minh] đường dẫn cụ thể trên VPS):

```bash
export COMPOSE_PROJECT_NAME=p065
docker compose -f docker-compose.yml ps
curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:8100/health
curl -fsS -o /dev/null -w '%{http_code}\n' http://localhost:3000
docker compose -f docker-compose.yml logs --tail=200 -f backend agent
docker compose -f docker-compose.yml logs migrate        # lỗi migration
```

Không có `COMPOSE_PROJECT_NAME=p065` thì compose lấy tên thư mục và không thấy các container đã deploy.

Lệnh quản trị một lần:

```bash
docker compose -f docker-compose.yml exec backend python -m app.seed
docker compose -f docker-compose.yml exec backend python -m app.register_shared_bridge --name "Máy CARLA mặc định"
docker compose -f docker-compose.yml exec backend python -m app.register_shared_bridge --rotate
```

## 7. Rollback

Workflow không có bước rollback. Cách theo cơ chế hiện có:

| Cách | Làm |
|---|---|
| Revert | `git revert <commit>` trên `main`, push → Deploy chạy với code cũ |
| Chạy tay ref cũ | Actions → **Deploy** → Run workflow, chọn branch/tag cũ (checkout lấy ref được chọn) |

Migration Alembic không tự hạ. Rollback qua migration đã chạy cần `alembic downgrade` thủ công:

```bash
docker compose -f docker-compose.yml run --rm migrate alembic downgrade <revision>
```

`0007_flat_test_cases` không đảo ngược được (`downgrade` raise `NotImplementedError`); `0016` không xoá được giá trị enum `TRACE`. Các migration còn lại có `downgrade` nhưng chưa được kiểm thử trên dữ liệu production. Sao lưu DB (mục 8) trước khi hạ.

## 8. Dữ liệu

- Postgres nằm trong volume `p065_postgres_data`. Không chạy `down -v`.
- Artifact (`.xosc`, trace) lưu trong Postgres → sao lưu DB là đủ:

```bash
docker compose -f docker-compose.yml exec -T postgres pg_dump -U scenario scenario_forge | gzip > backup.sql.gz
```

[Chưa xác minh] Lịch sao lưu tự động trên VPS.
