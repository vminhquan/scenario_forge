# Quản lý dự án Scenario Forge P-065

Cập nhật 23/09/2026. MVP: nhập mô tả → sinh scenario → review → xuất `.xosc` → chạy CARLA.

## Phân công

| Thành viên | Vai trò | Phụ trách | Giờ/tuần |
|---|---|---|---|
| Võ Minh Quân | Tech Lead · AI | Agent LangGraph, planner, prompt, tool call, chọn model; kiến trúc hệ thống | 20 giờ/tuần |
| Hà Mạnh Tuân | PM · AI | Điều phối sprint; bộ input, eval và proposal | 15 giờ/tuần |
| Võ Đức Tài | DevOps · CARLA | CARLA, catalog/ODD, Docker, CI/CD, deploy VPS | 10–15 giờ/tuần |
| Ninh Quang Minh | PO · BA | Scope, nhu cầu user, tài liệu, thiết kế UI và UAT | 10–15 giờ/tuần |

Phân công cập nhật 17/10/2026. Bảng công việc bên dưới giữ người phụ trách tại thời điểm giao task.

## Sprint

| Sprint | Thời gian | Mục tiêu |
|---|---|---|
| S1 | 17/09/2026–23/09/2026 | Định hướng sản phẩm và chốt phạm vi |
| S2 | 24/09/2026–27/09/2026 | MVP chạy xuyên suốt từ nhập mô tả đến xuất và chạy CARLA |
| S3 | 28/09/2026–04/10/2026 | Hoàn thiện production, UI/UX, tài liệu, AI và CARLA |
| S4 | 05/10/2026–18/10/2026 | Khách hàng trải nghiệm, phản hồi và cải tiến sản phẩm |
| S5 | 19/10/2026–25/10/2026 | Hoàn thiện slide, demo và materials pitching |

## Công việc

Viết lại ngày 17/10/2026 theo lịch sử commit ([WORKLOG.md](../../WORKLOG.md)). Task "Hoàn thành" ghi ngày có commit; task chưa có bằng chứng giữ trạng thái và hạn đã giao.

