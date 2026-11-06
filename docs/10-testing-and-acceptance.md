# 10 — Kiểm thử và tiêu chí nghiệm thu

## 1. Chạy test

```bash
cd backend  && pytest -q && ruff check app tests
cd agent    && pytest -q
cd bridge   && pytest -q
cd frontend && npx tsc --noEmit && npx eslint src && npx next build
```

Không cần CARLA, OpenAI hay PostgreSQL thật. Frontend không có unit test; kiểm tra bằng type-check, lint và build.

CI: `.github/workflows/ci.yml` (push `main`, mọi PR, runner GitHub) chạy `ruff check` + `pytest --cov` cho backend, agent, bridge và `tsc` + `eslint` + `next build` cho frontend. `deploy.yml` (push `main`, runner self-hosted, không chờ CI) build Docker Compose + health check; `openai-switch.yml` bật/tắt key hệ thống. Kết quả đo: [eval/results/report.md](../eval/results/report.md).

## 2. Bộ test theo thành phần

### Backend — `backend/tests/unit/` (pytest, `asyncio_mode = auto`)

| File | Phủ |
|---|---|
| `test_policies.py` | quyền theo vai trò/trách nhiệm, self-review, owner/admin; case chưa lock sửa được (trừ DISCARDED), case đã lock không đổi, chỉ PENDING được duyệt, chỉ APPROVED vào suite |
| `test_bridge.py` | OTP 6 số, hash, rate limit, token Bearer, khoá connection, verdict collision, gunzip catalog chống bomb, ADS hợp lệ |
| `test_catalog_and_generation.py` | catalog DEFAULT hợp lệ, content hash, catalog v2, upload/import, metadata options, ánh xạ môi trường/danger, ràng buộc ego/adversary |
| `test_runtime_scope.py` | lọc theo chế độ SHARED/OWN, hàng đợi shared FIFO ([22](22-shared-runtime.md)) |
| `test_builder.py` | Builder session: 1–30 case, ego chung, tiêu đề, sự kiện → case đã lưu |
| `test_agent_tools.py` | tool tra cứu map (site, tốc độ, junction, xe, thời tiết) |
| `test_library_search.py` | `keyword_score` bỏ dấu, dòng mô tả scenario cho `search_text` |
| `test_odd_planner.py` | ODD planner: phủ cặp giá trị, phân tầng, cắt ngoài ODD, báo gap |
| `test_generation_report.py` | điều kiện valid, ODD coverage, báo cáo lỗi/chi phí |
| `test_user_llm_key.py` | key mã hoá, công tắc hệ thống, ưu tiên key cá nhân, rate limit ([23](23-user-llm-key.md)) |
| `test_validation_trace.py` | trace.v1 xem trước gắn với XOSC |
| `test_email_codes.py` | mã email 6 số, mật khẩu ≥ 12 ký tự |

Fixture: `backend/tests/fixtures/Town10HD_Opt.json`. Phụ thuộc DB/agent/HTTP được thay bằng `FakeSession`, `FakeAgent`, `monkeypatch` (`httpx.AsyncClient`, settings).

### Agent — `agent/tests/`

| File | Phủ |
|---|---|
| `test_scenario.py` | lane graph, dựng scenario/XOSC, giới hạn vật lý, tuning bằng mô phỏng, phát hiện cut-in vô nghĩa/không tránh được, junction |
| `test_graph.py` | vòng LangGraph: đọc song song → submit → build → save, retry khi sai cấu trúc, hết lượt, cộng usage |
| `test_planner.py` | planner đánh giá + lập kế hoạch, Builder session, endpoint NDJSON |
| `test_bridges.py` | token theo bridge, kiểm tra trên CARLA qua Bridge, crash/không crash, trace không gửi cho LLM |
| `test_tools.py` | tool cho LLM, từ chối map không chọn, save gọi Backend |
| `test_llm.py` | client OpenAI, lỗi thành mã người dùng hiểu, key/model cá nhân |
| `test_service.py` | HTTP boundary cần key + backend, lỗi LLM → 503 |

