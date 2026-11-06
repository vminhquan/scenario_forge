# Kế hoạch hai luồng Scenario Forge sau họp 27/09/2026

**Mục đích:** chốt đường triển khai để khách hàng dùng CARLA của họ, đồng thời hoàn thành quản lý scenario trên web; xác định mức sản phẩm có thể chứng minh trước các mốc 04/10, 18/10 và 25/10. **Trạng thái:** kiến trúc pilot đã được Minh chốt ngày 28/09; lịch, contract, profile kỹ thuật và phạm vi thương mại vẫn là kế hoạch cần nhóm xác nhận.

**Vòng review UI hiện hành:** UI-01 đăng nhập đã được Minh chốt luồng; vòng mới chỉnh tỷ lệ chữ/khung và căn con mắt. Cụm UI-02–05 thiết lập CARLA được Minh thử như **một hành trình** từ Cài đặt tới Catalog và Builder, gồm bốn tình huống lỗi. Flow test chung giữ đường đi đầu cuối; vòng sau vào cụm Builder–Agent–Candidate.

**Nhận xét tiếp 28/09:** tăng độ đọc trên các màn, thêm icon menu, link liên hệ ở login và rút câu chữ Cài đặt CARLA; bản xem trước dùng F5 để làm lại fixture nhưng giữ phiên đăng nhập trong tab. Đây là tiện ích để Minh test; installation/snapshot của staging phải lưu ở Backend và còn nguyên sau F5.

## 1. Kết luận để nhóm quyết định

1. **Kiến trúc pilot đã chốt 28/09:** Frontend, Backend và Agent chạy trên server tập trung của nhóm; CARLA và ScenarioRunner ở môi trường khách hàng. Một connector/worker do nhóm phát hành để khách tải và cài gần CARLA, **chủ động kết nối ra** Backend để đồng bộ catalog tối thiểu, nhận job đã duyệt, chạy và trả kết quả. Không yêu cầu mở cổng CARLA `2000` ra Internet. `localhost` trong cấu hình worker là máy chạy worker, không phải máy chủ web.
2. **Chia hai luồng với một hợp đồng chung:** Luồng A do Tuân và Tài phụ trách: connector, catalog, Agent, `.xosc`, chạy và kết quả. Luồng B do Quân và Minh phụ trách: tài khoản, kết nối, scenario/review, tìm kiếm, Test Suite và giao diện kết quả. B dùng mock theo hợp đồng chung ngay; A thay mock bằng kết quả thật. Hai bên cùng ký hợp đồng dữ liệu và làm integration, không triển khai hai mô hình dữ liệu độc lập.
3. **Giới hạn pilot:** một cặp phiên bản CARLA–ScenarioRunner, một map, một family motorcycle cut-in, một cài đặt worker, một luồng từ kết nối → sinh → duyệt → chạy → xem kết quả. Đăng ký tự phục vụ, đa môi trường/đa khách hàng, billing, batch quy mô lớn, video và khả năng tương thích CARLA bất kỳ chuyển sang giai đoạn sau khi pilot có bằng chứng.
4. **Đánh giá khả thi:** bản demo pilot hẹp đến 18/10 là **căng nhưng có thể thử** nếu khóa hợp đồng và môi trường trong 48 giờ, tái dùng code hiện tại và có người vận hành CARLA sẵn. Toàn bộ nội dung hai luồng như trong ảnh họp, đạt mức dùng thương mại trước 25/10 là **không khả thi theo giờ công đã ghi**. Đến 25/10 có thể trình bày pilot kèm khoảng trống và lộ trình thương mại, với điều kiện đường chạy thật được chứng minh trước tuần demo.

## 2. Điều cuộc họp nêu và cách hiểu trong kế hoạch

Hai nguồn của cuộc họp là [biên bản đã biên tập](../meeting-notes/2026-09-27/BIEN_BAN_HOP_PHAN_CHIA_CONG_VIEC.md) và [kế hoạch triển khai được cung cấp](../meeting-notes/2026-09-27/KE_HOACH_TRIEN_KHAI_NGUON.md). Biên bản gốc có bốn hình (ba ảnh chụp nội dung kế hoạch, một phác thảo giao diện). Đây là **input và phương án thảo luận**, không phải lệnh sửa `.env`, `resolver.py`, triển khai server hay thu thập dữ liệu khách hàng ngay trong tác vụ viết kế hoạch này.

| Nội dung trong biên bản | Ý nghĩa cần đưa vào sản phẩm | Trạng thái quyết định |
|---|---|---|
| Luồng A: từ dữ liệu CARLA của khách hàng đến `.xosc` chạy được; thử kết nối từ máy khách, không bao thầu GPU của họ | Cần connector ở phía khách hàng và profile tương thích theo từng cài đặt | Kiến trúc pilot đã chốt; chưa có worker hoàn chỉnh |
| Luồng B: đăng nhập, lưu case và phiên bản, tìm/lọc, review, Test Suite, audit; làm mock trước | Dùng cùng ID/version/status/contract với A, tách dữ liệu demo khỏi kết quả thật | Phân công Tuân–Tài và Quân–Minh theo họp |
| Ba nhóm khách: chưa có CARLA; có CARLA nhưng khác dữ liệu/định nghĩa; đã khớp | Là ba tình huống hệ thống phải xử lý trong **một luồng cài đặt thống nhất**, không là ô chọn của khách; worker kiểm rồi trả mismatch/offline và đường sửa | UI-02 đã sửa; cần chốt tiêu chí hỗ trợ |
| Không lấy dữ liệu cá nhân; tính sau bài toán Agent và subscription/API key | Thiết kế giảm dữ liệu ngay; đo usage trước khi định giá; không đưa billing vào đường chạy bắt buộc của pilot | Chính sách dữ liệu và giá bán cần chủ sản phẩm xác nhận |
| Demo: đăng nhập → cài CARLA sync → mã kết nối → sync → Agent sinh → chạy → kết quả | Dùng làm hành trình kiểm chứng đầu cuối | Tên gọi, 5 trường bắt buộc trong ảnh và vai trò Admin chưa được định nghĩa đủ để coi là đặc tả đã chốt |

