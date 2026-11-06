# Đề xuất dự án: Scenario Forge RAV-03

Ngày cập nhật: 23/09/2026

## 1. Tóm tắt đề xuất

Scenario Forge RAV-03 là công cụ hỗ trợ kỹ sư kiểm thử ADAS tạo và quản lý các scenario mô phỏng trong CARLA. Từ một mô tả tình huống và phạm vi vận hành (ODD) đã chọn, công cụ đề xuất cấu hình có cấu trúc, sinh các biến thể có kiểm soát, kiểm tra trước khi xuất và đưa qua bước duyệt của kỹ sư.

Đề xuất này tập trung vào năng lực tạo bộ case dùng được: file `.xosc` của phiên bản được duyệt, đi kèm cấu hình cần để chạy và kết quả thực tế khi file được chạy trong CARLA. Bản MVP khởi đầu bằng một map và một family, ưu tiên motorcycle cut-in, để kiểm chứng luồng xuyên suốt trước khi mở rộng sang các tình huống khác.

## 2. Vì sao dự án cần thiết

Kiểm thử ADAS cần khảo sát nhiều biến thể của cùng một tương tác giao thông. Chỉ cần thay đổi vận tốc, làn, vị trí xuất hiện, quỹ đạo hoặc thời tiết đã có thể tạo ra nhiều tình huống cần xem xét. Viết tay từng case khiến việc giữ đơn vị, dải tham số, điều kiện map và actor trở nên tốn công; đội ngũ cũng khó biết một case được tạo cho ODD nào, đã được ai duyệt và có chạy được trên runner hay chưa.

CARLA cung cấp môi trường mô phỏng, nhưng dự án vẫn cần một lớp tổ chức giữa ý tưởng của kỹ sư và file chạy được. Lớp này cần đọc được catalog khả năng của CARLA, nêu lỗi ngay tại cấu hình, giữ lịch sử phiên bản và đưa người duyệt vào trước khi case trở thành một phần của bộ kiểm thử chính thức.

Giá trị cần kiểm chứng ở MVP là giảm công tạo case thủ công và tăng số biến thể hợp lệ, đa dạng, phù hợp yêu cầu trong ODD đã xác định.

## 3. Khoảng trống mà dự án muốn giải quyết

Hiện nay, mô tả tự nhiên của tình huống thường phải được chuyển thành nhiều tham số kỹ thuật trước khi chạy. Nếu không có khung ODD rõ ràng, Agent hoặc người dùng có thể tạo ra case vượt dải mục tiêu; nếu không kiểm tra tương thích, file có thể đúng XML nhưng không chạy được trong runner đã chọn. Nếu không quản lý phiên bản và review, nhóm có thể dùng nhầm cấu hình đã sửa hoặc không biết lý do case được chấp nhận.

Scenario Forge giải quyết các khoảng trống trên bằng cách dùng ODD làm phạm vi, catalog CARLA làm nguồn khả năng, validator làm cổng kỹ thuật và Reviewer làm cổng quyết định. Library lưu bản đã duyệt để người dùng tìm, tải và chạy lại theo cùng gói cấu hình.

### Điểm khác biệt đề xuất (USP)

Giá trị khác biệt mà Scenario Forge hướng tới là kết hợp ba lớp trong một luồng: sinh nhiều biến thể từ mô tả tự nhiên nhưng bị ràng buộc bởi catalog và ODD có phiên bản, tham số khóa được giữ nguyên; phê duyệt của con người gắn với từng phiên bản scenario; và gói `.xosc` có cấu hình, phiên bản map/catalog/ODD/runner để chạy lại và truy vết. Đây là giá trị đề xuất cho pilot, chưa phải khẳng định về tính duy nhất trên thị trường.

## 4. Ý tưởng và luồng sử dụng

