# Hướng dẫn sử dụng Scenario Forge

Cập nhật 02/10/2026. Luồng hiện hành: **chốt kế hoạch với Agent → sinh → kiểm tra trước chạy → CARLA → review bằng chứng → thư viện/regression**. [Sơ đồ](ui/UI_FLOW.md) · [Kế hoạch và contract](../project-management/POST_RUN_REVIEW_IMPLEMENTATION.md).

Bản UI tương tác dùng fixture trong trình duyệt; chat chưa nối LLM, hàng đợi chưa dispatch worker và kết quả nhập thử không phải bằng chứng CARLA thật. F5 khôi phục scenario/run và kế hoạch đang soạn; version plan đã xác nhận, tài khoản/dự án và phiên đăng nhập có cơ chế lưu riêng. Word hướng dẫn ngày 30/09 chưa được đồng bộ; dùng Markdown này cho luồng mới.

## 1. Đăng nhập và chuẩn bị

1. Đăng nhập bằng tài khoản được Admin cấp. Admin quản lý tài khoản/dự án; Creator lập kế hoạch và gửi case; Reviewer quyết định giữ case trên bằng chứng.
2. Chọn **Dùng dữ liệu mặc định** trong Tạo scenario để thử ngay; Cài đặt hiển thị cùng chế độ. Muốn dùng dữ liệu CARLA của mình, mở Cài đặt để ghép worker, kiểm CARLA và đồng bộ catalog.
3. Hồ sơ demo dùng sẵn hệ thống lái **SUT demo 1.2** và bộ tiêu chí **KPI demo v1**. Creator không cần nhập lại ở bước sinh/gửi chạy. Cấu hình thật và giới hạn subscription thuộc tích hợp sau, chưa được triển khai ở bản UI này.

## 2. Creator chốt kế hoạch với Agent

1. Nhập mô tả mục tiêu và số scenario rồi gửi cho Agent, hoặc nhắn trực tiếp “Sinh 8 scenario xe máy cắt đầu ô tô” trong khung chat. Map/ODD và dải giá trị là tùy chọn; hai nhóm cơ bản luôn hiện, nhóm nâng cao theo map.
2. Agent trả lời trong hội thoại bằng danh sách ODD: Map, Tầm nhìn, Ánh sáng, Tốc độ ego, Tác nhân và Hành vi. Mở phân bổ tổ hợp hoặc chi tiết kế hoạch khi cần.
3. Nhắn “chỉ Town04, mưa và sương mù, ban đêm, tốc độ 20–40” để sửa đề xuất; “khóa tốc độ” để giữ dải và “mở khóa tốc độ” trước khi đổi. Enter gửi, Shift+Enter xuống dòng. Yêu cầu chưa hiểu hoặc không áp dụng được có phản hồi cụ thể trong chat.
4. Bấm **Xác nhận và sinh N scenario** sau khi thống nhất. Không có bước bấm Sinh riêng. Thay mô tả, số lượng, catalog hoặc kế hoạch cần xác nhận lại. Sinh luôn ghim ID/version/snapshot của bản đã chốt. Các version đã chốt lưu trong trình duyệt theo tài khoản demo và có tải JSON; chưa là lưu trữ server.
5. Agent báo số đã sinh, hợp lệ, trùng và cần sửa trong chat. Bảng kết quả tách các trạng thái này. Agent không bảo đảm mọi case đúng; validator vẫn kiểm độc lập. Số case hợp lệ thiếu so với mục tiêu phải hiển thị để bổ sung, không báo đã đủ theo số dòng sinh.

## 3. Kiểm tra và gửi CARLA

1. Mở ID case để xem cấu hình, ràng buộc, map/ODD và nguồn plan. Case trùng hoặc lỗi cứng không được chọn để chạy.
2. Sửa cấu hình cần lưu revision và kiểm lại. Revision cũ cùng bằng chứng/quyết định giữ trong lịch sử.
3. Chọn một case hoặc tất cả kết quả hợp lệ rồi bấm **Gửi chạy demo** (mặc định) / **Gửi CARLA** (catalog đồng bộ). Không hỏi lại ngân sách hay SUT/tiêu chí; case không gửi được có lý do và bước cần làm.
4. Mở Kết quả chạy, bấm **Nhận kết quả demo** để lấy hồ sơ mẫu từ dữ liệu mặc định; không cần điền biểu mẫu kết quả. Log/KPI hiển thị rõ là fixture. Hồ sơ catalog đồng bộ hoặc nhập ngoài vẫn có biểu mẫu bổ sung khi cần. Hàng đợi UI chưa dispatch worker thật; tích hợp thật phải chạy đúng revision/hash và trả manifest artifact. Reviewer chỉ nhận sau bước chạy và đủ hồ sơ.

