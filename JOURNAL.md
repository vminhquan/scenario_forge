# Weekly Journal — Team Scenario Forge (P-065)

> Ghi lại mỗi tuần: học được gì, khó khăn gì, quyết định gì, kế hoạch tiếp.
>
> Tuần theo sprint trong [PROJECT_MANAGEMENT.md](docs/project-management/PROJECT_MANAGEMENT.md). Mỗi mục dựa trên commit trong [WORKLOG.md](WORKLOG.md), biên bản trong `docs/meeting-notes/` và các bài học đã ghi trong Technical Book (`docs/guide/`). Mục tiêu đánh `[x]` khi có commit hoặc tài liệu chứng minh.

---

## Week 1 (S1): 17/09/2026 - 23/09/2026 — Định hướng sản phẩm

### Mục tiêu tuần này
- [x] Nghiên cứu đối thủ và ngách sản phẩm (`docs/research/competitor-landscape.md`, `niche-analysis.md`)
- [x] Nghiên cứu OpenSCENARIO và hướng công nghệ lõi (`docs/research/technical-feasibility.md`)
- [x] Soạn bộ câu hỏi phỏng vấn kỹ sư ADAS (`docs/meeting-notes/INTERVIEW_KIT.md`)
- [x] Product Brief, PRD, proposal và pitch ban đầu (`docs/product/`, `presentation/Scenario_Forge_RAV-03.pptx`)
- [x] Cài hook ghi AI log (commit `452677d`, "completed ailog")

### Đã hoàn thành
- Chốt vấn đề: kỹ sư kiểm thử ADAS dựng từng biến thể corner-case bằng tay, khó giữ dải tham số nhất quán trong ODD.
- Product Brief 1.0 và PRD cập nhật ngày 23/09; định vị cạnh tranh hướng tới giao thông xe máy đô thị Việt Nam.
- AI log: hook Claude Code ghi `.ai-log/`, hook `pre-push` gửi lên máy chủ chấm điểm.

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|----------|-----------|---------|
| Chưa có dữ liệu khách hàng thật để xác nhận nhu cầu | Ghi rõ trong Brief: khách hàng và nhu cầu "sẽ được xác minh qua trao đổi", không coi là quan hệ đã chốt | Scope MVP giữ ở một family: motorcycle cut-in |

### Bài học
- Chọn một tình huống hẹp (xe máy tạt đầu) để chứng minh cả luồng nhập → sinh → duyệt → chạy CARLA, thay vì mở rộng nhiều family sớm.

### Kế hoạch tuần sau
- [x] Chốt scope MVP và phân công
- [x] Chuẩn bị CARLA và ScenarioRunner, lấy catalog map

---

## Week 2 (S2): 24/09/2026 - 27/09/2026 — MVP xuyên suốt

### Mục tiêu tuần này
- [x] Chốt kế hoạch sprint và phân chia hai luồng (biên bản họp 27/09)
- [x] Backend: user, role, auth, kết nối PostgreSQL (commit 26/09)
- [x] Kết nối CARLA và thử framework sinh corner-case (commit "connecting carla", port framework ScenarioForge)
- [x] UI mock tương tác và bảng đối chiếu contract FE/BE

### Đã hoàn thành
- Biên bản 27/09: Luồng A (Tài, Tuân) lo Agent/CARLA, Luồng B (Quân, Minh) lo web và UI/UX.
- Backend FastAPI có auth và role; Frontend, Backend, Agent nối với nhau qua Docker Compose (commit `updated BE FE connect agent scenario, config docker composse`).
- Thử nghiệm RAG và feedback campaign trên prototype cũ.

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|----------|-----------|---------|
| Chưa thống nhất CARLA chạy ở máy khách hay hạ tầng của đội | Đưa vào mục "Điểm cần chốt" của biên bản, chưa coi là quyết định | Tuần 4 giải quyết bằng Bridge (CARLA ở máy người dùng) |
| CARLA 0.9.15 trên Windows crash với `-quality-level=Low` và DX12 | Luôn chạy `-dx11`, chất lượng mặc định (ghi trong `AGENTS.md`) | Mô phỏng ổn định trên máy dev |

### Bài học
- Hai luồng làm song song cần hợp đồng dữ liệu chung (trường bắt buộc, trạng thái review, job/run) trước khi nối.

### Kế hoạch tuần sau
- [x] Hoàn thiện workflow review có phân quyền
- [x] Tích hợp CARLA chạy thật

---

## Week 3 (S3): 28/09/2026 - 04/10/2026 — Hoàn thiện prototype

### Mục tiêu tuần này
- [x] Workflow chạy bất đồng bộ, HITL theo vai trò (commit 28/09)
- [x] Prototype UI của Minh và tài liệu bàn giao MVP (commit 02/10)
- [x] Demo local với CARLA và campaign engine (commit 03/10)

### Đã hoàn thành
- Prototype chạy được một vòng sinh và chạy CARLA trên máy local.
- Sửa AI log: chỉ nhập prompt của người, giữ batch chưa gửi (commit `fix(ai-log)` 02/10).
- Quy ước nhánh cá nhân `Minh-ui-be-handoff` (ghi trong `AGENTS.md`).

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|----------|-----------|---------|
| Prototype cũ (`src/`, `ui-prototype/`) chạy trên máy cục bộ, khó đưa lên production và cho nhiều người dùng | Quyết định dựng lại ứng dụng theo kiến trúc Frontend / Backend / Agent / Bridge | Tuần 4 thay toàn bộ ứng dụng |