**Mâu thuẫn trong ghi chép đã được giải quyết ngày 28/09:** câu “FE, BE, CARLA đều nằm trên server của mình” không phản ánh scope pilot đã chốt. FE, BE, Agent ở server nhóm; CARLA/ScenarioRunner ở máy khách; worker do nhóm cung cấp chạy cạnh CARLA. Phương án đội host CARLA chỉ là nhánh khác cần quyết định mới.

| Phương án triển khai | Lợi ích theo mục tiêu business | Đổi lại | Kết luận |
|---|---|---|---|
| CARLA/GPU do đội host | Khách thử nhanh dù chưa có CARLA | Đội trả GPU, vận hành simulator và xử lý dữ liệu; không chứng minh tích hợp với CARLA của khách | Chỉ dùng sandbox demo riêng nếu có ngân sách |
| Web tập trung + worker cạnh CARLA khách | Khách dùng hạ tầng sẵn có; đội tập trung vào Agent, quản trị và dịch vụ | Phải giải quyết cài đặt, kết nối, version, bảo mật và support | **Chọn cho pilot** |
| Toàn bộ sản phẩm cài trong mạng khách | Dữ liệu có thể ở lại hạ tầng khách | Phân phối/nâng cấp khó hơn; cần chính sách license/on-prem và hạ tầng chạy Agent tại chỗ | Nhánh sau khi có yêu cầu dữ liệu cụ thể |

## 3. Nền hiện có và khoảng trống thực sự

Rà soát `main` tại commit `99c8b04` ngày 27/09 và các tệp hiện hành; đây là **đọc code/tài liệu tĩnh**, chưa xác nhận stack Docker hoặc CARLA chạy trong lượt rà soát này.

| Thành phần | Đã thấy trong repo | Còn thiếu để đạt mục tiêu mới |
|---|---|---|
| Web và API | Next.js có Builder/Catalog/Review; Backend có auth, role, ODD/catalog, scenario/revision, review, run và endpoint nhận kết quả. FE đã gọi Backend/Agent trong demo offline. | Onboarding connector/mã kết nối, trạng thái cài đặt riêng cho từng khách, UI lỗi đồng bộ và kết quả thật; rà quyền/tenant khi mở cho khách ngoài nhóm. |
| Catalog | Backend đọc CARLA qua RPC và lưu snapshot bất biến; có test mock cho đồng bộ. | Chuyển thao tác đọc catalog sang connector phía khách; chọn dữ liệu tối thiểu được phép chuyển; ghim snapshot vào đúng installation/job. |
| Chạy | Backend tạo run `QUEUED` và nhận callback; có `CarlaWorkerClient` gửi HTTP tới `/v1/runs`. Agent xuất `.xosc` trong code. | Worker có thể cài, xác thực và **kéo** job qua kết nối đi ra, tải artifact an toàn, chạy ScenarioRunner, báo heartbeat/timeout/kết quả và phục hồi sau mất mạng. Chưa có bằng chứng `.xosc` do web sinh hoàn tất trên cặp CARLA/runner của khách. |
| Môi trường | `.env.example` có `CARLA_HOST/PORT`; `docker-compose.yml` có CARLA 0.9.16 tùy chọn. | `resolver.py` và batch path còn `localhost:2000`; handbook và các đoạn registry còn 0.9.15, trong khi Compose/Backend dùng 0.9.16. Cần chốt **một** profile được kiểm chứng trước, rồi công bố matrix. |
| Quản trị | Có revision, role và audit nền; PRD yêu cầu review theo revision. | Tìm/lọc theo các trường họp nêu, ràng buộc chỉ Approved vào Test Suite, batch execution và audit có thể truy từ case đến run phải được kiểm tra toàn luồng. |

