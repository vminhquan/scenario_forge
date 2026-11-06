# Phạm vi Scenario Forge

> Cập nhật bàn giao 02/10/2026: luồng hiện hành là chat/plan đã xác nhận → sinh/validate → initial run → review bằng chứng → Library/regression. Xem [UI_FLOW](ui/UI_FLOW.md) và [contract sau run](../project-management/POST_RUN_REVIEW_IMPLEMENTATION.md). Nội dung chi tiết trước 01/10 bên dưới còn thứ tự review trước run và cần biên tập lại; chưa phải đặc tả nghiệm thu của flow mới.

Cập nhật 23/09/2026, theo cuộc họp ngày 22/09 với anh Mạnh.

## Bài toán và người dùng

Giúp kỹ sư tạo nhiều biến thể corner-case nhanh hơn viết tay, bảo đảm các tình huống phù hợp với phạm vi vận hành được chọn và dùng được trong CARLA.

Ba vai trò pilot: **Admin** của khách hàng cấp tài khoản và gán quyền; **Creator** tạo/sửa scenario; **Reviewer** kiểm tra và phê duyệt trước khi đưa vào bộ kiểm thử chính thức. Khách hàng và thị trường cụ thể cần được xác minh; VinFast là hướng tiếp cận, chưa phải đối tác đã xác nhận.

**Kiến trúc pilot chốt 28/09/2026:** Frontend, Backend và Agent chạy trên server tập trung của nhóm. CARLA và ScenarioRunner chạy trên máy/hạ tầng khách; nhóm cung cấp worker để khách cài gần CARLA. Worker chủ động kết nối ra Backend, đồng bộ dữ liệu được phép, nhận job và trả kết quả. Website không kết nối trực tiếp cổng CARLA của khách.

## Luồng và đầu ra

Mô tả tự nhiên + tham số → Agent sinh scenario → kiểm tra và preview → human review → library → xuất `.xosc` → chạy trong CARLA.

Đầu vào gồm ego vehicle, actor khác, map/làn/địa hình, thời tiết, tốc độ, vị trí/quỹ đạo và mô tả tình huống. Catalog lấy từ CARLA; ODD và dải tham số do nhóm/người dùng xác định từ yêu cầu vận hành. Mô tả có thể do người dùng nhập hoặc Agent đề xuất.

Đầu ra chính là file `.xosc` tương thích với CARLA/runner đã chọn, kèm cấu hình cần để chạy. Đúng cú pháp XML chưa đủ chứng minh scenario chạy được.

## Chức năng MVP

| Nhóm | Phạm vi |
|---|---|
| Dữ liệu đầu vào | Đọc catalog CARLA có phiên bản; chọn ODD, map, actor và dải tham số. Có thể dùng snapshot để sinh khi CARLA đang tắt. |
| Sinh scenario | Dùng LangGraph chuyển mô tả thành cấu hình; sinh nhiều biến thể trong ODD, giữ thông số đã khóa, giới hạn số lần thử và loại trùng. |
| Kiểm tra | Kiểm trường, đơn vị, range, map/actor và khả năng hỗ trợ của runner; báo lỗi để sửa. |
| Preview | Hiển thị vị trí, tác nhân và quỹ đạo 2D dự kiến; kết quả chạy CARLA được xem như bằng chứng riêng. |
| Review và quyền | Admin tạo tài khoản bằng email/mật khẩu, gán Creator hoặc Reviewer và theo dõi trạng thái; Creator chỉ xem bảng hàng chờ, Reviewer chọn case để xem hồ sơ cạnh bảng và approve/reject/yêu cầu sửa. Quyết định gắn với phiên bản; sửa scenario phải duyệt lại. |
| Library và export | Lưu scenario, tag, tìm/lọc, lịch sử phiên bản và tải `.xosc` được duyệt. |
| Chạy và báo cáo | Chạy được file xuất trong CARLA; có thể chạy ngoài web ở MVP. Lưu kết quả và báo cáo chất lượng cơ bản. |

Khởi đầu đề xuất một map và một family, ưu tiên thử motorcycle cut-in. Các biến thể mở rộng theo tốc độ, làn, thời tiết, vị trí và quỹ đạo trong phạm vi đã chọn; không giới hạn sản phẩm lâu dài vào một ví dụ.

## Chỉ số

| Chỉ số | Nội dung đo |
|---|---|
| Validity | Tỷ lệ scenario qua kiểm tra và tỷ lệ thực sự chạy được; báo riêng từng lớp, cả số chưa chạy/lỗi. |
| Coverage / Diversity | Mức phủ dải tham số và tổ hợp khả thi trong ODD; số case độc nhất, tỷ lệ trùng. |
| Relevance / Danger | Mức đúng yêu cầu và hợp lý theo reviewer; phân biệt nguy hiểm dự đoán với chỉ số đo từ simulation. |
| Cost / Time | Model, token, chi phí và thời gian sinh, kể cả lần lỗi/sửa; công review và thời gian chạy ghi riêng. |

ODD cần có phiên bản, đơn vị và các nhóm giá trị để tính coverage. Phủ từng tham số không đồng nghĩa phủ mọi tổ hợp. Các tỷ lệ phải kèm mẫu số; chưa đo thì ghi chưa có dữ liệu.

## Ngoài MVP

- Agent tự chạy chiến dịch, phân tích failure, mutation/closed-loop và tìm biên PASS/FAIL.
- Dashboard telemetry/sensor, preview 3D nhúng, quản trị user nâng cao (SSO, nhóm quyền tùy biến, self-service), mở rộng nhiều map/family.
- Huấn luyện model/PyTorch và mô phỏng sensor/hardware failure.

Chỉ thử trên simulation/CARLA; không xe thật, robot thật hoặc dữ liệu cá nhân thật. Function Calling/RAG và DeepEval là lựa chọn triển khai cần đánh giá, không thay thế validator, runner hay human review.
