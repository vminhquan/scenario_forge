# Luồng sinh → CARLA → review → regression

Cập nhật 01/10/2026 theo yêu cầu Minh và sơ đồ gửi trong chat. Yêu cầu này thay thứ tự review trước chạy trong tài liệu cũ. Sơ đồ là đầu vào thiết kế; các ghi chú trong ảnh không phải lệnh vận hành CARLA.

## Quyết định sản phẩm

1. Creator chỉ bắt buộc nhập **mô tả và số scenario**. Catalog là điều kiện hệ thống để đề xuất map/ODD; map, ODD, tốc độ, khoảng cách và thời tiết là lựa chọn bổ sung. Agent phải nêu rõ đề xuất, lý do và hạn chế.
2. Creator trao đổi nhiều lượt: sửa tổ hợp, mở rộng/thu hẹp khoảng, khóa/mở khóa tham số. Chỉ sinh từ kế hoạch đã xác nhận, lưu ID/version/snapshot. Sửa đầu vào, kế hoạch hoặc catalog làm mất xác nhận; không thay giá trị đã khóa ngầm.
3. Sinh nháp → loại trùng theo cấu hình → kiểm điều kiện cứng → chọn một/nhiều/tất cả case đủ điều kiện → gửi CARLA. Agent vẫn có thể sinh sai; validator độc lập luôn bắt buộc. Vượt phạm vi/ngân sách cần kỹ sư quyết định ngoại lệ; lỗi cứng không được bỏ qua. Xin bổ sung SUT, tiêu chí và ngân sách ở bước chuẩn bị chạy, không biến chúng thành trường nhập bắt buộc ban đầu.
4. CARLA chạy với SUT được chọn, đúng revision/hash/map/catalog. Tổng hợp bằng chứng, kiểm tính hợp lệ khi chạy, rồi đưa case có hồ sơ hợp lệ sang reviewer. Lỗi hạ tầng được chạy lại đúng bản; lỗi scenario tạo bản sửa và kiểm/chạy lại. Thiếu bằng chứng giữ trạng thái chờ bổ sung.
5. Reviewer xem scenario **và run**, không chỉ cấu hình. Duyệt đưa revision vào Thư viện; có thể thêm bản đó vào Bộ kiểm thử. Yêu cầu sửa quay lại Creator/Agent với lý do và revision mới; từ chối giữ quyết định/lý do trong audit, không đưa vào kho bản được duyệt.
6. Thư viện và Bộ kiểm thử dùng chung scenario revision nhưng là hai khái niệm: Thư viện để tái sử dụng; Bộ kiểm thử ghim nhiều revision, mục tiêu, SUT/tiêu chí và cấu hình chạy lại. Không nhân đôi nội dung case. Case phát hiện lỗi SUT vẫn có thể được giữ cho regression.

## CARLA gửi gì cho reviewer?

| Nhóm | Dữ liệu phải nhìn thấy | Ý nghĩa |
|---|---|---|
| Truy vết | Scenario/revision/hash, plan version, run ID, phase initial/regression, map/catalog/profile, seed, SUT/version, tiêu chí/version | Biết chính xác bản và môi trường đã chạy |
| Thực thi | Queued/running/completed/infra error/scenario error/cancelled, thời gian, lỗi | Completed chưa đồng nghĩa case hợp lệ hoặc SUT đạt |
| Case hợp lệ | Valid/invalid/unknown, trigger đã xảy ra, dữ liệu đủ, ràng buộc/map/actor đúng | Quyết định run có dùng được để review không |
| Hiện tượng | Collision/near miss/no observed incident/undetermined | Mô tả quan sát; thiếu dữ liệu không được suy là an toàn |
| SUT | Pass/fail/not evaluated, theo SUT và tiêu chí đã ghim | Không suy trực tiếp từ một giá trị TTC hoặc nhãn hiện tượng |
| Bằng chứng | Log, telemetry CSV, metrics summary, collision events; video nếu worker thu được | Manifest có loại file, đường truy cập, hash và liên kết đúng run |
| KPI | Va chạm, khoảng cách min (m), TTC min (s), DRAC (m/s²), trigger, thời lượng | Hiển thị đơn vị và nguồn; ngưỡng near miss cần kỹ sư chốt/version |