`docs/research/technical-feasibility.md` phản ánh trạng thái cũ chỉ có template/UI; dùng [báo cáo 26/09](../research/SCENARIO_FORGE_RESEARCH_UPDATE_2026-09-26.md) và code hiện tại cho đánh giá nền. Tài liệu ngoài dự án của [ScenarioRunner](https://github.com/carla-simulator/scenario_runner) yêu cầu ghép đúng branch với CARLA 0.9.15 hoặc 0.9.16; [bảng hỗ trợ OpenSCENARIO](https://github.com/carla-simulator/scenario_runner/blob/master/Docs/openscenario_support.md) chỉ hỗ trợ một phần, nên XML hợp lệ chưa phải bằng chứng chạy được.

## 4. Kiến trúc và hợp đồng hai luồng

```text
Trình duyệt khách hàng ──HTTPS──> Backend + DB ──> Agent/validator/export
                                  │                  │
                                  │   job + .xosc    │ catalog snapshot đã ghim
                                  ▼                  │
                         Hàng đợi theo installation  │
                                  ▲                  │
                        HTTPS đi ra: poll/heartbeat/result
                                  │
                    Connector/worker tại mạng khách hàng
                                  │ RPC nội bộ/LAN
                         CARLA + ScenarioRunner của họ
```

**Ranh giới:** Backend sở hữu tài khoản, quyền, revision, quyết định duyệt, job và audit. Agent chỉ sinh cấu hình theo catalog/ODD đã ghim. Worker chỉ nhận job thuộc installation của mình; không tự phê duyệt, không nhận Python tùy ý từ prompt và không cho browser chạm CARLA. Trong pilot, polling HTTPS đơn giản hơn WebSocket/Redis xuyên tường lửa; queue bền vững và idempotency vẫn cần. Nếu hợp đồng khách hàng cấm gửi cả topology/waypoint ra ngoài, dùng chế độ on-prem cho Agent/Backend là một nhánh kiến trúc khác, phải đánh giá riêng trước khi nhận pilot đó.

**Hợp đồng tối thiểu phải khóa trước khi chia code:**

| Object | Trường bắt buộc đề xuất | Quy tắc |
|---|---|---|
| Installation/capability | `installation_id`, `tenant_id`, worker version, CARLA client/server version, runner version, map IDs, supported actions, last heartbeat | Mã ghép nối một lần, hết hạn; token worker riêng từng installation, có thể thu hồi. Version lệch thì chặn run và báo nguyên nhân. |
| Catalog snapshot | `snapshot_id`, hash, timestamp, map/blueprint/topology tối thiểu, schema version, nguồn installation | Không ghi đè snapshot cũ; cùng một scenario/job dùng cùng hash. Đồng bộ thất bại giữ bản thành công gần nhất nhưng báo “stale”. |
| Scenario revision | `scenario_id`, `revision_id`, input, ODD version, catalog hash, `ScenarioIR`, validation, `.xosc` hash, review state | Sửa tạo revision mới và phải duyệt lại; danh sách trường form cần chốt với Minh/Quân, không suy từ chữ “5 trường” trong ảnh. |
| Run job | `job_id`, installation, approved revision, `.xosc` hash, runner profile, map, seed, timeout, thời điểm hết hạn | Worker claim đúng một lần hoặc retry cùng ID; job lỗi hạ tầng không thành PASS/FAIL. Chỉ file/schema/action cho phép. |
| Run result | `job_id`, `run_id`, `COMPLETED/INVALID/INFRA_ERROR/TIMEOUT`, PASS/FAIL nếu có oracle, metrics, artifact manifest/hash, timestamps | Backend xác thực kết quả đúng job/installation; lưu log đã loại secret và dữ liệu không được phép. `COMPLETED` khác PASS. |

**Quyền và dữ liệu:** web login không thay token worker; mã kết nối dùng để ghép cặp, không đưa API key lâu dài cho người dùng nhập lặp. TLS, phân quyền theo tenant/installation, secret trong kho cấu hình, allowlist outbound, hash artifact, giới hạn kích thước và thời gian job. Mặc định chỉ gửi version, khả năng, catalog tối thiểu và chỉ số chạy cần thiết; log/video/raw map cần chính sách cho phép riêng. “Không dữ liệu cá nhân” là yêu cầu thiết kế và kiểm thử, không thể khẳng định đạt chỉ nhờ không có trường tên người. Dữ liệu map/topology của khách cũng có thể nhạy cảm về sở hữu dù không phải dữ liệu cá nhân.

**Onboarding theo ba nhóm khách của cuộc họp:**

| Nhóm khách | Sản phẩm cần hiển thị và xử lý | Phạm vi pilot |
|---|---|---|
| Chưa có CARLA | Hướng dẫn yêu cầu môi trường; tùy chọn xem demo có nhãn, không cho hiểu mock là kết quả máy họ | Chưa tự cài CARLA hoặc host GPU thay khách |
| Có CARLA nhưng khác version/map/actor hoặc dữ liệu định nghĩa | Worker đọc capability, so với profile hỗ trợ, hiển thị lý do lệch và đường khắc phục; không cho Agent bịa map/actor | Hỗ trợ một profile; mismatch được phát hiện và chặn an toàn |
| Có CARLA khớp profile | Ghép worker, sync snapshot, sinh/review/chạy và trả kết quả | Đường end-to-end cần chứng minh |

## 5. Việc làm cụ thể, người nhận và cổng kiểm chứng

Phân công là **đề xuất theo cặp người của biên bản**, chưa thay bảng PM chính thức. Mỗi đầu việc chỉ được đánh dấu xong khi có artifact và thử nghiệm tương ứng.

| ID | Luồng / người dẫn | Công việc và đầu ra cần giao | Phụ thuộc, bằng chứng hoàn thành |
|---|---|---|---|
| C0 | Chung: Tài + Quân; Tuân + Minh review | Chốt một cặp CARLA/ScenarioRunner, map/family, contract JSON/OpenAPI, trạng thái job và quyền; tạo fixture/catalog giả cho B | 29/09: contract version 1, fixture và một `.xosc` known-good; hai nhánh code có thể build độc lập |
| A1 | A: Tài | Đóng gói connector Windows hoặc Linux phù hợp máy thử; cấu hình CARLA host/port/TM port/timeout; health/version/maps; không tự đổi map/world khi probe | Kết nối CARLA local/LAN, xác định đúng version/map, lỗi mất kết nối rõ ràng |
| A2 | A: Tài, Tuân | Đồng bộ snapshot tối thiểu từ worker lên Backend; hash/version; xử lý ba nhóm khách và mismatch | Snapshot được Agent dùng; không có dữ liệu ngoài allowlist trong request/log; sync lỗi không ghi đè bản cũ |
| A3 | A: Tuân, Tài | Agent sinh `ScenarioIR` theo catalog/ODD, validator/export `.xosc` thuộc subset runner hỗ trợ; giới hạn số case, retry, token | Một form mẫu sinh file có hash; lỗi schema/map/version được báo trước run; lưu usage thật |
| A4 | A: Tài | Worker poll/claim job, tải `.xosc`, chạy ScenarioRunner trên CARLA khách, heartbeat, timeout, callback/result artifact | Một job từ Backend chạy xong trên CARLA thật; chạy lại có run ID riêng; mất mạng/crash không mất trạng thái |
| B1 | B: Quân, Minh | Login/role, màn cài connector + ghép mã, trạng thái máy/sync; hướng dẫn nhóm chưa có CARLA | Mock hoàn chỉnh theo C0; quyền sai không thấy/chạy installation khác |
| B2 | B: Quân, Minh | Lưu case/revision, metadata/tag, tìm/lọc theo map/actor/weather/danger/status/creator; review + comment | Dùng fixture A; sửa revision đã duyệt phải duyệt lại; tìm lại đúng case |
| B3 | B: Quân, Minh | Test Suite chỉ nhận Approved; run list/detail gắn đúng revision, trạng thái và kết quả; audit ai làm gì, khi nào | Demo “tạo → gửi → duyệt/trả lại → vào suite → chạy → xem kết quả” bằng mock trước, sau đó bằng A thật |
| I1 | Chung: Quân + Tài, Tuân hỗ trợ | Nối A/B, kiểm phân quyền, data boundary, phiên bản và đường lỗi; đo thời gian/chi phí từng bước | E2E với `.xosc` thật; giữ bằng chứng command, log đã ẩn thông tin và artifact theo job ID |
| P1 | Product: Minh, Tuân hỗ trợ | Chốt nhóm khách pilot, giá trị đo, chính sách dữ liệu, chi phí và onboarding; cập nhật Brief/PRD/PM/pitch khi đã quyết định | Một hồ sơ pilot được duyệt nội bộ; số liệu thực tách khỏi giả thuyết/ảnh demo |

**Thứ tự phụ thuộc:** C0 → A1/A2 và B1/B2 song song → A3/A4 cùng B3 → I1 → P1/pitch. Không chờ worker xong mới dựng B, nhưng không khóa UI vào fixture không trùng contract. Cần một người của mỗi luồng có mặt ở buổi kiểm hợp đồng/ngày để giải quyết thay đổi schema ngay.

## 6. Lịch và quy tắc cắt phạm vi

| Mốc | Kết quả cần nhìn thấy | Nếu không đạt |
|---|---|---|
| 29/09 | C0 được chốt; chọn cặp CARLA/runner, người vận hành và máy GPU; fixture B, tiêu chí dữ liệu tối thiểu | Dừng thêm màn/chức năng; dành 1 ngày xử lý contract và môi trường |
| 04/10, cuối S3 | B đi hết flow bằng mock; A probe/snapshot + một `.xosc` known-good chạy thủ công; API job/result có contract | Nếu `.xosc` thủ công còn lỗi, bỏ batch/video/agent đa biến thể, ưu tiên đường chạy một case |
| 11/10, giữa S4 | Worker nhận job bằng kết nối đi ra, CARLA chạy và trả trạng thái/artifact; tích hợp với revision Approved | Nếu chưa có run thật, chuyển demo 18/10 thành “web + chạy thủ công có bằng chứng”; không gọi là tự động end-to-end |
| 18/10, cuối S4 | Pilot một installation: đăng nhập → sync → sinh → review → run → tìm lại; 3–5 run lặp có manifest và phân loại lỗi | Khóa tính năng; chỉ sửa lỗi chặn demo. Không hứa mở rộng cho khách ngoài profile đã thử |
| 25/10, cuối S5 | Video/slide, hướng dẫn cài pilot, evaluation và giới hạn có chứng cứ; xác nhận ngày nộp chính thức | Không dùng tuần pitch để tiếp tục mở rộng hạ tầng trừ lỗi chặn demo |

## 7. Đánh giá nguồn lực và khả thi

### 7.1 Giờ người

[Bảng PM ngày 23/09](PROJECT_MANAGEMENT.md) ghi Minh 10–15, Tuân 15, Quân 10–15, Tài 10–15 giờ/tuần: **45–60 giờ/tuần toàn nhóm**. Đây là năng lực *đã ghi*, chưa xác nhận giờ rảnh thực tế sau cuộc họp. Từ 28/09 đến 18/10 có khoảng **135–180 giờ gộp**; lấy hệ số thực thi 65–75% cho họp, đổi ngữ cảnh, tích hợp và lỗi môi trường thì còn **khoảng 88–135 giờ làm hữu ích**. Đến 25/10 có 180–240 giờ gộp, khoảng **117–180 giờ hữu ích**, nhưng S5 được dành cho pitch nên không thể dùng toàn bộ làm giờ code. Hệ số là giả định lập kế hoạch, không phải số đã đo.

| Phạm vi | Ước lượng giờ hữu ích, gồm tích hợp/kiểm thử | Đánh giá |
|---|---:|---|
| Pilot một installation, một map/family, manual onboarding, catalog tối thiểu, một job `.xosc`, review/tìm kiếm/suite cơ bản | 85–125 | Vừa sát 88–135 giờ đến 18/10; chỉ khả thi nếu C0/GPU/runner sẵn và tái dùng code |
| Toàn bộ Luồng A+B như ảnh họp: ba nhóm khách, worker ổn định, sync đầy đủ, batch, nhiều vai trò, audit/search hoàn chỉnh, onboarding dễ dùng | 200–300+ | Vượt năng lực trước 25/10, chưa tính security/ops của khách thật |
| Sẵn sàng thương mại: đa tenant có kiểm chứng, dữ liệu theo hợp đồng, billing/support/SLA, nhiều profile CARLA | Chưa thể ước lượng đáng tin khi chưa có khách pilot và yêu cầu vận hành | Không cam kết mốc 25/10 |

Ước lượng pilot chia thô: A/connector 35–50 giờ; B/web 25–35; tích hợp và lỗi 15–25; tài liệu, dữ liệu, đánh giá 10–15. Các khoảng này là **dự báo**; so với giờ thực mỗi 3 ngày và điều chỉnh. Tính song song bị giới hạn bởi C0 và một máy CARLA/GPU: thêm người hoặc agent không rút ngắn thời gian chờ môi trường và run thực.

### 7.2 Máy, hạ tầng, AI và token

| Nguồn lực | Tình trạng xác định được | Cách khóa ngân sách / điều kiện tiếp tục |
|---|---|---|
| Máy CARLA/GPU, runner và mạng khách | Repo có cấu hình, nhưng lượt rà soát này không chạy máy thật; handbook dùng 0.9.15 còn Compose dùng 0.9.16 | 29/09 chọn một máy, OS, CARLA/runner/Python API cùng phiên bản, cổng local/LAN và người vận hành. Ghi thời gian một run; tính số run có thể hoàn thành trước demo |
| Hosting Backend/DB/Agent | Compose có stack local; chưa có bằng chứng đường inbound/outbound ở mạng khách hoặc deploy công khai | Pilot có thể dùng môi trường đội được bảo vệ; kiểm HTTPS, URL, DB backup, storage/artifact và khả năng worker kết nối đi ra trước khi phát hành |
| Codex để phát triển | 20:23 ngày 27/09: tài khoản đang dùng cho lượt rà soát còn **58%** cửa sổ 5 giờ và **88%** cửa sổ 7 ngày theo công cụ usage; đây là **phần trăm quota, không phải số token** và không đại diện quota của Tuân/Tài/Quân/Minh | Không suy ra “đủ token” từ %. Theo dõi từng cửa sổ và dành quota cho review/bug cuối S4; chia task nhỏ, dùng fixture/test để tránh agent thử lại dài |
| LLM chạy sản phẩm | Chưa có số request, input/output token, giá model, API credit hoặc quota nhóm được xác nhận | Gắn log model, input/output token, retry, latency, cost/job. Ví dụ **giả định** 30 lượt × (3.000 input + 1.000 output) × hệ số retry 1,5 = 135.000 input + 45.000 output token; nhân đơn giá model thực tế, không coi đây là ngân sách đã cấp |
| Dữ liệu khách và tuân thủ | Biên bản yêu cầu không lấy dữ liệu cá nhân; chưa có data policy hoặc quyền dùng map/log của khách | Chốt allowlist catalog, chế độ ẩn danh, thời hạn lưu, quyền xóa và ai chấp thuận upload trước pilot. Không dùng dataset/video thật khi chưa rõ quyền |

**Điểm dừng chi phí:** giới hạn số lượt sinh, `max_tokens`, retry, timeout và số run CARLA theo job; khi chạm ngưỡng phải báo và dừng. Đo riêng chi phí Agent phát triển, LLM sản phẩm, hosting, GPU, lưu artifact và công người. Chi phí subscription/API credit là **giả thuyết kinh doanh**: trước tiên đo cost/case chạy được, tỷ lệ lỗi, thời gian review và nhu cầu khách; sau đó mới so phương án khách tự mang API key, nhóm trả chi phí, hoặc quota thuê bao. Không lấy giá API hoặc quota Codex làm một đại lượng.

**Bằng chứng business cần thu ở pilot:** thời gian kỹ sư làm một case thủ công so với qua sản phẩm trên cùng family/ODD; tỷ lệ `.xosc` được runner chạy hoàn tất; số case được Reviewer giữ lại; thời gian từ yêu cầu đến kết quả; số lần phải nhờ đội hỗ trợ cài/sync; chi phí LLM, Backend và storage trên mỗi case *được chấp nhận và chạy được*. Công thức lợi nhuận đơn vị để xem xét subscription sau pilot là doanh thu/case hoặc/installation trừ chi phí biến đổi tương ứng và chi phí support phân bổ. Chưa có số người mua, mức giá, cost/case hay dữ liệu giữ chân để kết luận mô hình nào có lãi.

### 7.3 Kết luận theo từng mốc

- **04/10:** khả thi cho mock B và probe/known-good A; không khả thi để cam kết đồng bộ, chạy và quản trị đầy đủ trên máy khách.
- **18/10:** pilot một profile có thể đạt nếu đạt hai cổng 29/09 và 04/10. Nếu không có CARLA/runner và `.xosc` thật trước 04/10, xác suất đạt luồng tự động giảm mạnh; dùng đường chạy thủ công có ghi rõ giới hạn.
- **25/10:** ưu tiên demo/pitch dựa trên điều đã đo. Không nhận phạm vi “dùng được với mọi CARLA của khách” hoặc thương mại hóa hoàn chỉnh.

## 8. Những quyết định chủ sản phẩm/đội cần chốt

1. **Khách pilot và môi trường:** máy nào, CARLA/runner phiên bản nào, ai có quyền cài worker và vận hành GPU; có được gửi catalog/topology tối thiểu và log về Backend không?
2. **Ranh giới dữ liệu trong kiến trúc đã chốt:** xác định metadata/catalog nào được worker gửi từ máy khách lên Backend; nếu khách cấm, đánh giá một nhánh on-prem riêng và tác động tới lịch trước khi nhận pilot đó.
3. **Phạm vi bản demo:** chấp nhận một map/family/installation và onboarding thủ công; xác định 5 trường bắt buộc của form và vai trò Admin có cần ở pilot hay không.
4. **Ngày nộp và giờ rảnh:** PM hiện ghi 25/10 nhưng cần đối chiếu lịch chính thức; xác nhận số giờ từng người từ 28/09 đến 18/10 và đầu mối duyệt thay đổi contract.
5. **Giới hạn tiền/token:** ai cấp API key cho Agent sản phẩm, trần chi phí thử nghiệm và quy tắc dừng; không dùng secret thật trong tài liệu hoặc log.

## 9. Cách cập nhật tài liệu sau khi chốt

Giữ file này làm kế hoạch hiện hành cho thay đổi 27/09. Sau quyết định C0, cập nhật [PM](PROJECT_MANAGEMENT.md), [Scope](../product/SCOPE_BASELINE.md), [Brief](../product/PRODUCT_BRIEF.md), [PRD](../product/PRD.md), hợp đồng FE–BE và [SYSTEM_CAPABILITIES](../../SYSTEM_CAPABILITIES.md) theo trạng thái thực, rồi pitch/demo. Không diễn giải bản họp thành chức năng đã làm. Khi thay bản tài liệu hiện hành, dùng cơ chế `docs/history/` và helper của repo; giữ biên bản gốc như nguồn độc lập.

## 10. Đường làm UI và UAT của Minh

**Đầu ra mong muốn:** một mock tương tác có thể đi qua hành trình khách pilot với dữ liệu giả được gắn nhãn; một flow test để Minh tự kiểm; bảng khác biệt giữa mock và API/worker thực; gói bàn giao để Quân nối web, Tài/Tuân nối CARLA/Agent. “Gần hoàn thiện” ở đây là hoàn thiện luồng, trạng thái và quy tắc UI để thảo luận. Không đồng nghĩa Agent/worker/CARLA đã chạy hoặc sản phẩm sẵn sàng production.

**Nền đã có:** mock UI tương tác hiện có Login, Cài đặt CARLA (fixture), Catalog theo ngữ cảnh Builder, Candidate/preview, Review, Library/export manifest, Test Suite (fixture), Runs và Quality bằng fixture tạm, F5 làm lại dữ liệu thử. Hướng dẫn bàn giao đã mô tả FR01–FR10; UI-02 review thay hướng dẫn cũ về lựa chọn tình trạng CARLA. Chưa có worker/queue thật, luồng Runs vẫn ghi nhận lượt chạy ngoài web. Minh không gọi manifest JSON mẫu là `.xosc` thật, không gọi run fixture là kết quả CARLA đã đo.

| Chặng | Minh và Codex làm gì | Vật để review với team | Cổng hoàn thành |
|---|---|---|---|
| **M0 — khóa bài toán UI** | Minh chọn persona pilot, tình huống motorcycle cut-in, một map/profile và mức demo; Codex đối chiếu PRD, biên bản, bản mock và source hiện có. Ghi riêng câu đã chốt/cần hỏi. | Bảng màn–vai trò–dữ liệu–CTA và 5 trường form đề xuất. | Minh và Quân đồng ý các màn phải có; Tài xác nhận trường nào đọc được từ catalog. |
| **M1 — mock gần hoàn thiện** | Minh mô tả tác vụ người dùng và kỳ vọng từng màn; Codex sửa mock theo một flow xuyên suốt: login → điều kiện CARLA → ghép/sync → Builder → validation/preview → review → Library/Test Suite → run/result. Dùng fixture thống nhất ID, revision, snapshot, installation và job. | Link mock chạy được, fixture, ảnh các trạng thái thường/lỗi/thiếu dữ liệu, danh sách giới hạn demo. | Từng CTA có phản hồi; không có đường đi giả thành công khi thiếu kết nối, sai profile, chưa duyệt hoặc run lỗi. |
| **M2 — Minh tự test** | Minh chạy flow test trên bản reset; ghi Pass/Fail, ảnh, bước tái hiện, mức ảnh hưởng và nhu cầu user đằng sau lỗi. Codex sửa vòng ngắn, kiểm lại case fail và regression liên quan. | Log test có ID case và ảnh/bằng chứng; bản mock sau sửa. | Case chặn demo đạt; case chưa đạt có owner và cách trình bày trung thực trong demo. |
| **M3 — review với dev** | Minh trình diễn flow 7–10 phút, hỏi Quân về auth/schema/API, Tài/Tuân về catalog, Agent, `.xosc`, runner và error. Codex chuyển comment thành quyết định UI hoặc việc kỹ thuật, cập nhật fixture/PRD khi được chốt. | Bảng đối chiếu màn → field/API → người trả lời; danh sách conflict và quyết định. | Hai luồng cùng hiểu field, trạng thái, quyền và ranh giới dữ liệu; khác biệt được phân loại sửa ngay/để sau. |
| **M4 — bàn giao và chứng minh** | Quân nối một vertical slice dữ liệu thật; Tài/Tuân cung cấp snapshot, file, run evidence. Minh chạy lại flow trên môi trường tích hợp, tách kết quả mock, XML, validation và CARLA. | Gói bàn giao ở mục 13, 3–5 run có manifest nếu môi trường đạt. | Không tuyên bố end-to-end tự động trước khi có run thật gắn đúng revision/hash. |

**Trạng thái sau lần biên tập 28/09:** đã có bản mock đủ các khu vực trong M1 ở mức fixture, biên bản gọn và flow test; Codex đã thử các thao tác ghép/sync, mismatch và Test Suite trên browser. Minh chưa tự UAT theo toàn bộ case, nhóm chưa chốt C0 và chưa nối worker/CARLA của khách. Vì vậy M2–M4 vẫn là việc cần thực hiện, không đánh dấu hoàn thành.

**Bắt đầu UAT từng màn:** UI-01 đăng nhập ghi đầy đủ input ngày 28/09, đề xuất login pilot và case U01-01–08. Mock đã bỏ chọn vai trò/prefill và có hai tài khoản fixture để Minh thử nhánh sai/đúng. Chỉ sau khi Minh duyệt UI-01 mới khóa câu chữ; các chủ đề invite, SSO, nhiều workspace và billing đang là backlog có điều kiện, không phải hứa hẹn tính năng pilot.

### Cách Minh vibecode với Codex trong mỗi vòng

1. Gửi **một flow hoặc màn**, người dùng và mục tiêu cụ thể; kèm link/ảnh UI hiện hành, nội dung cần giữ, ví dụ dữ liệu và mức ưu tiên. Nếu chưa biết lựa chọn nào tốt, nói rõ đây là giả thuyết để Codex đề xuất.
2. Nêu **bước thao tác và kết quả mong thấy**, ít nhất một nhánh lỗi: ví dụ “CARLA đang tắt hoặc version lệch thì người dùng thấy gì, làm gì tiếp”. Chỉ rõ phần nào phải phản ánh dữ liệu thật, phần nào là fixture.
3. Yêu cầu Codex trả một bản mock chạy được, ảnh hoặc đường dẫn màn đã sửa, danh sách field/trạng thái/CTA và case test tương ứng. Codex đối chiếu PRD, sửa file hiện có, kiểm browser, không phát minh trạng thái “đã chạy”.
4. Minh tự đi flow từ reset, ghi “bước X → thấy Y, muốn Z”, ảnh và mức độ chặn demo. Codex sửa theo feedback đó; chỉ mở việc tiếp theo khi flow hiện tại không còn lỗi chặn.
5. Mang bản mock và câu hỏi chưa chốt tới Quân/Tài/Tuân. Sau buổi trao đổi, gửi Codex quyết định đã được nhóm đồng ý để cập nhật UI, test và tài liệu cùng lúc.

**Mẫu yêu cầu ngắn:** “Sửa màn [tên] cho [persona] để [mục tiêu]. Đầu vào [catalog/field], trạng thái [bình thường/chờ/lỗi], CTA [hành động]. Giữ [quy tắc]. Dùng fixture có nhãn. Khi [lỗi], hiển thị [kỳ vọng]. Cập nhật flow test và cho tôi đường chạy thử.”

## 11. Quy tắc chốt UI theo nhu cầu user và tính khả thi

| Chủ đề dev có thể phản biện | Mong muốn người dùng | Cách Minh cân bằng và tiêu chí quyết định |
|---|---|---|
| Form “5 trường bắt buộc” chưa định nghĩa | Ít nhập, hiểu ngay và sinh được case có ích | Chỉ bắt buộc trường có tác dụng rõ cho một family; ưu tiên chọn từ catalog/ODD, mặc định có giải thích. Tài xác nhận dữ liệu/validation, Quân xác nhận API. Trường thiếu thì Agent hỏi lại; không thêm field chỉ để đủ số 5. |
| Đồng bộ CARLA trực tiếp mọi lúc khó, dữ liệu khách nhạy cảm | Thấy map/actor mới nhất mà không thao tác lặp | Worker gửi metadata/capability tối thiểu theo quyền cho phép; UI ghi thời điểm/hash và trạng thái stale. Nếu không được gửi topology, thử upload có chủ đích hoặc on-prem riêng. Không ghi “sync thành công” khi mới ghép mã. |
| Khách có nhiều phiên bản CARLA/map, nhóm chỉ thử một profile | Dùng trên hạ tầng của họ | UI kiểm capability, nêu mismatch và cách tiếp tục; pilot hỗ trợ một profile đã thử, không ẩn lỗi hoặc chọn đại map tương tự. Ghi nhu cầu profile khác vào backlog có số khách/ảnh hưởng. |
| Agent sinh chậm, thiếu input hoặc `.xosc` không chạy | Có tiến trình rõ và cách sửa | Job bất đồng bộ, timeout và trạng thái cần bổ sung; validation theo trường và revision. XML đúng cú pháp, preview đẹp và approval đều là cổng khác nhau; chỉ run thật mới có pass/fail theo oracle. |
| Đội muốn một nút “Run batch”; worker chỉ chạy một job/máy | Test Suite và chạy nhiều case thuận tiện | Cho chọn nhiều revision Approved để lập suite; hiển thị hàng đợi, tiến trình từng job và giới hạn một job/installation. Trong pilot có thể export/chạy từng case, không làm nút batch giả. |
| Mô hình quyền của Backend có hai gate Engineer/Tech Lead, UI nói Creator/Reviewer | Review dễ hiểu | Quân và Minh chốt mapping vai trò/quyền trước khi nối API. UI không cho tự duyệt; nếu giữ hai gate thì mock thể hiện đủ hai quyết định, nếu gộp thì Backend phải đổi và kiểm quyền lại. |
| Video, dashboard, subscription, API key tốn thời gian và dữ liệu | Muốn sản phẩm “trông đầy đủ” | Cho thấy rõ các điểm mở rộng trong roadmap hoặc nhãn chưa hỗ trợ; không đặt CTA tạo kỳ vọng chạy được. Ưu tiên một flow có evidence, tìm lại được case và lỗi rõ. Chốt mở rộng theo giá trị khách đã kiểm và chi phí đo được. |

Khi có tranh luận, Minh ghi **nhu cầu cụ thể → ràng buộc có chứng cứ → phương án pilot → ảnh hưởng nếu hoãn → người quyết định**. Nếu chưa có bằng chứng khách hàng, gọi đó là giả thuyết UX. Nếu chưa có benchmark chạy, không gọi giới hạn kỹ thuật là bất khả thi tuyệt đối. Quyết định ảnh hưởng dữ liệu hoặc security cần Tài/Quân xác nhận trước khi sửa lời hứa trên UI.

## 12. Flow test và tiêu chuẩn trình diễn

Tài liệu flow test là kịch bản Minh đi thử trước khi xin dev review. Nó có bước chính, nhánh âm, kết quả mong đợi và chỗ ghi thực tế. Tập bắt buộc: chưa có CARLA; ghép mã và sync thành công; version/map mismatch; catalog cũ/mất kết nối; form thiếu/sai dải ODD; Agent hỏi lại/timeout; sửa revision và duyệt lại; tự duyệt bị chặn; Test Suite chỉ nhận Approved; run lỗi hạ tầng/timeout; kết quả hoàn tất nhưng thiếu evidence; tìm lại đúng case/revision.

Demo cần một lời dẫn nhất quán: **mock/fixture** minh họa trải nghiệm, **validation** kiểm cấu hình, **review** là quyết định con người, **run evidence** là kết quả simulator. Nếu buổi review chỉ có mock, dừng ở manifest và màn kết quả giả có nhãn. Nếu có CARLA thật, trình đúng log/manifest và cặp version/map/run ID đã thử.

## 13. Gói giao cho Quân, Tài và Tuân

| Vật bàn giao | Người dùng nó | Mục đích |
|---|---|---|
| Mock `ui-prototype/` và hướng dẫn chạy | Quân, cả nhóm | Xem các màn, CTA, trạng thái và thứ tự thao tác; Quân nối FE theo từng vertical slice. |
| Flow test và log thử của Minh | Quân, Tài, Tuân | Tái hiện hành vi mong đợi và kiểm regression; tách lỗi UI, Agent, worker và môi trường. |
| [PRD](../product/PRD.md), [scope](../product/SCOPE_BASELINE.md) và bảng API đối chiếu | Quân, Tài, Tuân | Chốt field, quyền, version/hash và API; sửa tài liệu sau quyết định chính thức. |
| Contract/fixture C0, snapshot và `.xosc` known-good, run manifest/log đã ẩn dữ liệu | Hai luồng | Thay dữ liệu giả bằng kết quả thật và chứng minh đúng môi trường hỗ trợ. Chưa có thì ghi “chưa bàn giao”. |

Trước buổi review, Minh gửi link mock, một flow cần xem, 3–5 câu hỏi mở và giới hạn đã biết. Sau buổi review, mỗi comment phải có owner, quyết định/số liệu cần xác minh và bản UI hoặc tài liệu bị ảnh hưởng. Những thay đổi ngoài pilot để backlog, không biến mock thành lời hứa thương mại.
