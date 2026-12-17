# 10 — Kiểm thử

Tài liệu này trả lời: mỗi thành phần có bộ test nào, chạy test bằng lệnh gì (trên máy và trong container), test dùng bản giả (fake) nào thay cho CARLA, LLM và service khác, và CI chạy gì.

Nguồn code: [backend/tests/](../backend/tests/), [backend/pyproject.toml](../backend/pyproject.toml), [agent/tests/](../agent/tests/), [agent/ruff.toml](../agent/ruff.toml), [agent/eval/](../agent/eval/), [bridge/tests/](../bridge/tests/), [bridge/pyproject.toml](../bridge/pyproject.toml), [frontend/package.json](../frontend/package.json), [eval/results/report.md](../eval/results/report.md), [.github/workflows/ci.yml](../.github/workflows/ci.yml).

## 1. Tổng quan

| Thành phần | Bộ test | Công cụ | Lint / kiểm tra kiểu | Cần service thật? |
|---|---|---|---|---|
| Backend | `backend/tests/unit/` | pytest, pytest-asyncio (`asyncio_mode = "auto"`) | `ruff check app tests` (luật `F`) | Không: không cần PostgreSQL, agent hay CARLA |
| agent | `agent/tests/` | pytest | `ruff check .` (luật `F`) | Không: không cần OpenAI, Backend hay Bridge. `xmllint` tùy chọn. |
| Bridge | `bridge/tests/` | pytest | `ruff check .` (luật `E`, `F`, `I`, `B`) | Không: không cần CARLA, ScenarioRunner hay Backend |
| Frontend | Không có test tự động | — | `tsc --noEmit`, `eslint src`, `next build` | Không |

Kết quả chạy ngày 2026-12-17 trên macOS, Python 3.11.0, nhánh `main`, HEAD `32f2734` cộng thay đổi chưa commit trong working tree (chủ yếu đổi đường dẫn tài liệu trong comment):