Creator chọn snapshot catalog CARLA có phiên bản, map, ego vehicle, actor, thời tiết và ODD. ODD do nhóm hoặc người dùng xác định, gồm đơn vị, dải giá trị và các tổ hợp hợp lệ; catalog không tự quyết định phạm vi vận hành. Creator nhập mô tả tình huống, mục tiêu và các tham số cần giữ cố định.

Agent LangGraph chuyển đầu vào thành cấu hình theo mẫu, hỏi lại khi thiếu thông tin cần thiết và có thể tạo nhiều biến thể trong ODD. Hệ thống giới hạn số case và số lần thử, giữ tham số đã khóa và loại case trùng. Validator kiểm tra trường bắt buộc, kiểu dữ liệu, đơn vị, dải, map, actor, vị trí, quỹ đạo và phần tính năng OpenSCENARIO mà runner đã chọn hỗ trợ. Lỗi chỉ rõ nguyên nhân và trường cần sửa.

Khi cấu hình hợp lệ, Creator xem preview 2D của map/làn, actor, vị trí và quỹ đạo dự kiến. Preview không phải kết quả chạy CARLA. Creator gửi một phiên bản cho Reviewer; Reviewer xem cấu hình, preview và kết quả kiểm tra, rồi duyệt, từ chối hoặc yêu cầu sửa kèm lý do. Sửa nội dung sau khi duyệt tạo phiên bản mới và phải được duyệt lại.

Library lưu scenario, tag, ODD, trạng thái, lịch sử phiên bản và quyết định review. Chỉ bản được duyệt mới được đưa vào bộ kiểm thử chính thức hoặc tải `.xosc`. File xuất kèm map/catalog/ODD/runner version và cấu hình chạy; nhóm chạy file trong CARLA, lưu trạng thái thành công, lỗi scenario và lỗi hạ tầng tách biệt.

## 5. Phạm vi MVP

MVP gồm một map CARLA và family motorcycle cut-in làm điểm bắt đầu. Các biến thể có thể thay đổi tốc độ, làn, thời tiết, vị trí hoặc quỹ đạo khi những giá trị đó nằm trong ODD đã chọn. Phạm vi chức năng gồm login tối thiểu với hai vai trò Creator/Reviewer, catalog snapshot có phiên bản, tạo/sửa/sinh scenario, kiểm tra, preview 2D, review theo phiên bản, library, export `.xosc` và ghi kết quả chạy CARLA.

Đầu ra MVP là scenario được duyệt và file `.xosc` tương thích với runner đã chọn, cùng cấu hình cần để tái chạy. Việc chứng minh thực thi dựa trên lần chạy CARLA của file xuất. Một file đúng syntax, preview hiển thị được hoặc cấu hình chưa chạy không đủ để xem là scenario đã thực thi thành công.

## 6. Vai trò của AI

AI/LLM là trợ lý dựng cấu hình. Nó có thể diễn giải mô tả, đề xuất tham số trong dải được phép, đặt câu hỏi khi đầu vào thiếu và sinh các biến thể từ cùng một case. Agent giữ nguyên đầu vào để Creator sửa hoặc yêu cầu sinh lại khi kết quả không hợp lệ.

AI không tự đặt ODD, không tự quyết định tính hợp lệ cuối cùng, không tự duyệt case và không thay thế kết quả của CARLA. Validator kiểm tra các điều kiện kỹ thuật; Reviewer xác nhận tính phù hợp với mục tiêu kiểm thử. Sự phân vai này giúp các đề xuất của model vẫn được truy vết và kiểm soát bằng cấu hình, quy tắc và quyết định của con người.

## 7. Kết quả và tiêu chí đánh giá

MVP được kiểm chứng bằng khả năng đi hết luồng từ mô tả đến file chạy: có thể sinh cấu hình, sửa lỗi, gửi review, xuất đúng phiên bản đã duyệt và chạy file xuất trong CARLA. Báo cáo phải phân biệt tỷ lệ qua kiểm tra tĩnh với tỷ lệ thực sự chạy được, đồng thời ghi riêng lỗi scenario, lỗi hạ tầng và số case chưa chạy.

