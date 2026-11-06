# Scenario Forge – Kế hoạch triển khai

Hệ thống sinh và kiểm thử kịch bản cho xe tự lái trên CARLA. Tài liệu chia hai luồng chính, các hạng mục cần có cho luồng end-to-end, và phân công cho 4 thành viên.

## Luồng A: Từ dữ liệu đến chạy được

### Kiến trúc triển khai

CARLA chạy ở localhost:2000 trên máy có GPU, còn backend đặt trên server. Không mở cổng CARLA ra ngoài vì RPC nhạy với độ trễ và không an toàn. Hệ thống gồm 4 thành phần:

- Frontend (trình duyệt): form Builder, danh sách, phê duyệt, kết quả. Chỉ gọi Backend.

- Backend server: API, xác thực, phê duyệt, agent sinh kịch bản, catalog map/topology, điều phối job. Hạ tầng đi kèm: DB, Queue (Redis), Storage (.xosc, log, video).

- Worker (máy local, cạnh CARLA): chủ động kết nối ra Backend để nhận job và gửi heartbeat; chạy tool layer đồng bộ và ScenarioRunner; upload kết quả; export map/topology lên catalog.

- CARLA server: mô phỏng ở localhost:2000 (RPC), 2001 (stream), 8000 (Traffic Manager). Chỉ Worker kết nối vào.

Frontend ⇄ Backend ⇄ (DB · Queue · Storage)

⇅   Worker chủ động kết nối ra (WebSocket / Redis)

Worker ⇄ CARLA (localhost:2000)

### Nguyên tắc kết nối

- Worker kết nối ra, không mở cổng vào: qua được NAT/firewall, không cần IP tĩnh. Thêm máy CARLA + Worker để tăng tải.

- Dữ liệu tĩnh lưu sẵn ở Backend: map, topology, waypoint, spawn point được export trước vào catalog. Agent tra catalog, phần lớn tool call không cần gọi CARLA.

- Tool cần CARLA sống (thử spawn, chạy thử): Backend gửi lệnh xuống Worker theo dạng request–response có timeout.

- Mỗi CARLA chỉ chạy 1 job tại một thời điểm: hàng đợi khoá theo từng Worker; heartbeat để biết Worker sống hay bận.

- Phiên bản CARLA Python API trên Worker phải khớp đúng CARLA server.

- Giai đoạn dev có thể dùng SSH reverse tunnel hoặc VPN (Tailscale/WireGuard) để thử nhanh; không dùng cho production.

### Các bước thực hiện

1.	Kết nối CARLA: chạy CARLA headless ở localhost:2000; dựng Worker trên cùng máy, kết nối ra Backend qua hàng đợi; cố định phiên bản CARLA và ScenarioRunner.

2.	Lớp hàm đồng bộ (tool layer, chạy trên Worker): synchronous_mode với fixed delta. Các hàm cho agent gọi: load map, lấy topology/waypoint, spawn ego và adversary, đặt thời tiết, tick, lấy trạng thái, dọn actor.

3.	Catalog dữ liệu: danh sách xe, map, topology, môi trường, adversary. Worker export từ CARLA lên Backend; là nguồn cho dropdown và cho agent.

4.	Agent sinh kịch bản: input form → agent gọi tool → sinh file OpenSCENARIO (.xosc).

5.	Validate trước khi chạy: kiểm tra schema XSD, waypoint hợp lệ, speed và danger level trong giới hạn. Sai thì trả lỗi về agent tự sửa (retry tối đa N lần).

6.	Chạy bằng ScenarioRunner (trên Worker): Worker lấy job từ hàng đợi, chạy, xử lý timeout và crash của CARLA, upload kết quả lên Storage.

7.	Thu kết quả: pass/fail theo criteria (collision, timeout, lệch làn…), log, video hoặc ảnh chụp nếu có.

8.	Giao diện cơ bản: form nhập → xem .xosc sinh ra → bấm Run → xem trạng thái và kết quả.

### Outcome Luồng A

- Kết quả: từ form 5 trường bắt buộc, hệ thống tự sinh file .xosc hợp lệ và chạy được trên CARLA qua ScenarioRunner, không cần can thiệp tay.

- Demo nghiệm thu: nhập form → xem .xosc → bấm Run → xem pass/fail, log (video nếu có) trên giao diện, trong một luồng liền mạch.