| Thành phần | Lệnh | Kết quả |
|---|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest -q` | 137 passed |
| agent | `cd agent && <venv>/bin/python -m pytest -q` | 100 passed |
| Bridge | `cd bridge && PYTHONPATH=. <venv>/bin/python -m pytest -q` | 89 passed |
| Backend ruff | `cd backend && ruff check app tests` | All checks passed |
| agent ruff | `cd agent && ruff check .` | All checks passed |
| Bridge ruff | `cd bridge && ruff check .` | All checks passed |
| Frontend | `npx tsc --noEmit`, `npx eslint src` | Không chạy được trên máy: `node_modules` trên host thiếu `typescript`, `eslint` lỗi khi nạp module. UNKNOWN: kết quả hiện tại. |

## 2. Backend

### 2.1. Bộ test

Số test đếm bằng `pytest --collect-only` ngày 2026-12-17.

| File | Số test | Nội dung chính |
|---|---:|---|
| `test_catalog_and_generation.py` | 40 | Catalog CARLA, sinh kịch bản, lưu kết quả. Dùng [fixtures/Town10HD_Opt.json](../backend/tests/fixtures/Town10HD_Opt.json). |
| `test_policies.py` | 24 | Phân quyền (RBAC) |
| `test_bridge.py` | 12 | Mã ghép 6 số, HMAC, giới hạn nhập sai, token Bearer, `collision_verdict`, `gunzip_limited`, kênh agent trong `bridge.welcome`, ADS hợp lệ |
| `test_agent_tools.py` | 9 | Tool tìm vị trí trên map cho agent |
| `test_builder.py` | 8 | Test Case Builder |
| `test_test_spec.py` | 8 | Đặc tả test case |
| `test_odd_planner.py` | 7 | ODD planner |
| `test_guest_accounts.py` | 6 | Tài khoản khách |
| `test_user_llm_key.py` | 6 | API key LLM của người dùng |
| `test_generation_report.py` | 5 | Báo cáo sinh kịch bản |
| `test_runtime_scope.py` | 5 | Lọc dữ liệu theo chế độ `SHARED`/`OWN`, hàng đợi máy CARLA mặc định |
| `test_validation_trace.py` | 3 | Lưu trace của lần kiểm tra cho agent |
| `test_email_codes.py` | 2 | Mã OTP email |
| `test_library_search.py` | 2 | Tìm kiếm thư viện test case |
| **Tổng** | **137** | |

Bản giả trong Backend:

| Bản giả | File | Thay cho |
|---|---|---|
| `FakeAgent` | `test_builder.py` | HTTP client tới agent (`title`, `builder_run` trả luồng sự kiện cố định) |
| `FakeSession` | `test_builder.py`, `test_validation_trace.py` | Phiên SQLAlchemy |

Cấu hình pytest nằm trong [backend/pyproject.toml](../backend/pyproject.toml): `testpaths = ["tests"]`, `pythonpath = ["."]`, `asyncio_mode = "auto"`. `pytest`, `pytest-asyncio` và `ruff` nằm trong [backend/requirements.txt](../backend/requirements.txt).

### 2.2. Chạy trên máy

```bash
cd backend
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/ruff check app tests
```

### 2.3. Chạy trong container

Image Backend ([backend/Dockerfile](../backend/Dockerfile)) chỉ chép `app/`, `migrations/`, `alembic.ini`, `start.sh`. Image không có `tests/` và `pyproject.toml`. Người chạy PHẢI chép hai mục này vào container trước:

```bash
docker cp backend/tests scenario_forge-backend-1:/app/tests
docker cp backend/pyproject.toml scenario_forge-backend-1:/app/pyproject.toml
docker exec scenario_forge-backend-1 sh -c "cd /app && python -m pytest -q"
```

Tên container `scenario_forge-backend-1` theo tên project Compose mặc định (tên thư mục repo). Deploy VPS dùng `COMPOSE_PROJECT_NAME: p065` ([deploy.yml](../.github/workflows/deploy.yml)), nên tên container trên VPS khác. Cách không phụ thuộc tên: `docker compose cp backend/tests backend:/app/tests`.

## 3. agent

### 3.1. Bộ test

| File | Số test | Nội dung chính |
|---|---:|---|
| `test_scenario.py` | 45 | Lane graph, dựng kịch bản, mô phỏng, render XOSC, kiểm tra XSD |
| `test_planner.py` | 16 | Đánh giá mô tả (assess), pairwise, dải tốc độ |
| `test_graph.py` | 15 | LangGraph: đọc song song, nộp, tune, gửi lỗi về LLM, tự dựng case sau khi hết lượt |
| `test_bridges.py` | 10 | Token Bridge, phán quyết CARLA, trace không gửi cho LLM, va vật khác không phải va chạm hợp lệ |
| `test_llm.py` | 7 | Client OpenAI: tool call, mã lỗi, key của người dùng, bỏ tham số model từ chối |
| `test_tools.py` | 5 | Tool cho LLM: tìm vị trí, mô tả vị trí, lưu kịch bản |
| `test_service.py` | 2 | Biên HTTP: API key, Backend, lỗi LLM trả 503 |
| **Tổng** | **100** | |

Bản giả trong agent:

| Bản giả | File | Thay cho |
|---|---|---|
| `ScriptedLLM` | `test_service.py` | LLM. Mỗi lượt trả danh sách tool call cố định. Ghi lại message đã gửi. |
| `FakeCompletions`, `fake_client` | `test_llm.py` | SDK OpenAI (`chat.completions.create`) |
| `FakeBackend` | `test_service.py` | Endpoint lưu kịch bản nội bộ của Backend. `save_error=True` giả lỗi 500. |
| `FakeBridges` | `test_bridges.py` | `BridgeRegistry`. Trả lần lượt các `CarlaVerdict` cho trước (`CRASH`, `MISS`, `AWAY`). |
| Snapshot tổng hợp | [world.py](../agent/tests/world.py) | Catalog CARLA: road 1 (300 m) nối road 2 (200 m), road 10 qua junction 50 (bốn nhánh) vào road 12 |

### 3.2. Kiểm tra XSD bằng xmllint

`test_a_motorcycle_cut_in_passes_and_exports_valid_open_scenario` ([test_scenario.py](../agent/tests/test_scenario.py)) ghi XOSC ra file rồi chạy:

```bash
xmllint --noout --schema agent/knowledge/schemas/OpenSCENARIO_1_0.xsd scenario.xosc
```

Test chỉ chạy bước này khi `shutil.which("xmllint")` tìm thấy lệnh. Máy không có `xmllint` thì test vẫn PASS nhưng không kiểm XSD. CI cài `libxml2-utils` để có `xmllint`.

### 3.3. Chạy trên máy

`pytest` không nằm trong [agent/requirements.txt](../agent/requirements.txt). Người chạy PHẢI cài thêm.

```bash
cd agent
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt pytest ruff
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

Dùng `python -m pytest`, không dùng lệnh `pytest` trần. agent không có cấu hình pytest (`pythonpath`). Ngày 2026-12-17, lệnh `pytest -q` trần trong `agent/` báo `ModuleNotFoundError: No module named 'app'` ở 7 file test. `python -m pytest` thêm thư mục hiện tại vào `sys.path` nên chạy được.

### 3.4. Chạy trong container

Image agent ([agent/Dockerfile](../agent/Dockerfile)) chỉ chép `app/` và `knowledge/`, và không cài `pytest`. UNKNOWN: repo chưa có quy trình chạy test agent trong container.