**Đã quan sát trong repo:** telemetry và resolver xuất `telemetry.csv`, `metrics_summary.json`, `collisions.json`. Metrics có `collision`, `num_collisions`, `min_distance_m`, `min_ttc_s`, `max_drac_m_s2`, `is_critical`, `is_fair`, `is_avoidable`… Batch runner phân loại COLLISION / NEAR-MISS / PASS / lỗi thực thi và đối chiếu kỳ vọng riêng. Chữ PASS của batch là phân loại hiện tại; không tự coi là chứng nhận SUT đạt mọi tiêu chí. Các file này là khả năng code, không chứng minh mọi run đã thu đủ bằng chứng hay video.

**Khoảng trống đã kiểm:** backend simulation service chặn chạy trước APPROVED; review route duyệt rồi mới queue. Client worker tồn tại nhưng chưa có dispatch hoàn chỉnh trong queue. Callback nhận JSON metrics, chưa nhận/lưu manifest bộ file. Frontend Runs lấy `/simulation-runs`, nhưng có log trình bày mẫu và đọc `min_ttc`/`ttc` thay vì `min_ttc_s`. UI nhập lại kết quả ngoài web là kênh bổ sung provenance; không phải thử nghiệm đường thật. Cả run trên worker và hồ sơ nhập ngoài đều là lượt mô phỏng; so với phép đo đời thực là màn riêng.

## Thứ tự triển khai và nghiệm thu

Các chủ trì dưới đây theo phân công hiện có; chưa là cam kết thời hạn mới. Không mở rộng file/backend thật bằng cách giả nối dữ liệu UI.

| ID | Việc nhỏ / đầu ra | Phụ thuộc | Phụ trách | Tiêu chí đạt | Trạng thái |
|---|---|---|---|---|---|
| F01 | Chốt flow và contract bốn kết luận + evidence manifest | — | Minh, Quân, Tài, Tuân | Không trộn completed/case valid/SUT pass/approved | Đã ghi phương án, chờ nhóm xác nhận contract thật |
| F02 | UI prompt/count, đề xuất tổ hợp và chat/locks/version | F01 | Minh; AI Tuân–Tài | Sửa plan phải xác nhận lại; sinh đúng version | Đã triển khai/kiểm chứng UI mock; lưu bản chốt trong trình duyệt theo tài khoản và tải JSON |
| F03 | Agent planner có catalog/ODD và lý do lựa chọn | F02 | Tuân, Tài | Không chọn map ngoài snapshot; giữ locks qua nhiều lượt | Chưa nối LLM; DeepEval/học dài hạn là giai đoạn sau |
| F04 | Validator/dedup và bulk gửi CARLA | F01–03 | Quân, Tài | Chặn duplicate/lỗi cứng/stale; không cần review trước | Đã kiểm chứng UI mock; backend cần đổi |
| F05 | Job lifecycle, budget/exception, idempotency và dispatch worker | F04 | Tài, Quân | Retry không nhân job, callback đúng job/tenant/revision | UI có gate ngân sách/lý do ngoại lệ; dispatch/idempotency server chưa tích hợp |
| F06 | Results CARLA và evidence summary/detail | F05 | Minh, Quân, Tài | Case validity/hiện tượng/SUT riêng; nguồn KPI/hash/artifact đúng | Đã kiểm chứng UI mock; worker cần contract |
| F07 | Reviewer nhận bằng chứng; approve/change/reject/audit | F06 | Minh, Quân | Không approve run thiếu/stale evidence; giữ fail SUT hữu ích | Đã kiểm chứng UI mock; backend cần state migration |
| F08 | Library approved revisions + regression suite/run lại | F07 | Minh, Quân | Suite ghim revision; run mới không ghi đè evidence/decision cũ | Đã kiểm chứng UI mock; persistence Backend cần bổ sung |
| F09 | Nhập hồ sơ chạy ngoài web có provenance | F06 | Minh, Quân | Không ghi kết quả thực địa thành worker CARLA run | UI có form và danh sách nhập ngoài với provenance riêng; upload/connector chưa tích hợp |
| F10 | UI chuẩn bị mapping vật lý và nghiên cứu | F01 | Minh, Tài, Tuân | Thiếu dữ liệu phải hiện chưa đối chiếu; không tự công bố độ khớp | UI có hồ sơ mục tiêu/dataset/run/hệ quy chiếu/thời gian/động học/SUT/KPI/giới hạn; chưa đo sai lệch |
| F11 | Tích hợp state machine/API/migration | F03–09 | Quân + Tuân/Tài | Creator/reviewer có RBAC; run/revision/audit lưu bền | Chưa thực hiện trong task UI |
| F12 | E2E trên worker/CARLA thật | F11 | Tài + nhóm | Một case SUT fail vẫn được approve vào suite; replay đúng bản | Chưa chạy CARLA thật |

