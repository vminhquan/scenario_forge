# Evaluation Evidence — Scenario Forge

Deliverable #10. Mỗi số liệu ghi nguồn và ngày đo. Chỗ nào chưa đo thì ghi "Chưa có dữ liệu", không ước lượng.

## 1. Test tự động

Đo ngày 17/10/2026 trên macOS, Python 3.11, commit `3d2c70e` (cộng thay đổi tài liệu chưa commit). Lệnh giống job trong [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml).

| Thành phần | Test | Kết quả | Coverage (dòng) | Lint / typecheck |
|---|---:|---|---:|---|
| Backend (`backend/tests`) | 122 | 122 passed (5.2 s) | 48% | `ruff check` sạch |
| Agent (`agent/tests`) | 83 | 83 passed (27.0 s) | 93% | `ruff check` sạch |
| Bridge (`bridge/tests`) | 85 | 85 passed (7.1 s) | 73% | `ruff check` sạch |
| Frontend | — | — | — | `tsc --noEmit`, `eslint src`, `next build` đều thành công |
| **Tổng** | **290** | **290 passed, 0 failed** | | |

Không cần CARLA, OpenAI hay Postgres thật: test dùng bản giả. XOSC sinh ra được kiểm tra bằng XSD OpenSCENARIO 1.0 (`xmllint`).

Coverage tính bằng `pytest --cov` trên package `app` / `scenario_forge_bridge`. Backend thấp hơn vì phần lớn router và truy vấn DB chưa có test tích hợp.

## 2. Test → tính năng

| Tính năng | File test | Số test |
|---|---|---:|
| Catalog CARLA, sinh kịch bản, lưu kết quả | `backend/tests/unit/test_catalog_and_generation.py` | 39 |
| Phân quyền (RBAC) | `backend/tests/unit/test_policies.py` | 24 |
| Mã ghép OTP, giới hạn nhập sai, token Bridge | `backend/tests/unit/test_bridge.py` | 12 |
| Tool tìm vị trí trên map cho Agent | `backend/tests/unit/test_agent_tools.py` | 9 |
| Test Case Builder | `backend/tests/unit/test_builder.py` | 8 |
| ODD planner | `backend/tests/unit/test_odd_planner.py` | 7 |
| API key LLM của người dùng | `backend/tests/unit/test_user_llm_key.py` | 6 |
| Báo cáo sinh kịch bản | `backend/tests/unit/test_generation_report.py` | 5 |
| Chế độ SHARED / OWN | `backend/tests/unit/test_runtime_scope.py` | 5 |
| Trace kiểm tra kịch bản | `backend/tests/unit/test_validation_trace.py` | 3 |
| Mã OTP email | `backend/tests/unit/test_email_codes.py` | 2 |
| Tìm kiếm thư viện | `backend/tests/unit/test_library_search.py` | 2 |
| Dựng kịch bản, lane graph, mô phỏng, XOSC + XSD | `agent/tests/test_scenario.py` | 38 |
| LangGraph workflow | `agent/tests/test_graph.py` | 14 |
| Multi-agent planner | `agent/tests/test_planner.py` | 10 |
| Kênh Bridge ↔ Agent | `agent/tests/test_bridges.py` | 8 |
| LLM client | `agent/tests/test_llm.py` | 6 |
| Tool đọc lane graph / catalog | `agent/tests/test_tools.py` | 5 |
| Service API | `agent/tests/test_service.py` | 2 |
| Chạy ScenarioRunner, vá XOSC, timeout | `bridge/tests/test_runner.py` | 33 |
| Đọc catalog CARLA | `bridge/tests/test_carla_catalog.py` | 11 |
| Vị trí tạt đầu trên map | `bridge/tests/test_cut_in_sites.py` | 10 |
| Môi trường runner theo bản CARLA | `bridge/tests/test_runtime.py` | 10 |
| Kiểm tra cổng CARLA, cấu hình, lưu token, chuyển shared ↔ pair | `bridge/tests/test_bridge.py` | 8 |
| Gửi catalog / trace (gzip), thử lại khi lỗi tạm thời | `bridge/tests/test_api_upload.py` | 7 |
| Giao thức WebSocket | `bridge/tests/test_channel.py` | 4 |
| Kênh Bridge → Agent | `bridge/tests/test_agent_link.py` | 2 |

## 3. Chạy end-to-end trên CARLA

Một lượt demo ngày 11/10/2026 (nguồn: `frontend/src/features/landing/content.ts`, `demoRun`):

| Chỉ số | Giá trị |
|---|---|
| Mô tả đầu vào | "xe máy tạt đầu ô tô trong lúc trời đổ mưa" |
| Số biến thể sinh ra | 10 |
| Thời gian một lượt sinh | ~2 phút (đồng hồ demo) |
| Map | Town03, Town03_Opt, Town04, Town04_Opt, Town05, Town05_Opt |
| Wall time phiên chạy trên Bridge | 121 giây |
| Kết quả ScenarioRunner | 9 PASS · 1 FAIL (`TC-000220` · Town05_Opt · SoftRainNoon · 1 va chạm) |

Đây là số liệu quan sát từ **một** lượt, không phải benchmark hay tỷ lệ an toàn. Không phải lượt nào cũng sinh đủ 10 ca hợp lệ.

## 4. Đánh giá Agent với model thật

| Cách đánh giá | Trạng thái |
|---|---|
| Bộ ~12 prompt có kết quả mong đợi ("tạt đầu" phải qua, "ngã tư" → `intersection_4way`, "trời có tuyết" phải bị chặn), chạy lại sau mỗi lần sửa prompt/schema (Technical Book, Chương 8.2) | Có quy trình; kết quả từng lần chạy chưa lưu vào repo |
| Đối chiếu XOSC sinh từ snapshot Town03 thật (road, lane, s, chiều đổi làn) và cố ý cho LLM đề xuất số sai để kiểm tra bước repair | Có quy trình; chưa lưu kết quả |
| RAGAS | Không áp dụng: Agent không dùng RAG để sinh kịch bản. RAG chỉ dùng cho tìm kiếm thư viện test case (`docs/13-rag-search-filter.md`) |

## 5. Hiệu năng production

Đo ngày 17/10/2026 12:20 (+07) bằng `curl` từ máy dev, mỗi URL 5 lần:

| URL | HTTP | Trung bình | Lớn nhất |
|---|---|---:|---:|
| https://api.c4-app-065.io.vn/health/ready | 200 | 0.126 s | 0.154 s |
| https://c4-app-065.io.vn | 200 | 0.147 s | 0.169 s |

Độ trễ sinh kịch bản (p50 / p95) có trên Dashboard Tổng quan của từng project; repo chưa lưu số liệu này.

## 6. Phản hồi người dùng

Chưa có dữ liệu. Repo chưa lưu phản hồi có cấu trúc từ người dùng ngoài team. Bộ câu hỏi phỏng vấn kỹ sư ADAS: `docs/meeting-notes/INTERVIEW_KIT.md`.

## 7. Cách chạy lại

```bash
cd backend  && pip install -r requirements.txt pytest-cov && ruff check app tests && pytest -q --cov=app
cd agent    && pip install -r requirements.txt pytest pytest-cov ruff && ruff check . && pytest -q --cov=app
cd bridge   && pip install -e '.[dev]' pytest-cov && ruff check . && pytest -q --cov=scenario_forge_bridge
cd frontend && npm ci && npx tsc --noEmit && npx eslint src && npx next build
```