Fake: `agent/tests/world.py` (snapshot CARLA tổng hợp), `FakeCompletions` (OpenAI), `FakeBackend`, `FakeBridges`. XOSC kiểm bằng `xmllint --schema agent/knowledge/schemas/OpenSCENARIO_1_0.xsd`; **bỏ qua nếu máy không có `xmllint`**.

### Bridge — `bridge/tests/`

| File | Phủ |
|---|---|
| `test_runner.py` | chuẩn bị XOSC cho ScenarioRunner, đọc report, timeout, huỷ run, validate, ADS vs no-brain ego, upload trace + min TTC |
| `test_carla_catalog.py` | trích catalog từ CARLA, bỏ map tiện ích, catalog v2, lỗi API/server |
| `test_cut_in_sites.py` | trích corridor cut-in hợp lệ, junction approach |
| `test_runtime.py` | phát hiện CARLA, wheel client, patch, môi trường runner, `sync` chạy trong runner Python |
| `test_api_upload.py` | upload catalog gzip + retry, fallback JSON, catalog shared không có `connection_uid`, retry trace |
| `test_bridge.py` | probe cổng, config, token, shared machine pair, một bridge mỗi CARLA |
| `test_channel.py` | kênh WS: dừng khi hết project (trừ shared), `run.cancel`, CARLA down |
| `test_agent_link.py` | Bridge trả lời agent2 qua socket riêng |

Fake: `bridge/tests/fake_carla/carla` (module `carla` giả).

## 3. Tiêu chí nghiệm thu

| Yêu cầu | Bằng chứng |
|---|---|
| Đăng nhập + RBAC | `test_policies.py`; API trả 403 khi thiếu quyền ([06](06-auth-rbac-approval.md), [16](16-phan-quyen-va-man-hinh.md)) |
| Test case không version | sửa ⇒ về `PENDING`, tăng `revision`; đã vào run (`locked_at`) ⇒ không sửa được ([20](20-kich-ban-khong-version.md)) |
| Duyệt | chỉ PENDING; reviewer không tự duyệt case mình tạo/sửa nếu không có self-review; `expected_revision` lệch ⇒ 409 |
| Suite chỉ nhận APPROVED | `test_policies.py` + API ([07](07-test-suite-and-run.md)) |
| Catalog | `scenario-forge-bridge sync` đẩy lên `/bridge/catalog`; project SHARED dùng snapshot `DEFAULT` ([21](21-simulator-runner-bridge.md), [22](22-shared-runtime.md)) |
| Sinh scenario | Agent trả XOSC hợp lệ XSD, đã kiểm trên CARLA qua Bridge ([19](19-agent-sinh-kich-ban.md)) |
| Chạy | `POST /simulator-runs` → job → kết quả + trace (Run Replay); huỷ khi đổi chế độ (`MODE_SWITCHED`) |
| Tìm kiếm | filter SQL luôn áp dụng; có key hệ thống ⇒ `retrieval_mode = hybrid`, không ⇒ `keyword` ([08](08-search-audit-storage.md)) |
| Audit | mọi hành động thay đổi dữ liệu có dòng `audit_logs` cùng transaction; ADMIN đọc được |
| Artifact | XOSC/trace lưu trong bảng `artifacts`, tải qua `/artifacts/{id}/download` cùng project |

## 4. Definition of Done

- Rule domain có unit test (không cần DB).
- API có kiểm quyền; hành động thay đổi dữ liệu gọi `record_audit`.
- Migration Alembic nếu đổi schema.
- Bốn lệnh ở §1 xanh.
- Cập nhật tài liệu `docs/` liên quan.

## 5. Chưa có

- Integration test với PostgreSQL + pgvector thật (migration, trigger, locking, ranking vector).
- E2E frontend (Playwright).
- Test chạy trên CARLA thật trong CI.