### 3.5. Đánh giá với model thật

[agent/eval/run_assess.py](../agent/eval/run_assess.py) chạy bước ASSESS trên model thật và chấm theo kết quả mong đợi. Script không thuộc pytest và không chạy trong CI.

```bash
cd agent
OPENAI_API_KEY=sk-... python -m eval.run_assess [--model gpt-4o-mini] [--out report.json]
```

| Mục | Giá trị |
|---|---|
| Bộ prompt | 6 file trong [agent/eval/prompts/](../agent/eval/prompts/): `ambiguous`, `clear`, `context_only`, `english`, `numbers`, `unsupported`. Mỗi file 4 prompt, tổng 24 prompt. |
| Model mặc định | `gpt-4o-mini` |
| Kỳ vọng có thể kiểm | `valid`, `actor`, `situation`, `behaviours_any`, `missing`, `questions`, `unsupported_contains`, `unsupported_any`, `fixed`, `not_fixed`, `objective_contains`, `requirement_ref` |
| Mã thoát | 0: mọi prompt đạt. 1: có prompt không đạt. 2: không tạo được client LLM. |

UNKNOWN: repo chưa lưu kết quả của script này.

## 4. Bridge

### 4.1. Bộ test

| File | Số test | Nội dung chính |
|---|---:|---|
| `test_runner.py` | 36 | `prepare_xosc`, `parse_result`, `judge`, `incident_facts`, timeout, hủy phiên, ADS, `validate`, upload trace, thăm dò CARLA qua client, đổi runner theo phiên bản CARLA, máy mặc định không di chuyển camera |
| `test_carla_catalog.py` | 12 | Bỏ map tiện ích, gộp `_Opt`, trường catalog v2, API không hỗ trợ không làm hỏng map |
| `test_cut_in_sites.py` | 10 | Đoạn đường tạt đầu: chỉ nhận làn kề cùng chiều, loại đoạn ngắn hoặc đứt |
| `test_runtime.py` | 10 | Phiên bản từ wheel, tìm thư mục CARLA, chọn wheel client, bản vá ScenarioRunner, biến môi trường runner |
| `test_bridge.py` | 8 | Thăm dò cổng, URL WebSocket, cấu hình, lưu token ra file, chuyển giữa máy mặc định và máy ghép |
| `test_api_upload.py` | 7 | Upload catalog gzip, thử lại khi lỗi tạm, rơi về JSON thường, catalog máy mặc định không có `connection_uid`, upload trace thử lại tới khi có kết quả |
| `test_channel.py` | 4 | Bridge không có project thì dừng, máy mặc định không dừng, `run.cancel` tới executor, thoát khi CARLA tắt |
| `test_agent_link.py` | 2 | Trả `validate.result` qua socket agent, dừng khi token bị từ chối |
| **Tổng** | **89** | |

### 4.2. Bản giả trong Bridge

| Bản giả | File | Thay cho | Cách dùng |
|---|---|---|---|
| Gói `carla` giả | [bridge/tests/fake_carla/carla/__init__.py](../bridge/tests/fake_carla/carla/__init__.py) | CARLA Python API | Fixture `fake_carla` thêm thư mục vào `sys.path` (`monkeypatch.syspath_prepend`). Gói ghi lại map đã mở (`LOADS`), actor đã xóa (`DESTROYED`), settings (`SETTINGS`). `DEAD["value"] = True` giả CARLA treo. |
| `FAKE_SCENARIO_RUNNER` | `test_runner.py` | `scenario_runner.py` v0.9.16 | Fixture `cfg` ghi script này vào thư mục tạm. Script nhận cùng tham số CLI và ghi báo cáo `--json` cùng dạng. Luôn thoát mã 120. |
| Biến `FAKE_*` | `test_runner.py` | Hành vi ScenarioRunner | `FAKE_COLLISIONS` (số va chạm), `FAKE_SLEEP` (thời gian chạy), `FAKE_TRACE` (nội dung `trace.json`), `FAKE_HANG_AFTER_ERROR` (in traceback và dòng thoát rồi treo) |
| Fixture `isolated` (autouse) | `test_runner.py` | Thư mục cấu hình, thăm dò CARLA | Đặt `SF_BRIDGE_CONFIG_DIR` vào thư mục tạm. Thay `probe_carla_rpc` bằng hàm luôn trả CARLA tới được. |
| `Recorder` | `test_api_upload.py` | `httpx.post` | Trả lần lượt response hoặc exception cho trước. Fixture `no_sleep` bỏ thời gian chờ thử lại. |
| `FakeSocket` | `test_channel.py` | WebSocket tới Backend | |
| `FakeExecutor` | `test_agent_link.py` | `RunExecutor` | |
| `Waypoint`, `RuledWaypoint` | `test_cut_in_sites.py` | Waypoint CARLA | |

