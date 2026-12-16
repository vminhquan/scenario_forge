<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/public/landing/logo-symbol-white.svg" />
  <img src="frontend/public/landing/logo-lockup.svg" alt="Scenario Forge" height="64" />
</picture>

### Mô tả một câu tiếng Việt. Nhận một bộ test case xe tự lái chạy được trên CARLA.

![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C?logo=langchain&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![CARLA](https://img.shields.io/badge/CARLA-0.9.15%20%7C%200.9.16-E2231A)
![OpenSCENARIO](https://img.shields.io/badge/OpenSCENARIO-1.0-6E40C9)
![License](https://img.shields.io/badge/license-MIT-green)

**🌐 Live:** [c4-app-065.io.vn](https://c4-app-065.io.vn) · **API docs:** [api.c4-app-065.io.vn/docs](https://api.c4-app-065.io.vn/docs)

[Vấn đề](#-vấn-đề-của-khách-hàng) · [Use case](#-use-case) · [Quy trình](#-quy-trình-6-bước) · [Kiến trúc](#-kiến-trúc) · [Chạy local](#-chạy-trên-máy-local) · [Deliverables](#-deliverables) · [Tài liệu](#-tài-liệu)

<img src="docs/readme-media/carla-cut-in-rain.jpg" alt="Xe máy tạt đầu ô tô ego ở ngã tư trời mưa trên CARLA" width="100%" />
<br/><sub>Xe máy tạt đầu xe ego ở ngã tư trời mưa: một test case Scenario Forge sinh ra và chạy trên CARLA</sub>

</div>

---

## 🎯 Vấn đề của khách hàng

Nhóm kiểm thử mô phỏng ADAS / xe tự lái cần **rất nhiều corner-case**: cùng một tình huống thay đổi theo map, làn đường, tác nhân, thời tiết, tốc độ, vị trí và quỹ đạo. Làm tay thì:

| Nỗi đau | Hậu quả |
|---|---|
| 🐢 Dựng từng `.xosc` bằng tay | Mỗi biến thể tốn công; số case tăng là công tăng theo |
| 🗺️ Toạ độ "đoán" trên map | Case đặt xe vào lề, dải phân cách, làn không cho đổi → chạy không được |
| 🎲 Dải tham số không nhất quán | Case vượt ra ngoài ODD cần khảo sát, trùng lặp, khó đo độ phủ |
| 🔍 Không ai duyệt, không có phiên bản | Không biết case nào đã được chấp nhận, kết quả chạy gắn với bản nào |
| 🖥️ CARLA nằm trên máy riêng của nhóm | Khó nối với công cụ web mà không mở cổng mạng |
| 🏍️ Công cụ quốc tế ít hướng tới giao thông xe máy | Tình huống đặc thù Việt Nam (xe máy tạt đầu, chen làn) phải tự dựng |

**Scenario Forge gom toàn bộ chuỗi này vào một quy trình:** mô tả → sinh trên đường thật → kiểm tra → duyệt → chạy CARLA → kết quả có truy vết.

<div align="center">
<img src="docs/product/ui/workflow.png" alt="Quy trình nghiệp vụ" width="90%" />
</div>

---

## 🚀 Use case

### UC1 · Sinh bộ biến thể corner-case từ mô tả tiếng Việt

> *Kỹ sư gõ một câu, chọn map và xe ego; Agent tự chọn tác nhân, thời tiết, mức nguy hiểm còn để trống.*

- Một mô tả → **10 biến thể** trải trên nhiều map và preset thời tiết.
- Chọn nhiều map cùng lúc, áp cấu hình cho tất cả bằng một nút.
- Danh mục xe, tác nhân, môi trường lấy **từ chính CARLA của khách hàng** (không phải danh sách cứng).
- Gợi ý sẵn: *xe tải phanh gấp trên cao tốc*, *người đi bộ băng ngang ban đêm*, *xe máy tạt đầu ở ngã tư*; chọn số test case mỗi phiên.

<div align="center">
<img src="docs/readme-media/test-case-builder.jpg" alt="Test Case Builder" width="90%" />
</div>

### UC2 · Kịch bản đặt trên làn đường có thật, không phải toạ độ đoán

> *Mọi vị trí xuất phát và quỹ đạo được chọn từ waypoint của map, rồi kiểm tra hình học, vật lý và schema trước khi xuất.*

- Agent LangGraph: **prompt → ràng buộc → chọn vị trí → đề xuất thao tác → kiểm tra → XOSC**.
- File `.xosc` được kiểm tra bằng XSD OpenSCENARIO 1.0.
- Ngay khi sinh, kịch bản được **chạy thử trên CARLA với ego vô tri** (giữ làn, giữ tốc độ): replay quỹ đạo, thời điểm va chạm, TTC nhỏ nhất, khoảng cách nhỏ nhất, biểu đồ tốc độ ego.
- Bảng thực thể (mẫu xe, tốc độ đầu), sự kiện kích hoạt (`LaneChangeAction`, `SpeedAction`…), lý do mức nguy hiểm, nội dung `.xosc` và nút tải tệp.

<div align="center">
<img src="docs/readme-media/test-case-replay.jpg" alt="Chi tiết test case: replay mô phỏng, thực thể, sự kiện, lịch sử duyệt và chạy" width="70%" />
</div>

### UC3 · Duyệt có kiểm soát và thư viện có phiên bản

> *Creator gửi duyệt, Reviewer chấp nhận hoặc từ chối từng case trước khi đưa vào test suite.*

- Tab **Chờ duyệt / Đã duyệt / Không phê duyệt / Đã loại bỏ**, duyệt hàng loạt.
- Version đã gửi duyệt là bất biến; case đã đưa vào chạy mô phỏng bị **khoá chỉnh sửa**. Test suite và kết quả chạy luôn gắn đúng `test_case_version_id`.
- Phân quyền theo vai trò, nhật ký hoạt động, tìm kiếm test case (RAG khi bật embedding, từ khoá khi tắt).

<div align="center">
<img src="docs/readme-media/generated-cases.jpg" alt="Phiên sinh 10 kịch bản đã duyệt trên 10 map" width="85%" />
</div>

### UC4 · Chạy trên CARLA của chính khách hàng, không mở cổng mạng

> *Cài Bridge bằng một lệnh, ghép với project bằng mã 6 số. Bridge chủ động kết nối ra ngoài qua WebSocket.*

- Ubuntu và Windows; CARLA **0.9.15** và **0.9.16** trên cùng máy, Bridge tự chọn theo bản đang chạy.
- **Đồng bộ dữ liệu CARLA**: đọc mọi map, spawn point, waypoint, blueprint, thời tiết → Agent sinh đúng trên map đó.
- Chưa có CARLA? Dùng **máy CARLA mặc định** (chế độ `SHARED`) do hệ thống vận hành.

<div align="center">
<img src="docs/readme-media/startup-shared-carla.jpg" alt="Start up: máy CARLA mặc định và CARLA của bạn" width="85%" />
</div>

### UC5 · Kết quả PASS/FAIL có thể điều tra

> *Simulator Runner gửi cả test suite xuống Bridge; ScenarioRunner chạy từng case và trả kết quả về web.*

- Mỗi case: **Pass / Fail / Error**, số va chạm, TTC, thời lượng, map, môi trường.
- Bridge ghi `trace.json` (vị trí mọi tác nhân 10 lần/giây) để **xem lại run**.
- Lỗi hạ tầng (CARLA tắt, hết giờ, lệch hash XOSC) tách riêng với lỗi kịch bản.

<div align="center">
<img src="frontend/public/landing/media/results-video.jpg" alt="Kết quả từng test case" width="85%" />
</div>

### UC6 · Theo dõi vận hành, chất lượng và chi phí

> *Trang Tổng quan cho quản lý thấy một project đang sinh bao nhiêu, hợp lệ bao nhiêu, chạy ra sao và tốn bao nhiêu.*

- Lượt sinh, kịch bản hợp lệ, ca đã chạy mô phỏng, tỷ lệ Pass theo 7 / 30 / 90 ngày.
- Biểu đồ sinh kịch bản và kết quả mô phỏng (Pass / Fail / Error) theo ngày.
- Tỷ lệ phê duyệt, **chi phí LLM** và chi phí trên mỗi kịch bản hợp lệ.

<div align="center">
<img src="docs/readme-media/dashboard.jpg" alt="Tổng quan vận hành" width="90%" />
</div>

### UC7 · Tự kiểm soát chi phí LLM

- Mỗi người dùng lưu **API key và model OpenAI riêng** (mã hoá Fernet, không bao giờ trả về client). Xem [docs/23-user-llm-key.md](docs/23-user-llm-key.md).

---

## 📊 Một lượt demo (11/10/2026)

| 10 biến thể | ~2 phút | 6 lựa chọn map | 121 giây | 9 PASS · 1 FAIL |
|:---:|:---:|:---:|:---:|:---:|
| từ một mô tả | mỗi lượt sinh | Town03/04/05 + `_Opt` | wall time phiên chạy | `TC-000220` · Town05_Opt · 1 va chạm |

> Số liệu quan sát từ **một** lượt demo, không phải benchmark, tỷ lệ an toàn hay độ chính xác production; không phải lúc nào cũng sinh đủ 10 ca hợp lệ. Các con số hiệu quả trên landing page (giảm 97% thời gian chuẩn bị, tiết kiệm ~$11.200/năm ở quy mô 1.000 ca/tháng) là **mô hình ước tính**, xem giả định tại `frontend/public/landing/hieu-qua-va-gia-dinh.html`.

<details>
<summary><b>Định vị so với công cụ hiện có</b> (mục tiêu cần kiểm chứng, không phải năng lực đã đo)</summary>
<br/>
<div align="center">
<img src="docs/product/research/Scenario_Forge_RAV03_Positioning_Chart_v0.1_VI.png" alt="Bản đồ định vị cạnh tranh" width="80%" />
</div>
</details>

---

## 🔁 Quy trình 6 bước

| | Bước | Việc hệ thống làm |
|:---:|---|---|
| 01 | **Mô tả** | Tình huống bằng tiếng Việt |
| 02 | **Chọn vị trí** | Làn đường thật trên map CARLA đã đồng bộ |
| 03 | **Kiểm tra** | Hình học, vật lý, schema |
| 04 | **OpenSCENARIO** | Xuất file `.xosc` |
| 05 | **Duyệt** | Reviewer phê duyệt từng case |
| 06 | **Chạy & kết quả** | ScenarioRunner → PASS / FAIL, va chạm, trace |

---

## 🏗️ Kiến trúc

| Thư mục | Thành phần | Công nghệ |
|---|---|---|
| `frontend/` | Giao diện: Start up, Test Case Builder, duyệt, test suite, kết quả chạy | Next.js 16, TypeScript |
| `backend/` | API trung tâm: dữ liệu, phân quyền, snapshot CARLA, điều phối Agent và phiên chạy | FastAPI, SQLAlchemy async, Alembic, PostgreSQL 17 + pgvector |
| `agent/` | Sinh kịch bản: prompt → ràng buộc → chọn vị trí → đề xuất thao tác → kiểm tra → XOSC | LangGraph, OpenAI (`gpt-4o-mini`) |
| `bridge/` | CLI cài trên máy có CARLA: đồng bộ dữ liệu map, chạy ScenarioRunner, gửi kết quả | Python, CARLA 0.9.15 / 0.9.16 |

```mermaid
flowchart LR
    U([Trình duyệt]) --> F[frontend<br/>Next.js]
    F --> B[backend<br/>FastAPI]
    B <--> A[agent<br/>LangGraph]
    B --- P[(PostgreSQL<br/>+ pgvector)]
    BR[bridge<br/>máy người dùng] -- "WebSocket + HTTP<br/>(Bridge chủ động kết nối)" --> B
    BR --> C[CARLA +<br/>ScenarioRunner]
```

Frontend, Backend, Agent và Postgres chạy bằng Docker Compose. Bridge không chạy trong Compose; xem [bridge/README.md](bridge/README.md). Sơ đồ đầy đủ, dịch vụ ngoài (OpenAI, Google Sign-In, Resend) và lý do thiết kế: [docs/architecture_diagram.md](docs/architecture_diagram.md).

### Cấu trúc thư mục

```text
P-065/
├── frontend/            Next.js 16: src/app (route), src/features (màn hình), public/bridge (script cài Bridge)
├── backend/             FastAPI
│   ├── app/modules/     identity, project, testcase, testsuite, execution, bridge, runtime, builder,
│   │                    generation, catalog, search, audit, dashboard, llm, storage, odd, report
│   ├── app/shared/      config, model SQLAlchemy, policy RBAC
│   ├── migrations/      Alembic 0001–0017
│   └── tests/
├── agent/               LangGraph: app/graph.py, app/llm (planner, client, tool), app/scenario (lane graph, check, XOSC)
├── bridge/              CLI scenario-forge-bridge: ghép OTP, sync catalog, chạy ScenarioRunner, trace
├── docs/                tài liệu thiết kế 00–23, architecture_diagram.md, guide/ (Technical Book)
├── eval/results/        bằng chứng đánh giá (report.md)
├── presentation/        pitch deck
├── .github/workflows/   ci.yml (lint + test + build), deploy.yml (VPS), openai-switch.yml
├── docker-compose.yml   image production · docker-compose.override.yml: chế độ dev
├── JOURNAL.md · WORKLOG.md
└── CLAUDE.md            quy ước cho AI agent
```

---

## 💻 Chạy trên máy local

### 1. Cấu hình

```bash
cp .env.example .env
```

Trong `.env`:

- thay các giá trị `change-me…` / `replace-with…` của `DB_PASSWORD`, `JWT_SECRET`, `WORKER_SERVICE_TOKEN`, `INITIAL_ADMIN_PASSWORD`;
- đặt `OPENAI_API_KEY` (Agent cần để đọc prompt và đề xuất thao tác);
- đặt một giá trị bất kỳ cho `AGENT_API_KEY` (Backend và Agent dùng chung);
- giữ `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1` khi chạy tất cả trên máy local.

File `.env` đã được gitignore, không commit. Danh sách biến (mẫu đầy đủ trong [`.env.example`](.env.example)):

| Nhóm | Biến |
|---|---|
| Ứng dụng | `APP_ENV`, `API_PREFIX`, `CORS_ORIGINS` |
| Xác thực | `JWT_SECRET`, `JWT_ACCESS_TTL_MINUTES`, `JWT_REFRESH_TTL_DAYS`, `GOOGLE_CLIENT_ID` |
| Service nội bộ | `AGENT_API_KEY`, `WORKER_SERVICE_TOKEN`, `BRIDGE_AGENT_SECRET`, `AGENT_BRIDGE_WS_URL` |
| Database | `COMPOSE_PROFILES`, `DB_PASSWORD`, `POSTGRES_HOST_PORT` (hoặc `DATABASE_URL` cho DB ngoài) |
| LLM và tìm kiếm | `OPENAI_API_KEY`, `AGENT2_MODEL_NAME`, `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_DIM`, `EMBEDDING_REQUEST_TIMEOUT_SECONDS`, `RAG_DATA_SOURCE`, `LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK` |
| Email | `RESEND_API_KEY`, `MAIL_FROM` |
| Frontend | `NEXT_PUBLIC_API_BASE_URL` (đóng vào image lúc build) |
| Seed lần đầu | `INITIAL_ADMIN_*`, `INITIAL_PROJECT_*` |
| AI log | `AI_LOG_SERVER`, `AI_LOG_API_KEY`, `AI_LOG_DIR` |

### 2. Khởi động

```bash
docker compose up --build
```

Thứ tự khởi động:

```text
postgres ──► migrate (alembic upgrade head) ──► backend :8000 ──► frontend :3000
                                                   ▲
                                       agent :8100 (Bridge kết nối WebSocket vào đây)
```

Lần đầu, tạo tài khoản admin và project mặc định theo `INITIAL_ADMIN_*` và `INITIAL_PROJECT_*` trong `.env`:

```bash
docker compose exec backend python -m app.seed
```

`docker compose up` tự nạp `docker-compose.override.yml` (chế độ dev): code được mount vào container, frontend chạy `next dev`, backend và agent chạy `uvicorn --reload`.

| Khi thay đổi | Lệnh |
|---|---|
| Code frontend / backend / agent | Không cần làm gì, tự reload |
| Migration mới | `docker compose run --rm migrate` |
| `backend/requirements.txt` hoặc `agent/requirements.txt` | `docker compose up -d --build backend migrate agent` |
| `frontend/package.json` | `docker compose up -d --build -V frontend` |
| Chạy đúng image production (bỏ override) | `docker compose -f docker-compose.yml up --build` |

### 3. Nối CARLA qua Bridge

Trên máy có CARLA (Ubuntu hoặc Windows):

1. Mở trang **Start up** của project, chạy lệnh cài Bridge hiển thị ở đó.
2. Ghép với project bằng mã 6 số: `scenario-forge-bridge pair <mã>`.
3. `scenario-forge-bridge setup-runner` để chọn Python và ScenarioRunner đi kèm CARLA, rồi `scenario-forge-bridge run`.
4. Mở CARLA, bấm **Đồng bộ dữ liệu CARLA** trên trang Start up.

### 4. Sinh và chạy test case

1. Vào **Test Case Builder**, nhập mô tả, chọn map và xe ego (bắt buộc).
2. Hệ thống sinh 10 biến thể; duyệt các test case muốn giữ.
3. Đưa test case vào test suite, tạo phiên chạy; Bridge chạy ScenarioRunner và gửi kết quả về.

> [!TIP]
> Chọn map có vị trí tạt đầu (Town03, Town04, Town05, Town10HD). Town01 và Town02 không có cặp làn nào cho phép đổi làn nên không sinh được tình huống này.

### Địa chỉ local

| Service | URL | Ghi chú |
|---|---|---|
| Frontend | http://localhost:3000 | Giao diện |
| Backend OpenAPI | http://localhost:8000/docs | Tài liệu API |
| Backend health | http://localhost:8000/health/ready | Health check của Compose |
| Agent health | http://localhost:8100/health | Bridge kết nối `ws://<host>:8100/v1/bridge/ws` |

Postgres (profile `local-db`) mở ra ngoài theo `POSTGRES_HOST_PORT` (mặc định `5432`).

Dữ liệu nằm trong volume `postgres_data`. `docker compose down` dừng mà vẫn giữ dữ liệu; đừng xoá volume nếu cần giữ.

---

## 🧪 Kiểm thử

```bash
cd backend  && pytest -q && ruff check app tests
cd agent    && pytest -q
cd bridge   && pytest -q
cd frontend && npx tsc --noEmit && npx eslint src && npx next build
```

Test không cần CARLA, OpenAI hay Postgres thật: CARLA, OpenAI và các lời gọi tới Backend đều có bản giả. XOSC sinh ra được kiểm tra bằng XSD OpenSCENARIO 1.0 (cần `xmllint`). GitHub Actions [`ci.yml`](.github/workflows/ci.yml) chạy đúng các bước này cho mỗi push vào `main` và mỗi PR.

| Thành phần | Test (17/10/2026) | Coverage |
|---|---:|---:|
| Backend | 122 passed | 48% |
| Agent | 83 passed | 93% |
| Bridge | 85 passed | 73% |
| Frontend | `tsc`, `eslint`, `next build` thành công | — |

Chi tiết, map test → tính năng, kết quả chạy CARLA và hiệu năng production: [eval/results/report.md](eval/results/report.md).

---

## ☁️ Triển khai

Production chạy Docker Compose trên VPS của team. Push vào `main` → GitHub Actions [`deploy.yml`](.github/workflows/deploy.yml) chạy trên self-hosted runner: ghi `.env` từ secret `ENV_FILE`, `docker compose -f docker-compose.yml up -d --build`, rồi health check Backend, Agent, Frontend. Bật/tắt key OpenAI hệ thống bằng [`openai-switch.yml`](.github/workflows/openai-switch.yml). Hướng dẫn: [docs/17-deploy-vps.md](docs/17-deploy-vps.md).

---

## 📦 Deliverables

| # | Deliverable | Ở đâu |
|---|---|---|
| 1 | Source code | Repo này: `frontend/`, `backend/`, `agent/`, `bridge/` |
| 2 | README | File này |
| 3 | Architecture diagram | [docs/architecture_diagram.md](docs/architecture_diagram.md) |
| 4 | AI logs | Agent ghi từng lượt LLM, tool call, kiểm tra và lưu theo session id ([`agent/app/logs.py`](agent/app/logs.py); xem bằng `docker compose logs -f agent`). Prompt dùng AI coding tool: hook ghi vào `.ai-log/`, `pre-push` gửi lên máy chủ chấm điểm ([AI_LOG_SETUP](docs/project-management/AI_LOG_SETUP.md)) |
| 5 | Live URL | https://c4-app-065.io.vn · API https://api.c4-app-065.io.vn/docs |
| 6 | Video demo | Chưa có link |
| 7 | Pitch deck | [presentation/Scenario_Forge_RAV-03.pptx](presentation/Scenario_Forge_RAV-03.pptx) |
| 8 | Journal | [JOURNAL.md](JOURNAL.md) |
| 9 | Worklog | [WORKLOG.md](WORKLOG.md) |
| 10 | Evaluation evidence | [eval/results/report.md](eval/results/report.md) |

---

## 📚 Tài liệu

- [Technical Book](docs/guide/) — kiến trúc ([chương 3](docs/guide/chapter-03.md)), agent LangGraph ([chương 4](docs/guide/chapter-04.md)), backend, frontend, triển khai, kiểm thử.
- [Product Brief](docs/product/PRODUCT_BRIEF.md) · [PRD](docs/product/PRD.md) · [User Guide](docs/product/USER_GUIDE.md).
- [agent/docs/](agent/docs/) — nhật ký thiết kế agent theo từng bước.
- [bridge/README.md](bridge/README.md) — cài đặt và lệnh của Bridge.
- [docs/21-simulator-runner-bridge.md](docs/21-simulator-runner-bridge.md) · [docs/22-shared-runtime.md](docs/22-shared-runtime.md) — hợp đồng chạy test và máy CARLA mặc định.
- [docs/](docs/README.md) — mục lục tài liệu thiết kế, vận hành và sản phẩm.

---

## 🤝 Quy trình đóng góp

- Làm trên nhánh cá nhân, mở PR vào `main` theo [mẫu PR](.github/PULL_REQUEST_TEMPLATE.md); thay đổi trong `docs/guide/**` cần book-maintainers duyệt.
- Repo ghi lại prompt AI: hook của Claude Code ghi vào `.ai-log/`, hook `pre-push` gửi log lên máy chủ chấm điểm (cấu hình `AI_LOG_*` trong `.env`). Công cụ không có hook thì ghi tay bằng `python scripts/sync_ai_log.py` (xem `python scripts/sync_ai_log.py status`).
- Quy ước cho AI agent làm việc trong repo: [CLAUDE.md](CLAUDE.md).

---

## 👥 Đội ngũ

<table align="center">
  <tr>
    <td align="center"><img src="frontend/public/landing/team/quan.webp" width="110" alt="Võ Minh Quân" /><br/><b>Võ Minh Quân</b><br/><sub>Tech Lead · AI</sub></td>
    <td align="center"><img src="frontend/public/landing/team/tuan.webp" width="110" alt="Hà Mạnh Tuân" /><br/><b>Hà Mạnh Tuân</b><br/><sub>Project Manager · AI</sub></td>
    <td align="center"><img src="frontend/public/landing/team/tai.webp" width="110" alt="Võ Đức Tài" /><br/><b>Võ Đức Tài</b><br/><sub>DevOps · CARLA</sub></td>
    <td align="center"><img src="frontend/public/landing/team/minh-right.webp" width="110" alt="Ninh Quang Minh" /><br/><b>Ninh Quang Minh</b><br/><sub>PO · BA</sub></td>
  </tr>
</table>

<div align="center">
<sub>MIT License · © 2026 AI20K Build Phase</sub>
</div>