## 4. Đọc kết quả chạy

1. Mở Kết quả CARLA để xem lượt chạy đầu và regression. Chọn đúng run, scenario revision, SUT và bộ tiêu chí.
2. Đọc riêng trạng thái thực thi, tính hợp lệ của case, hiện tượng va chạm và kết luận SUT. Hoàn tất runner chưa đồng nghĩa SUT đạt; không tai nạn chưa đồng nghĩa đạt mọi tiêu chí.
3. Kiểm log/telemetry/metrics/collision events, đơn vị KPI và nguồn ngưỡng. Video chỉ có khi worker thu được; thiếu video không được thay bằng chuyển động giả rồi coi là run thật.
4. Lỗi hạ tầng cần chạy lại cùng cấu hình; lỗi scenario cần bản sửa và chạy lại; thiếu bằng chứng giữ chưa đánh giá. Run hợp lệ đủ hồ sơ mới đưa sang reviewer.
5. Dùng Import ngoài hệ thống để nhập hồ sơ từ runner bên ngoài với nguồn rõ ràng. Đây là kết quả mô phỏng được nhập lại, không phải phép đo trên đường thật. Không ghi nguồn nhập thành callback worker đã xác minh.

## 5. Review bằng chứng và giữ case

1. Reviewer mở hàng chờ, đọc scenario và run cùng revision/hash. Kiểm lý do case hợp lệ, SUT/criteria, KPI và artifact.
2. Chọn Duyệt, Yêu cầu sửa hoặc Từ chối. Yêu cầu sửa/từ chối phải có lý do. Không tự duyệt case của mình.
3. Duyệt đưa revision vào Thư viện; chọn thêm vào Bộ kiểm thử khi phù hợp. Case làm SUT không đạt vẫn có thể được duyệt để phát hiện hồi quy sau này.
4. Yêu cầu sửa trả về Creator/Agent: tạo revision mới, sửa kế hoạch/cấu hình, kiểm và chạy CARLA lại. Không dùng run cũ để duyệt revision mới.
5. Từ chối loại khỏi kho bản được duyệt; quyết định và lý do còn trong hồ sơ/audit. Không xóa vĩnh viễn lịch sử.

## 6. Thư viện và Bộ kiểm thử

1. Tìm bản được duyệt trong Thư viện. Lịch sử chứa quyết định và nguồn case/run.
2. Tạo Bộ kiểm thử theo mục tiêu; thêm các revision đã duyệt. Bộ kiểm thử ghim revision, SUT/tiêu chí/cấu hình và tham chiếu bằng chứng.
3. Chạy lại để so SUT/version hoặc đối chiếu tiêu chí. Lưu run mới; không ghi đè run đầu, revision hoặc quyết định review.
4. Đọc Chất lượng với mẫu số và phạm vi dữ liệu cụ thể. Số case lớn không tự chứng minh coverage hay an toàn.

## 7. Đối chiếu thực tế

1. Mở màn nghiên cứu và ghi hồ sơ mục tiêu, dataset, run CARLA, tốc độ/gia tốc/quỹ đạo/điều kiện bắt đầu; map/hệ quy chiếu/hướng/làn/ego–actor. Lưu hồ sơ cho phiên demo.
2. Cùng kỹ sư thống nhất biến đổi thời gian/tọa độ, actor/xe máy, SUT/version, cảm biến/độ trễ và định nghĩa KPI.
3. Khi có dữ liệu đủ, tái dựng một case và so quỹ đạo, trigger, phản ứng SUT, KPI; ghi sai lệch có đơn vị và giới hạn phép đo.
4. Khi thiếu alignment/dữ liệu/hiệu chuẩn, giữ Chưa đối chiếu. Prototype là nơi chuẩn bị nghiên cứu, chưa tính mức tương đương CARLA–đời thực.