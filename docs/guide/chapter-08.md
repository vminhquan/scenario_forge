---
title: "Kiểm thử và Đánh giá"
weight: 8
---

# Chương 8: Kiểm thử và Đánh giá

Scenario Forge có ba lớp kiểm tra: test tự động cho từng thành phần, đánh giá trên dữ liệu và model thật, và kết quả chạy kịch bản trên CARLA. Chương này mô tả cả ba, cùng cách hệ thống quyết định một test case là PASS hay FAIL.

---

## 8.1 Test tự động

| Thành phần | Công cụ | Số test pytest thu được (2026-10-17, đều pass) | Kiểm tra gì |
|---|---|---|---|
| Backend | pytest | 122 | phân quyền, Bridge (OTP, token, verdict), contract catalog, hash chống trùng, Builder session, chế độ SHARED/OWN, key OpenAI cá nhân, mã email, tìm kiếm |
| Agent | pytest | 83 | lane graph, mô phỏng và tự chỉnh số, planner, vòng LangGraph, tool, kiểm CARLA qua Bridge, client OpenAI, XOSC hợp lệ với XSD |
| Bridge | pytest | 85 | tìm vị trí tạt đầu, đọc catalog, chuẩn hoá XOSC cho ScenarioRunner, ADS, trace, upload, kênh WebSocket tới Backend và Agent |
| Frontend | `tsc`, ESLint, `next build` | — | kiểu, lint, build được |

GitHub Actions `ci.yml` chạy các bước này (cùng `ruff check`) cho mỗi push vào `main` và mỗi PR. Kết quả, coverage và map test → tính năng: [eval/results/report.md](../../eval/results/report.md).

Chạy:

```bash
cd backend && pytest -q && ruff check app tests
cd agent   && pytest -q
cd bridge  && pytest -q
cd frontend && npx tsc --noEmit && npx eslint src && npx next build
```

### Thay thế thành phần ngoài bằng bản giả

Không test nào cần CARLA, OpenAI hay Postgres thật:

- **CARLA:** `bridge/tests/fake_carla/` là một gói `carla` giả với map, waypoint, đèn, biển báo, actor tối giản. Test của Bridge chạy code đọc CARLA thật trên gói giả này.
- **OpenAI:** `FakeCompletions` (`agent/tests/test_llm.py`) giả SDK để kiểm tra client và cách ánh xạ lỗi thành mã.
- **LLM trong graph:** `ScriptedLLM` (`agent/tests/test_service.py`, dùng chung cho test graph, planner, Bridge) trả chuỗi tool call soạn sẵn, cùng giao diện `chat` với client thật, nên chạy được toàn bộ graph mà không gọi mạng, kể cả lượt cuối bị buộc nộp.
- **Backend (khi Agent lưu kịch bản):** `httpx.MockTransport` giả lập endpoint nội bộ, kiểm tra cả đường dẫn, tham số và header xác thực.
- **Bridge (khi Agent kiểm CARLA):** `FakeBridges` trả kết quả va chạm / không va chạm / lỗi soạn sẵn. `agent/tests/world.py` dựng snapshot CARLA tổng hợp.
- **Các hàm có truy cập DB** được tách thành phần tính toán thuần (ví dụ tính hash, lọc vị trí) để test không cần DB; phần còn lại được thử trên stack Docker.

### Kiểm tra XOSC bằng XSD

Test của Agent chạy `xmllint --schema agent/knowledge/schemas/OpenSCENARIO_1_0.xsd` trên file sinh ra; máy không có `xmllint` thì test này bị bỏ qua. Mọi thay đổi ở bước xuất XML (thêm tiêu chí đánh giá, thêm sự kiện giữ thời lượng) đều phải qua kiểm tra này.

---

## 8.2 Đánh giá trên dữ liệu và model thật

Test tự động không bắt được mọi lỗi. Các lỗi quan trọng nhất của dự án được phát hiện bằng cách đánh giá trên dữ liệu thật:

- **Snapshot xuất từ DB (CSV):** kiểm tra từng map có những gì (số vị trí tạt đầu, tag, giới hạn tốc độ, giao lộ). Cách này phát hiện mỗi lần đồng bộ lại tạo snapshot trùng (do ID actor đổi), Town01/Town02 không có vị trí tạt đầu, và vốn từ tag của Agent không khớp với dữ liệu Bridge.
- **Bộ prompt mẫu với gpt-4o-mini thật:** các prompt có kết quả mong đợi rõ ràng: "tạt đầu" phải qua, "ngã tư" phải ra loại đường `intersection_4way_approach`, "trời có tuyết" và "người đi bộ…" phải bị chặn. Mỗi lần sửa prompt hay schema đều chạy lại bộ này.
- **XOSC sinh từ snapshot thật:** đối chiếu road, lane, s và chiều đổi làn với vị trí đã chọn, xem số đo mô phỏng và các bước tự chỉnh số (`tuning`) trong log của Agent.
- **Kiểm trên CARLA ngay khi sinh:** với `AGENT2_CARLA_VALIDATION` bật, mỗi kịch bản giữ lại đã được chạy trên CARLA với ego không phản ứng và phải va chạm (Chương 4); trace của lần chạy này là bản xem trước của test case.