Ruff bỏ qua `tests/fake_carla` (`extend-exclude` trong [bridge/pyproject.toml](../bridge/pyproject.toml)).

### 4.3. Chạy trên máy

```bash
cd bridge
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest -q
ruff check .
```

`pip install -e` cài gói `scenario_forge_bridge`, nên lệnh `pytest` trần chạy được. Không cài gói thì dùng `PYTHONPATH=. python -m pytest -q`.

Bridge chạy trên máy người dùng, không có container. Test không cần CARLA thật.

## 5. Frontend

[frontend/package.json](../frontend/package.json) có script `dev`, `build`, `start`, `lint` (`eslint`). Không có script test. Repo không có file `*.test.*` hoặc `*.spec.*` trong `frontend/src`.

Kiểm tra gồm:

```bash
cd frontend
npm ci
npx tsc --noEmit
npx eslint src
npx next build      # cần NEXT_PUBLIC_API_BASE_URL, CI đặt http://localhost:8000/api/v1
```

Host của máy phát triển có thể không có đủ `node_modules`. Khi chạy stack dev bằng Compose (file [docker-compose.override.yml](../docker-compose.override.yml), target `dev`), container frontend có `node_modules` đầy đủ và mount mã nguồn:

```bash
docker compose exec frontend npx tsc --noEmit
docker compose exec frontend npx eslint src
```

Image production (target `runner`) chỉ có bản build standalone. Image này KHÔNG chạy được `tsc` hay `eslint`.

## 6. CI

[.github/workflows/ci.yml](../.github/workflows/ci.yml) chạy khi push lên `main`, khi có pull request, và khi chạy tay (`workflow_dispatch`). Bốn job chạy trên `ubuntu-latest`:

| Job | Thư mục | Môi trường | Bước |
|---|---|---|---|
| `backend` | `backend` | Python 3.11 | `pip install -r requirements.txt pytest-cov` → `ruff check app tests` → `pytest -q --cov=app --cov-report=term` |
| `agent` | `agent` | Python 3.11 | `apt-get install libxml2-utils` → `pip install -r requirements.txt pytest pytest-cov ruff` → `ruff check .` → `pytest -q --cov=app --cov-report=term` |
| `bridge` | `bridge` | Python 3.11 | `pip install -e '.[dev]' pytest-cov` → `ruff check .` → `pytest -q --cov=scenario_forge_bridge --cov-report=term` |
| `frontend` | `frontend` | Node 22 | `npm ci` → `npx tsc --noEmit` → `npx eslint src` → `npx next build` |

CI không cần secret hay service. Theo chú thích đầu file, test dùng bản giả cho CARLA, OpenAI và Backend.

INFERENCE: job `agent` gọi `pytest -q` trần. Mục 3.3 cho thấy lệnh này không import được `app` trên máy khi gói agent không được cài. UNKNOWN: trạng thái thực của job `agent` trên GitHub Actions (không truy cập được lịch sử chạy).

Workflow khác không chạy test:

| Workflow | Việc làm |
|---|---|
| [deploy.yml](../.github/workflows/deploy.yml) | Deploy lên VPS qua self-hosted runner khi push `main` |
| [openai-switch.yml](../.github/workflows/openai-switch.yml) | Chạy tay. Tạo lại container `agent` và `backend` rồi kiểm tra `/health`. |

## 7. Kiểm thử với CARLA thật

Bộ test tự động không chạy CARLA. Kiểm thử trên CARLA thật đi qua sản phẩm:

1. Chạy Bridge với CARLA (xem [07](07-bridge-va-chay-kich-ban.md)).
2. Sinh test case. agent kiểm tra kịch bản trên CARLA với ego không phản ứng (xem [06](06-agent-sinh-kich-ban.md)).
3. Tạo phiên chạy và xem phán quyết, trace, Run Replay.

Thư mục [scripts/](../scripts/) có một số script tên `test_*`, `verify_*`, `smoke_*` (ví dụ `smoke_closed_loop.py`, `verify_phase1.py`). Các script `smoke_closed_loop.py` và `verify_phase1.py` import `src.services…`. Repo không có thư mục `src/` ở gốc. INFERENCE: các script này thuộc mã cũ và không chạy được với cấu trúc hiện tại.

## 8. Báo cáo đánh giá cũ

[eval/results/report.md](../eval/results/report.md) ghi số đo ngày 2026-10-17 (commit `3d2c70e`): 122 test Backend, 83 test agent, 85 test Bridge. Các số này cũ hơn kết quả ở mục 1. Người đọc NÊN dùng số ở mục 1 hoặc chạy lại.
