# Scenario Forge RAV-03 — Product Brief

Phiên bản 1.0 · Ngày cập nhật: 23/09/2026

## 1. Mục đích sản phẩm

Scenario Forge giúp kỹ sư kiểm thử ADAS tạo nhanh các biến thể corner-case trong phạm vi vận hành đã chọn (ODD), thay cho việc dựng từng case bằng tay. Sản phẩm chuyển mô tả tự nhiên và các tham số có kiểm soát thành scenario có cấu trúc, để kỹ sư kiểm tra, duyệt, xuất `.xosc` và chạy trong CARLA.

Mục tiêu của MVP là hoàn thành một luồng có thể kiểm chứng: **nhập → sinh → kiểm tra/preview → review → xuất → chạy CARLA**. XML đúng cú pháp hoặc preview 2D chỉ là bằng chứng trung gian; file xuất cần được chạy trong môi trường CARLA đã chọn.

## 2. Người dùng mục tiêu

| Vai trò | Nhu cầu chính |
|---|---|
| Creator — kỹ sư tạo case | Chọn ODD và catalog CARLA, mô tả tình huống, khóa tham số cần giữ, sinh biến thể, sửa lỗi và gửi duyệt. |
| Reviewer — kỹ sư phê duyệt | Xem đúng phiên bản cấu hình, preview và kết quả kiểm tra; duyệt, từ chối hoặc yêu cầu sửa trước khi case vào bộ kiểm thử. |

Sản phẩm hướng tới nhóm kiểm thử mô phỏng ADAS. Khách hàng, thị trường và nhu cầu cụ thể, gồm khả năng tiếp cận VinFast, sẽ được xác minh qua trao đổi với người dùng; chưa được coi là quan hệ hợp tác đã chốt.

## 3. Vấn đề cần giải quyết

Một tình huống giao thông có thể thay đổi theo map, làn đường, actor, thời tiết, tốc độ, vị trí và quỹ đạo. Khi kỹ sư tạo từng biến thể thủ công, công sức tăng nhanh, các dải tham số dễ không nhất quán và case dễ vượt ra ngoài phạm vi vận hành cần khảo sát. Sau khi tạo, case còn cần được kiểm tra theo catalog/runner, duyệt theo phiên bản và lưu lại để nhóm tìm, tải và chạy lại.

Scenario Forge đề xuất đưa các bước này vào cùng một quy trình: ODD làm khung cho phép, catalog CARLA mô tả khả năng có sẵn, Agent hỗ trợ dựng cấu hình, còn kiểm tra tự động và Reviewer kiểm soát chất lượng trước khi xuất.

## 4. Mục tiêu của MVP

| Mốc chức năng | Kết quả cần có |
|---|---|
| Chuẩn bị phạm vi | Catalog CARLA có phiên bản; ODD có đơn vị, dải và tổ hợp hợp lệ; có thể dùng snapshot khi CARLA đang tắt. |
| Tạo và kiểm tra | Agent LangGraph sinh nhiều cấu hình theo mô tả; giữ tham số khóa, giới hạn số case/lần thử và loại trùng. |
| Review và sử dụng lại | Creator gửi phiên bản; Reviewer ra quyết định có lý do; library lưu tag, lịch sử, `.xosc` được duyệt và cấu hình chạy. |
| Chứng minh thực thi | File xuất chạy được trong CARLA/runner đã chọn; kết quả, lỗi scenario và lỗi hạ tầng được ghi riêng. |

MVP bắt đầu với một map và một family, ưu tiên motorcycle cut-in. Đây là case đầu tiên để kiểm chứng luồng, không phải giới hạn dài hạn của sản phẩm.

## 5. Phạm vi sản phẩm

Người dùng chọn snapshot catalog, map, ego vehicle, actor, thời tiết, ODD và dải tham số, rồi nhập mô tả hoặc chọn gợi ý. Agent hỏi lại khi thiếu thông tin cần thiết và sinh cấu hình theo mẫu cùng các biến thể trong ODD. Hệ thống kiểm tra schema, trường bắt buộc, đơn vị, range, map, actor, vị trí/quỹ đạo và phần `.xosc` mà runner hỗ trợ. Lỗi phải nêu rõ trường cần sửa.

Creator xem preview 2D dự kiến từ chính cấu hình sẽ xuất; preview luôn được gắn nhãn chưa chạy CARLA. Creator lưu nháp hoặc gửi một phiên bản hợp lệ cho Reviewer. Bản được duyệt được tìm/lọc theo tag, tình huống, ODD và trạng thái; người có quyền tải đúng `.xosc` cùng map/catalog/ODD/runner version và cấu hình cần để chạy. Sửa bản đã duyệt tạo phiên bản mới và phải review lại.

### Giới hạn MVP

MVP chỉ chạy trong simulation/CARLA; không dùng xe thật, robot thật hoặc dữ liệu cá nhân thật. Tự chạy chiến dịch, phân tích failure, mutation hoặc closed-loop, tìm biên PASS/FAIL, huấn luyện model, preview 3D nhúng, dashboard telemetry/sensor và mở rộng nhiều map/family thuộc giai đoạn sau. Function Calling, RAG hoặc DeepEval có thể được đánh giá như lựa chọn hỗ trợ, nhưng không thay thế validator, runner hoặc human review.

## 6. Chỉ số đánh giá

| Khía cạnh | Cách ghi nhận |
|---|---|
| Validity | Tỷ lệ qua kiểm tra tĩnh và tỷ lệ thực sự chạy được trong CARLA; ghi riêng số chưa chạy, lỗi scenario và lỗi hạ tầng. |
| Coverage / Diversity | Số case độc nhất, tỷ lệ trùng và mức phủ dải/tổ hợp khả thi của ODD đã định nghĩa. |
| Relevance / Danger | Reviewer đánh giá mức phù hợp và nguy hiểm dự kiến; dữ liệu simulation được ghi thành chỉ số riêng. |
| Cost / Time | Model, token, chi phí và thời gian sinh, gồm lần lỗi/sửa; công review và thời gian chạy CARLA ghi riêng. |

Mọi tỷ lệ cần có mẫu số. Khi chưa đo, báo cáo ghi “Chưa có dữ liệu”; độ phủ từng tham số không được diễn giải thành phủ toàn bộ tổ hợp.

## 7. Lịch sử phiên bản

| Phiên bản | Ngày | Nội dung |
|---|---|---|
| 0.3 | 20/09/2026 | Bản Brief theo hướng nguồn dữ liệu, SUT và so sánh kiểm thử. |
| Bản gọn | 23/09/2026 | Cập nhật theo scope ODD, sinh scenario, review, export và chạy CARLA. |
| 1.0 | 23/09/2026 | Mở rộng Brief theo cấu trúc hiện hành, giữ phạm vi MVP đã chốt. |