### Bài học
- Một bản demo chạy được trên máy dev chưa phải là sản phẩm: cần tách rõ phần web (host chung) và phần CARLA (máy người dùng).

### Kế hoạch tuần sau
- [x] Dựng lại app với Bridge nối CARLA
- [x] Viết lại Technical Book theo Scenario Forge

---

## Week 4 (S4a): 05/10/2026 - 11/10/2026 — Kiến trúc mới và Bridge

### Mục tiêu tuần này
- [x] Bridge nối Backend với CARLA (commit `updated BE FE Bridge connect carla`, 06/10)
- [x] Nối luồng Backend ↔ Agent (07/10)
- [x] Đồng bộ app mới vào P-065 (commit `Sync app from demo_fullstack_build-phase @fd1417f`, 10/10)
- [x] Viết lại các chương kỹ thuật của Technical Book và README (10/10)

### Đã hoàn thành
- Bridge ghép bằng OTP 6 số, đồng bộ mọi map CARLA lên project, chạy ScenarioRunner.
- Agent LangGraph: prompt → ràng buộc → chọn vị trí → đề xuất thao tác → kiểm tra → XOSC.
- Lượt demo 11/10: một mô tả sinh 10 biến thể, phiên chạy 121 giây trên Bridge, 9 PASS · 1 FAIL (`frontend/src/features/landing/content.ts`).

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|----------|-----------|---------|
| Đồng bộ Town04 làm Postgres gói free hết bộ nhớ (INSERT ~10 MB JSONB + 3.4 MB XML) | Tách waypoint và OpenDRIVE sang bảng `carla_map_data`, nén gzip (migration 0010) | Mỗi lần ghi dưới 1 MB |
| gpt-4o-mini chặn prompt ngắn ("tạt đầu") và chọn sai tham số | Mô tả rõ schema, bắt trích nguyên văn khi chặn; thêm bước `repair_plan` bằng tính toán | Bộ ~12 prompt mẫu chạy lại sau mỗi lần sửa (Chương 4, 8) |
| ScenarioRunner không đánh giá kịch bản (không có xe ego, Act dừng sớm) | Đánh dấu `ego_vehicle`, đặt tên `hero`, thêm nhóm "giữ nhịp" | Mọi XOSC có báo cáo PASS/FAIL |

### Bài học
- Việc gì kiểm tra được bằng code thì để code làm; LLM chỉ làm phần ngôn ngữ.

### Kế hoạch tuần sau
- [x] Deploy production
- [x] Máy CARLA mặc định cho người chưa có CARLA

---

## Week 5 (S4b): 12/10/2026 - 18/10/2026 — Production và trải nghiệm khách hàng

### Mục tiêu tuần này
- [x] Simulator Runner qua Bridge (13/10)
- [x] Deploy lên VPS bằng GitHub Actions, bật/tắt OpenAI bằng biến repo (13/10)
- [x] Tìm kiếm RAG và lọc test case (14/10)
- [x] Đăng nhập Google, quên mật khẩu, OTP qua email (15/10)
- [x] Máy CARLA mặc định (shared runtime) và Run Replay (15/10)
- [x] API key OpenAI riêng của người dùng (15/10)
- [x] Multi-agent planner, sửa lỗi ScenarioRunner (15/10)
- [x] Bridge 0.8 → 0.9.3: cài từ wheel do site phục vụ, kiểm tra CARLA bằng client, chuyển shared ↔ pair (15–17/10)

### Đã hoàn thành
- Live: https://c4-app-065.io.vn, API https://api.c4-app-065.io.vn (health check trả 200 ngày 17/10).
- Bridge ghi `trace.json` (vị trí 10 lần/giây, va chạm, TTC / khoảng cách nhỏ nhất) để xem lại run.
- Dashboard Tổng quan: lượt sinh, kịch bản hợp lệ, tỷ lệ Pass, chi phí LLM.

### Khó khăn & Giải pháp
| Khó khăn | Giải pháp | Kết quả |
|----------|-----------|---------|
| Postgres gói free của Render không giữ được dữ liệu lớn và không ổn định | Chuyển production sang Docker Compose trên VPS của team (`deploy.yml`, self-hosted runner) | Volume `p065_postgres_data` giữ nguyên qua các lần deploy |
| Hai Bridge cùng dùng một CARLA xoá world của nhau | Khoá theo `host:port` CARLA, Bridge thứ hai dừng ngay kèm lý do | Không còn lỗi "actor that is already dead" |
| Chi phí OpenAI của hệ thống | Người dùng nhập key và model riêng (mã hoá Fernet); biến `OPENAI_ENABLED` tắt key hệ thống | Chi phí theo người dùng |

### Bài học
- Gói hosting miễn phí đủ để demo nhưng không đủ cho dữ liệu map CARLA; nên chọn hạ tầng theo kích thước dữ liệu thật ngay từ đầu.

### Kế hoạch tuần sau
- [ ] Hoàn thiện slide, video demo và materials pitching (S5: 19/10 – 25/10)
- [x] Bổ sung CI chạy test trên GitHub Actions (`.github/workflows/ci.yml`, 17/10)
- [ ] Đo TTC / khoảng cách nhỏ nhất trong tiêu chí PASS/FAIL, thêm "kết quả mong đợi" cho test case