| Khía cạnh | Nội dung đo |
|---|---|
| Validity | Case qua kiểm tra tĩnh; case chạy được trong CARLA; lỗi theo từng lớp. |
| Coverage / Diversity | Số case độc nhất, tỷ lệ trùng, mức phủ dải và tổ hợp khả thi của ODD. |
| Relevance / Danger | Đánh giá của Reviewer về mức phù hợp và nguy hiểm dự kiến; kết quả simulation ghi riêng. |
| Cost / Time | Model, token, chi phí và thời gian sinh; công review và thời gian chạy. |

Mỗi tỷ lệ có mẫu số; khoản chưa đo được ghi “Chưa có dữ liệu”. Phủ một dải riêng lẻ không được diễn giải là đã phủ toàn bộ tổ hợp trong ODD.

## 8. Giá trị dự kiến

Với kỹ sư kiểm thử, công cụ đề xuất một nơi để chuyển yêu cầu thành nhiều case có cấu trúc, thay vì theo dõi rời rạc các file và tham số. Với Reviewer, quyết định gắn vào đúng phiên bản giúp việc kiểm tra dễ truy vết hơn. Với nhóm phát triển, catalog có phiên bản, ODD và gói cấu hình chạy tạo cơ sở để đo chất lượng case, tái sử dụng scenario và mở rộng sau khi luồng đầu tiên hoạt động.

Các giá trị này là giả thuyết cần được kiểm tra bằng lượt chạy và phản hồi người dùng. Dự án không tuyên bố ưu thế đã được chứng minh trước khi có số liệu từ ODD, bộ case và môi trường CARLA xác định.

## 9. Giới hạn áp dụng

MVP chỉ dùng simulation/CARLA, không thử trên xe thật, robot thật hoặc dữ liệu cá nhân thật. MVP không bao gồm Agent tự chạy chiến dịch, phân tích failure, mutation/closed-loop, tìm biên PASS/FAIL, huấn luyện model, telemetry/sensor dashboard, preview 3D nhúng hoặc quản trị người dùng đầy đủ. Nhiều map và nhiều family được xem xét sau khi luồng đầu tiên được kiểm chứng.

Kết quả CARLA được diễn giải trong phạm vi map, catalog, ODD, runner và cấu hình đã công bố.

## 10. Đề xuất pilot với người dùng

Một pilot đề xuất bắt đầu từ một kỹ sư Creator và một Reviewer, cùng thống nhất map, family motorcycle cut-in, ODD, dải tham số, runner và tiêu chí đánh giá case. Nhóm cung cấp một số mô tả tình huống tiêu biểu cùng những tham số phải giữ cố định; Scenario Forge trả các cấu hình, preview, lỗi kiểm tra và file xuất để hai vai trò đi hết quy trình.

Phản hồi cần tập trung vào việc ODD có dễ chọn không, câu hỏi của Agent có đủ để làm rõ yêu cầu không, lỗi validator có giúp sửa nhanh không, review có đủ thông tin để quyết định không và gói `.xosc` có chạy được trong môi trường đã chọn không. Các nhận xét này, cùng số liệu validity, coverage, relevance và cost/time, sẽ xác định phần cần cải tiến ở các sprint sau.

## 11. Lộ trình dự kiến

| Sprint | Thời gian | Kết quả dự kiến |
|---|---|---|
| S1 | 17/09–23/09 | Định hướng sản phẩm và chốt phạm vi. |
| S2 | 24/09–27/09 | MVP xuyên suốt từ nhập mô tả đến xuất và chạy CARLA. |
| S3 | 28/09–04/10 | Hoàn thiện sản phẩm, UI/UX, tài liệu, AI và CARLA; đo chất lượng. |
| S4 | 05/10–18/10 | Người dùng trải nghiệm, phản hồi và cải tiến. |
| S5 | 19/10–25/10 | Hoàn thiện slide, demo và tài liệu pitching. |