- Sản phẩm bàn giao: thư viện tool layer đồng bộ, agent sinh kịch bản, runner service có hàng đợi, bộ 3–5 kịch bản mẫu, UI cơ bản.

- Chỉ tiêu đề xuất (nhóm chốt lại): 100% kịch bản mẫu chạy ổn định; ≥ 80% yêu cầu sinh ra file chạy được sau tối đa 3 lần tự sửa; lỗi CARLA không làm treo hệ thống.

## Luồng B: Quản lý, phê duyệt, tìm kiếm

1.	Đăng ký / đăng nhập: phân quyền theo vai trò Author (tạo), Reviewer (duyệt), Admin.

2.	Lưu test case: metadata (5 trường bắt buộc, tag, người tạo), file .xosc, lịch sử phiên bản.

3.	Lưu kết quả chạy: gắn với từng phiên bản test case, gồm log, metric, artifact.

4.	Tìm kiếm & lọc: theo map, adversary, môi trường, danger level, trạng thái, người tạo. Sau có thể thêm tìm kiếm ngữ nghĩa.

5.	Phê duyệt: Draft → Review → Approved / Rejected, kèm comment. Chỉ test case Approved mới vào Test Suite.

6.	Test Suite: gom test case đã duyệt, chạy batch, export sang ScenarioRunner.

7.	Audit log: ai tạo, sửa, duyệt, chạy, vào lúc nào.

### Outcome Luồng B

- Kết quả: mọi test case và kết quả chạy được lưu có phiên bản, tìm lại được, và chỉ test case đã duyệt mới được đưa vào Test Suite.

- Demo nghiệm thu: Author tạo test case → gửi duyệt → Reviewer duyệt hoặc trả lại kèm comment → đưa vào Test Suite → chạy batch → xem kết quả.

- Sản phẩm bàn giao: đăng nhập và phân quyền theo vai trò, CSDL test case và kết quả, tìm kiếm/lọc, luồng phê duyệt, Test Suite và export, audit log.

- Chỉ tiêu đề xuất (nhóm chốt lại): lọc theo đủ các trường chính; quyền duyệt chỉ Reviewer có; truy vết được ai làm gì với mọi test case.

## Hạng mục cần có để nhanh chóng có luồng end-to-end

- Chốt schema chung trước tiên (Test Case, Run Result, User). Đây là điểm nối A và B, cần xong ngay tuần 1.

- API contract giữa UI, backend, agent và runner. Viết mock trước để frontend không phải chờ.

- Job queue (ví dụ Redis + worker). CARLA chạy chậm và hay crash, không gọi trực tiếp từ API.

- Lưu trữ file: .xosc, log, video (MinIO/S3 hoặc ổ cục bộ).

- Môi trường chạy: máy có GPU, Docker hoá CARLA + ScenarioRunner, script khởi động bằng 1 lệnh.

- Bộ kịch bản mẫu "vàng": 3–5 file .xosc viết tay chạy chắc chắn. Dùng để test runner độc lập với agent và làm few-shot cho agent.

- Cắt MVP: 1 map, 1 xe, 2–3 loại adversary, 1 thời tiết. Mở rộng sau khi luồng đã thông.

- Ngoài phạm vi MVP: SSO, tìm kiếm ngữ nghĩa, dashboard coverage, chạy song song nhiều CARLA.

## Phân công 4 thành viên

- Người 1 – Lead / Backend: schema, API, DB, auth, job queue. Nối Luồng A với Luồng B.

- Người 2 – Simulation: CARLA, tool layer đồng bộ, ScenarioRunner, validate .xosc, bộ kịch bản mẫu.

- Người 3 – AI Agent: thiết kế agent, prompt, tool calling, vòng tự sửa lỗi, đánh giá chất lượng kịch bản.

- Người 4 – Frontend: giao diện Builder, danh sách/tìm kiếm, màn phê duyệt, xem kết quả.

## Mốc thời gian

- Tuần 1: chốt kiến trúc, schema, API contract; dựng môi trường CARLA.

- Tuần 2: chạy tay được 1 file .xosc mẫu qua ScenarioRunner.

- Tuần 4: agent sinh file .xosc và chạy được end-to-end.

- Tuần 6: có lưu trữ, phê duyệt, tìm kiếm trên UI.