| Mã | Tên task | Chi tiết | Sprint | Phụ trách | Hỗ trợ | Deadline | Trạng thái | Ghi chú |
|---|---|---|---|---|---|---|---|---|
| H-01 | Nghiên cứu đối thủ | Giải pháp tương tự, ngách sản phẩm, định vị cạnh tranh. | S1 | Minh | Tuân | 21/09/2026 | Hoàn thành | `docs/research/` |
| H-02 | Nghiên cứu công nghệ | OpenSCENARIO, CARLA, ScenarioRunner. | S1 | Tài | Quân | 21/09/2026 | Hoàn thành | `docs/research/technical-feasibility.md` |
| H-03 | Câu hỏi phỏng vấn ADAS | Bộ câu hỏi cho kỹ sư ADAS. | S1 | Minh | Tuân | 21/09/2026 | Hoàn thành | `docs/meeting-notes/INTERVIEW_KIT.md` |
| H-04 | Proposal ban đầu | Đề xuất tổng quan dự án. | S1 | Tuân | Minh | 22/09/2026 | Hoàn thành | `docs/product/proposal/` |
| H-05 | Product Brief, PRD, pitch ban đầu | Chốt vấn đề, người dùng, scope MVP; slide giới thiệu. | S1 | Minh | Tuân | 23/09/2026 | Hoàn thành | `docs/product/`, `presentation/` |
| H-06 | Hook AI log | Ghi prompt AI coding vào `.ai-log/`, `pre-push` gửi máy chủ chấm điểm. | S1 | Minh | Quân | 23/09/2026 | Hoàn thành | Commit 21/09, 23/09 |
| T-01 | Kế hoạch sprint, phân chia hai luồng | Giờ làm, người nhận việc, Luồng A (Agent/CARLA) và Luồng B (web). | S2 | All | All | 27/09/2026 | Hoàn thành | Biên bản 27/09 |
| T-02 | Cài CARLA và ScenarioRunner | CARLA 0.9.15 `-dx11`, ScenarioRunner tương thích, chạy được `.xosc` mẫu. | S2 | Tài | Quân | 26/09/2026 | Hoàn thành | Commit "connecting carla" 26/09 |
| T-03 | Backend nền | FastAPI, user, role, auth, PostgreSQL, entity. | S2 | Quân | — | 26/09/2026 | Hoàn thành | Commit 26/09 |
| T-04 | Nối FE – BE – Agent, Docker Compose | Frontend, Backend, Agent chạy cùng Compose. | S2 | Quân | Tài | 27/09/2026 | Hoàn thành | Commit 27/09 |
| T-05 | UI mock và contract FE/BE | Mock tương tác, bảng đối chiếu contract. | S2 | Minh | Quân | 26/09/2026 | Hoàn thành | Commit 26/09 |
| T-06 | Prototype campaign và RAG | Feedback campaign, RAG, workflow HITL trên prototype cũ. | S2–S3 | Tuân | Tài | 03/10/2026 | Hoàn thành | Thay bằng kiến trúc mới ở T-09 |
| T-07 | Prototype UI và tài liệu bàn giao | UI prototype, handoff MVP. | S3 | Minh | — | 02/10/2026 | Hoàn thành | Commit 02/10 |
| T-08 | Bridge nối CARLA | CLI ghép project bằng OTP 6 số, đồng bộ catalog mọi map, chạy ScenarioRunner, gửi kết quả. | S4 | Quân | Tài | 13/10/2026 | Hoàn thành | `bridge/`, docs/21 |
| T-09 | Kiến trúc mới cho P-065 | Đồng bộ app FE / BE / Agent / Bridge vào repo. | S4 | Quân | — | 10/10/2026 | Hoàn thành | Commit `Sync app from demo_fullstack_build-phase` |
| T-10 | Agent LLM sinh kịch bản | LangGraph: hiểu prompt → ràng buộc → chọn vị trí trên lane graph → đề xuất thao tác → kiểm tra → XOSC. | S4 | Quân | Tài | 07/10/2026 | Hoàn thành | `agent/`, docs/19 |
| T-11 | Technical Book và README | Viết lại các chương kỹ thuật theo Scenario Forge. | S4 | Quân | Minh | 10/10/2026 | Hoàn thành | `docs/guide/` |
| T-12 | Simulator Runner qua Bridge | Gửi test suite xuống Bridge, nhận PASS / FAIL / ERROR, va chạm. | S4 | Quân | Tài | 13/10/2026 | Hoàn thành | Commit 13/10 |
| T-13 | Deploy VPS | GitHub Actions self-hosted runner, Postgres trên VPS, bật/tắt OpenAI bằng biến repo. | S4 | Tài | Quân | 13/10/2026 | Hoàn thành | `deploy.yml`, `openai-switch.yml`, docs/17 |
| T-14 | Tìm kiếm và lọc test case | RAG với pgvector, lọc theo map, tác nhân, môi trường, mức nguy hiểm. | S4 | Quân | — | 14/10/2026 | Hoàn thành | docs/13 |
| T-15 | Xác thực mở rộng | Đăng nhập Google, quên mật khẩu, OTP qua email. | S4 | Quân | — | 15/10/2026 | Hoàn thành | docs/06 |
| T-16 | Máy CARLA mặc định và Run Replay | Chế độ SHARED / OWN, hàng đợi chung, trace xem lại run. | S4 | Quân | Tài | 15/10/2026 | Hoàn thành | docs/22 |
| T-17 | API key OpenAI của người dùng | Key và model riêng, mã hoá Fernet. | S4 | Quân | — | 15/10/2026 | Hoàn thành | docs/23 |
| T-18 | Multi-agent planner, sửa lỗi sinh | Planner viết case plan; sửa lỗi gia tốc, LangGraph, ScenarioRunner. | S4 | Quân | Tài | 15/10/2026 | Hoàn thành | Commit 15/10 |
| T-19 | UI/UX app và landing page | Builder, preview, kết quả, landing. | S4 | Quân | Minh | 15/10/2026 | Hoàn thành | Commit 15/10 |
| T-20 | Phát hành Bridge 0.8 → 0.9.3 | Cài từ wheel do site phục vụ, kiểm tra CARLA bằng client, chuyển shared ↔ pair. | S4 | Quân | Tài | 17/10/2026 | Hoàn thành | Commit 15–17/10 |
| T-21 | CI | Lint, test, build mọi thành phần trên GitHub Actions. | S4 | Tài | Quân | 17/10/2026 | Đang làm | `ci.yml` chưa lên `main` |
| T-22 | Tài liệu và deliverables | Dọn `docs/`, architecture diagram, Journal, Worklog, Evaluation Evidence. | S4 | Quân | Minh | 18/10/2026 | Đang làm | Chưa commit |
| T-23 | Bộ input và cách chấm | Input hợp lệ / lỗi, kết quả mong đợi cho Agent. | S4 | Tuân | Quân | 18/10/2026 | Chưa làm | Hiện có ~12 prompt chạy tay, chưa lưu kết quả |
| T-24 | Đo chất lượng LLM và chi phí | Model, token, thời gian, chi phí; DeepEval cho mức nguy hiểm. | S4 | Tuân | Quân | 18/10/2026 | Chưa làm | DeepEval không thay kiểm tra CARLA |
| T-25 | Xác minh nhu cầu người dùng | Trao đổi với kỹ sư về traffic, cách tạo test, thời gian viết tay. | S4 | Minh | Tuân | 18/10/2026 | Chưa làm | Chưa có phản hồi lưu trong repo |
| T-26 | Pitch, video demo | Slide theo scope mới, video 3–5 phút với hình sản phẩm và kết quả chạy thật. | S5 | Minh | Tuân | 23/10/2026 | Chưa làm | Bản `.pptx` hiện có là bản trước 22/09 |
| T-27 | Tổng kết và nộp bài | Tổng hợp sản phẩm, đánh giá, worklog, link nộp. | S5 | Tuân | Minh | 25/10/2026 | Chưa làm | Đối chiếu lịch chính thức |