## Mapping CARLA với đời thực

Nên làm **màn chuẩn bị nghiên cứu** ngay để kỹ sư biết cần cung cấp gì; chưa làm nút kết luận tương đương hoặc nút triển khai thử nghiệm ngoài đường. Màn cần ghi mục tiêu thực tế, tốc độ/gia tốc, vị trí/quỹ đạo và điều kiện bắt đầu; map/hệ tọa độ/đơn vị, hướng/làn, khoảng cách ego–actor; thời gian/tần số lấy mẫu, actor/xe máy, SUT/version/latency/sensor và định nghĩa KPI.

Một thí nghiệm phải ghim dataset và run, lưu biến đổi thời gian/tọa độ, đồng bộ trigger, rồi so quỹ đạo, phản ứng SUT và KPI. Ghi sai lệch có đơn vị, chất lượng alignment, vùng thiếu dữ liệu và ngưỡng do kỹ sư chốt. Các giới hạn map, mô hình xe máy, động học, cảm biến và độ trễ hiện chưa có profile hiệu chuẩn được nhóm ký; UI chỉ ghi nhận dữ liệu/giới hạn, không tự đặt kết luận. Trajectory/telemetry đã có một số hàm hỗ trợ; chưa có pipeline đối chiếu đời thực đã nghiệm thu.

## Phạm vi kết quả của lượt này

UI prototype là bề mặt Minh đang review và là đích triển khai trong lượt này. Frontend tích hợp, Backend, Agent và worker giữ code hiện có; các hạng mục tích hợp phía trên được ghi rõ để không coi mock là năng lực chạy thật. F5 reset scenario/run và kế hoạch đang soạn; các version plan đã xác nhận có bản ghi lưu trong trình duyệt theo tài khoản demo và tải JSON. Lưu plan server và quyền theo project phải thực hiện ở Backend.

Đã kiểm chứng: **21/21 model tests**, **30/30 kiểm tra workflow browser** ở 1280×800 và 1440×900 với ví dụ 100 case, **36/36 hồi quy Admin/project**, JS syntax và diff check. Workflow kiểm locks/xác nhận lại/lưu plan, điều kiện cứng và ngoại lệ ngân sách, run thiếu bằng chứng/invalid/infra không vào Review, sửa cùng run, duyệt case SUT fail, ghim suite r1, run đã review không bị ghi đè, regression giữ approval, sửa tạo r2 và từ chối/audit. Report và ảnh QA (chỉ lưu local: `../product/ui/.qa-workflow/REPORT.md`; chạy lại bằng browser tests trong repo). Python suite hiện thử được 15 mục discovery: 3 passed, 12 import errors vì thiếu `pydantic_settings`, `pytest`, `fastapi`, `qdrant_client`; không có conda trong PATH. Không báo 74 tests passed hoặc CARLA run thành công.

Profile môi trường cần nhóm chốt trước tích hợp: handbook nêu CARLA 0.9.15, registry hiện nêu 0.9.16; UI dùng fixture 0.9.15. Không coi fixture là kết quả kiểm tương thích phiên bản thật.