---

## 8.3 Chạy trên CARLA bằng ScenarioRunner

Bridge chạy `scenario_runner.py --openscenario <file> --json` rồi đọc báo cáo JSON. Các chi tiết của ScenarioRunner dưới đây đã khiến kịch bản không được đánh giá, nên Agent và Bridge đều xử lý:

| Chi tiết của ScenarioRunner | Hệ quả nếu bỏ qua | Cách xử lý |
|---|---|---|
| Chỉ xe có `Property type="ego_vehicle"` mới là xe ego; tiêu chí đánh giá chỉ tạo cho xe ego | "Nothing to analyze, this scenario has no criteria", không có báo cáo | Agent đánh dấu xe ego; Bridge tự đánh dấu cho file cũ |
| Tên actor trong CARLA (`role_name`) lấy theo tên `ScenarioObject` | Camera theo dõi (tìm `hero`) không thấy xe | Đặt tên xe ego là `hero` |
| Act kết thúc ngay khi mọi ManeuverGroup chạy xong, không chờ StopTrigger | Kịch bản dừng ngay khi xe máy đổi làn xong (0.6–4.8 s) | Agent thêm nhóm "giữ nhịp" có sự kiện bắt đầu ở cuối kịch bản (`duration_s`, 5–30 s) |
| StopTrigger cấp Storyboard bị bỏ qua (trừ điều kiện `criteria_*`); route trong Init giữ kịch bản RUNNING; `RelativeTargetLane value="0"` gây chia cho 0 | Kịch bản chạy tới timeout hoặc lỗi | Bridge thêm StopTrigger theo thời gian cho Act, chuyển route thành event của Act, đổi `0` thành ±1 |
| `--agent` không dùng được cùng `--openscenario` | Không gắn được ADS | Bridge gắn ADS cho ego bằng `AssignControllerAction` trong Init |

### PASS / FAIL được quyết định thế nào

- XOSC khai báo các tiêu chí `criteria_CollisionTest`, `KeepLaneTest`, `RunningRedLightTest`, `RunningStopTest`, `OnSidewalkTest`, `WrongLaneTest` cho xe ego.
- `CollisionTest` gắn cảm biến va chạm lên xe ego. Hai va chạm cách nhau dưới 5 m, hoặc với cùng một vật trong 5 giây, chỉ tính là một; va chạm khi xe ego đứng yên không tính.
- **PASS** khi `CollisionTest` ghi 0 va chạm, **FAIL** khi có va chạm, **ERROR** khi chạy lỗi. Các tiêu chí khác được lưu trong `metrics.criteria` để chẩn đoán, không đổi verdict (`backend/app/modules/bridge/verdict.py`). Cột "va chạm" là số lần `CollisionTest` ghi nhận.
- Song song, Bridge ghi `trace.json` (`trace.v1`): vị trí mọi xe và người đi bộ 10 lần mỗi giây, va chạm của ego, TTC và khoảng cách nhỏ nhất (xấp xỉ theo tâm xe). TTC nhỏ nhất được đưa vào `metrics.min_ttc_seconds`; trang kết quả có replay từ trace.

### Giới hạn hiện tại

- TTC và khoảng cách nhỏ nhất được đo nhưng không vào verdict; một lần suýt va chạm vẫn ra PASS.
- Mọi test case giữ lại đều va chạm khi ego không phản ứng, nên chạy với ego không phản ứng gần như luôn ra FAIL; verdict có ý nghĩa khi có ADS điều khiển ego.
- ADS hiện có một lựa chọn: `simple` (`simple_vehicle_control` của ScenarioRunner: giữ làn, chạy đúng tốc độ kịch bản, phanh khi có vật phía trước, không đánh lái né, bỏ qua đèn). Muốn đánh giá một hệ thống ADAS/AD thật thì cần thêm controller cho hệ thống đó điều khiển xe `hero`.

---

## Tóm tắt

- Mọi thành phần ngoài (CARLA, OpenAI, Backend) đều có bản giả cho test tự động; XOSC được kiểm tra bằng XSD.
- Các lỗi khó nhất được phát hiện khi đánh giá trên dữ liệu thật và model thật, nên việc này là một bước bắt buộc chứ không phải tuỳ chọn.
- Kết quả trên CARLA phụ thuộc vào cách ScenarioRunner đọc XOSC; các chi tiết trên phải được xử lý thì kịch bản mới được đánh giá. Verdict chỉ dựa vào va chạm của ego; TTC và khoảng cách nhỏ nhất có trong trace.
