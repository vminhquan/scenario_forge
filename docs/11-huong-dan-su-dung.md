# 11 — Hướng dẫn sử dụng

Tài liệu này hướng dẫn người dùng cuối dùng Scenario Forge theo thứ tự màn hình: đăng nhập, chọn Project, chọn nơi chạy CARLA, sinh test case, duyệt, chạy và đọc kết quả.
Chữ trong ngoặc kép là nhãn nguyên văn trên giao diện.

Nguồn code: [frontend/src/features](../frontend/src/features), [frontend/src/shared/ui/app-shell.tsx](../frontend/src/shared/ui/app-shell.tsx), [session-context.tsx](../frontend/src/shared/auth/session-context.tsx).

## 0. Bản đồ màn hình

```mermaid
flowchart LR
  A[Đăng nhập / Dùng thử] --> B[Projects]
  B --> C[Start up]
  C --> D[Test Case Builder]
  D --> E[Chi tiết phiên: duyệt]
  E --> F[Test Suite]
  F --> G[Simulator Runner]
  G --> H[Kết quả từng test case + Preview]
```

Thanh bên trái của Project có các mục: "Start up", "Tổng quan", "Test Case Builder", "Test Suite", "Simulator Runner", "Phân quyền".

## 1. Đăng nhập

### 1.1. Đăng nhập bằng tài khoản

1. Mở trang `/login`.
2. Nhập "Email".
3. Nhập "Mật khẩu".
4. Bấm "Đăng nhập".

Nếu Project đang chọn còn trong phiên, hệ thống mở "Tổng quan" của Project đó. Nếu không, hệ thống mở trang "Projects".

### 1.2. Đăng ký tài khoản

1. Trên trang đăng nhập, bấm "Đăng ký tài khoản".
2. Nhập "Họ và tên", "Email" và "Mật khẩu" (tối thiểu 12 ký tự).
3. Bấm "Gửi mã xác minh".
4. Mở email, lấy mã gồm 6 chữ số.
5. Nhập mã vào ô "Mã xác minh".
6. Bấm "Xác minh và tạo tài khoản".

Nếu không nhận được mã, bấm "Gửi lại mã" sau khi hết thời gian chờ.
Nếu hệ thống bật Google, có thể dùng nút đăng nhập Google thay cho bước 2–6.

### 1.3. Dùng thử không cần tài khoản

1. Trên trang đăng nhập, bấm "Dùng thử không cần đăng nhập".

Hệ thống tạo tài khoản khách và một Project "Sandbox dùng thử" chạy trên máy CARLA mặc định.

| Giới hạn tài khoản khách | Giá trị | Nguồn |
|---|---|---|
| Xóa dữ liệu khi không hoạt động | 7 ngày | `guest_retention_days` |
| Lượt dùng key LLM của hệ thống | 5 | `guest_llm_quota` |
| Tạo Project mới, xóa Project, thêm thành viên | Không được | `ensure_not_guest()` |
| Dùng CARLA của bạn (chế độ OWN) | Không được | `ensure_not_guest()` trong `PUT /runtime` |

Nguồn: [config.py](../backend/app/shared/config.py), [identity/dependencies.py](../backend/app/modules/identity/dependencies.py).

Để giữ dữ liệu, bấm "Đăng ký để giữ lại dữ liệu" trên banner. Đăng ký bằng email mới khi đang là khách sẽ giữ Project và test case đã tạo.

INFERENCE: lượt dùng thử đếm mỗi lần gọi agent bằng key hệ thống (`AgentCall` có `llm_source = "system"`), nên một phiên sinh có thể dùng nhiều lượt.

### 1.4. Quên mật khẩu

1. Trên trang đăng nhập, bấm "Quên mật khẩu?".
2. Nhập email, bấm "Gửi mã".
3. Nhập "Mã xác minh" và mật khẩu mới (tối thiểu 12 ký tự).
4. Bấm "Đặt lại mật khẩu".

Sau bước 4, mọi phiên đăng nhập cũ bị đăng xuất.

## 2. Chọn hoặc tạo Project

1. Bấm "Projects" trên thanh bên trái.
2. Bấm vào thẻ Project để mở.

Tạo Project mới:

1. Bấm "Tạo Project".
2. Nhập "Tên Project" và "Mô tả".
3. Bấm "Tạo Project" trong hộp thoại "Tạo Project mới".

Người tạo Project là "Quản trị viên" và có cả ba nhiệm vụ: "Tạo test case", "Duyệt test case", "Tự duyệt test case của mình".

## 3. Chọn nơi chạy CARLA (Start up)

Mở mục "Start up". Trang có hai lựa chọn: "Máy CARLA mặc định" và "CARLA của bạn".

| Lựa chọn | Dùng khi | Giới hạn |
|---|---|---|
| "Máy CARLA mặc định" | Không có máy CARLA riêng | Tối đa 10 test case mỗi phiên chạy, 5 phiên chạy mỗi người mỗi giờ, một hàng đợi chung cho mọi Project, ADS `simple` |
| "CARLA của bạn" | Có máy cài CARLA | Cần cài Scenario Forge Bridge trên máy đó |

Cảnh báo: đổi chế độ hủy các phiên chạy đang chạy hoặc đang chờ của chế độ cũ. Rời chế độ "CARLA của bạn" ngắt kết nối Bridge của Project. Sau khi đổi, danh sách bản đồ, test case, Test Suite và phiên chạy chỉ hiện dữ liệu của chế độ mới.

### 3.1. Dùng máy CARLA mặc định

1. Trong thẻ "Máy CARLA mặc định", bấm "Dùng máy mặc định".
2. Nếu hộp xác nhận hiện ra, bấm "Chuyển chế độ".

Thẻ hiện "Đang dùng" và nút "Tạo kịch bản".

### 3.2. Dùng CARLA của bạn

1. Trong thẻ "CARLA của bạn", bấm "Dùng CARLA của bạn".
2. Chọn tab "Ubuntu" hoặc "Windows" theo hệ điều hành của máy chạy CARLA.
3. Bước "Cài Bridge trên máy có CARLA": chép lệnh cài, chạy lệnh đó trên máy có CARLA.
4. Bước "Ghép máy với Project bằng mã 6 số": bấm "Tạo mã kết nối".
5. Chép lệnh `scenario-forge-bridge pair <mã> --server <địa chỉ>` hiện ra, chạy lệnh đó trên máy đã cài Bridge.
6. Chờ trang hiện "Kết nối thành công", bấm "Tiếp tục".
7. Bước "Mở CARLA và giữ Bridge chạy": mở CARLA (`./CarlaUE4.sh` trên Ubuntu, `CarlaUE4.exe -dx11` trên Windows).
8. Chờ trang hiện "Bridge online" và "CARLA đang chạy".
9. Bước "Đồng bộ dữ liệu CARLA": bấm "Đồng bộ dữ liệu CARLA".
10. Chờ đồng bộ xong. Trong lúc đồng bộ, không chạy mô phỏng khác trên CARLA.

Mã kết nối dùng một lần và có thời hạn. Mã hết hạn thì bấm "Tạo mã mới".
Bridge offline thì chạy `scenario-forge-bridge run` trên máy CARLA và để cửa sổ đó mở.

## 4. Nhập API key LLM (tùy chọn)

Bước này cần khi hệ thống không cấp API key, hoặc khi muốn dùng key riêng.
Chấm báo trên nút "Cài đặt AI" ở thanh bên trái nghĩa là bạn cần nhập key.

1. Bấm "Cài đặt AI" trên thanh bên trái.
2. Nhập "API key OpenAI" (bắt đầu bằng `sk-`).
3. Nhập "Model", hoặc bấm "Tải danh sách model" rồi chọn. Model phải hỗ trợ tool calling.
4. Bấm "Kiểm tra & lưu".

Hệ thống kiểm tra key với OpenAI trước khi lưu. Key được mã hoá khi lưu và không hiển thị lại. Bạn tự trả phí cho phần dùng trên tài khoản OpenAI.
Để xoá key, bấm "Xoá key" rồi xác nhận.

## 5. Tạo phiên sinh test case

Cần nhiệm vụ "Tạo test case".

1. Bấm "Test Case Builder" trên thanh Project.
2. Ở ô "Xe ego", chọn một xe. Xe này dùng cho mọi test case của phiên.
3. Ở mục "Bản đồ", chọn ít nhất một bản đồ.
4. Gõ mô tả vào ô "Mô tả tình huống bạn muốn test…". Mô tả nên nêu tác nhân gây sự cố và tình huống, ví dụ "Xe máy tạt đầu từ làn bên phải khi ego đi 40 km/h vào ngã tư, cách 15 m."
5. Tích một hoặc nhiều mức độ khó: "Trung bình", "Khó", "Rất khó", "Vượt người lái". Mặc định là "Rất khó".
6. (Tùy chọn) Bấm "Tùy chọn" để nhập "Tiêu đề" và "Thẻ (cách nhau bởi dấu phẩy)".
7. (Tùy chọn) Bấm "Bản đồ" để chọn "Tác nhân" và "Môi trường" riêng cho từng bản đồ. Bỏ trống thì Agent tự chọn. Bấm "Áp dụng cho tất cả bản đồ" để chép lựa chọn sang bản đồ khác.
8. Bấm nút gửi (hoặc nhấn Enter).

Không có ô nhập số lượng test case. Số test case do bảng pairwise quyết định và hiện sau khi AI đọc mô tả. Điều mô tả không nói (thời tiết, ánh sáng, dải tốc độ) được phủ theo từng cặp với hành vi và các mức độ khó đã chọn.

Sau khi gửi, hệ thống mở trang chi tiết phiên. Trang tự cập nhật trong lúc phiên ở trạng thái "Đang sinh".

## 6. Xem và duyệt test case

### 6.1. Trên trang chi tiết phiên

Cột trái hiện "Thông tin Test Case" mà phiên đã gửi. Cột phải hiện "Kịch bản đã sinh".

1. Chọn tab: "Tất cả", "Chờ duyệt", "Đã duyệt", "Không phê duyệt", "Đã loại bỏ".
2. Bấm dấu ✓ ("Phê duyệt") hoặc dấu ✗ ("Không phê duyệt") trên một test case.

Duyệt nhiều test case cùng lúc:

1. Tích ô "Chọn tất cả" hoặc tích từng test case.
2. Bấm "Phê duyệt (n)", "Không phê duyệt (n)" hoặc "Loại bỏ (n)".

Sau mỗi quyết định, toast có nút "Hoàn tác".

### 6.2. Trên trang chi tiết test case

1. Bấm tên test case để mở trang chi tiết.
2. Đọc "Thông tin kịch bản", đặc tả kiểm thử, "Kiểm chứng kịch bản (ego không phản ứng)" và "Inputs & Steps".
3. Bấm "Phê duyệt" (phím A) hoặc "Không phê duyệt" (phím R).

Phím tắt: J = test case sau, K = test case trước, E = sửa.
Khi tích "Tự chuyển tiếp", trang tự mở test case kế tiếp sau mỗi quyết định.

Bạn không thể tự duyệt test case mình tạo hoặc sửa gần nhất, trừ khi có nhiệm vụ "Tự duyệt test case của mình".

### 6.3. Sửa test case

1. Trên trang chi tiết test case, bấm "Sửa".
2. Sửa tiêu đề, mô tả, metadata, thẻ, hoặc chọn file ở "Thay tệp .xosc (không bắt buộc)".
3. Bấm "Lưu chỉnh sửa".

Cảnh báo: lưu thay đổi trên test case "Đã phê duyệt" hoặc "Không phê duyệt" đưa test case về "Chờ duyệt". Test case đó cần được phê duyệt lại.

Nếu người khác vừa lưu test case trước bạn, hệ thống từ chối lưu. Tải lại trang rồi sửa lại.

### 6.4. Loại bỏ và khôi phục

Chỉ người tạo test case làm được, khi test case chưa được đưa vào chạy.

1. Trên trang chi tiết, bấm menu ⋯.
2. Bấm "Loại bỏ test case" (khi "Chờ duyệt") hoặc "Khôi phục về Chờ duyệt" (khi "Đã loại bỏ").

## 7. Chọn test case và chạy

Màn hình "Test Suite" là danh sách mọi test case "Đã phê duyệt" của Project. Giao diện không có bước tạo hoặc đặt tên Test Suite.

Cảnh báo: test case đưa vào chạy bị khóa chỉnh sửa vĩnh viễn.

### 7.1. Tìm test case

1. Bấm "Test Suite" trên thanh Project.
2. Gõ mô tả vào ô tìm kiếm, ví dụ "xe máy tạt đầu ô tô ở ngã tư khi trời mưa".
3. (Tùy chọn) Lọc theo "Bản đồ", "Tác nhân", "Môi trường", "Mức nguy hiểm", "Thẻ", "Ngày duyệt".

### 7.2. Chạy trên máy CARLA mặc định

1. Tích các test case cần chạy (tối đa 10).
2. Bấm "Simulator Runner (n)".
3. Bấm "Chạy trên máy mặc định".
4. Bấm "Chạy" trong hộp xác nhận.

### 7.3. Chạy trên CARLA của bạn

1. Tích các test case cần chạy.
2. Bấm "Simulator Runner (n)".
3. Chọn ADS ở ô "ADS lái xe ego".
4. Bấm tên Bridge ở mục "Chạy với Scenario Forge Bridge". Bridge phải "Online".
5. Bấm "Chạy" trong hộp xác nhận.

Sau khi chạy, hệ thống mở trang phiên chạy. Test case chưa phê duyệt hoặc chưa có tệp `.xosc` bị bỏ qua và được liệt kê trên trang đó.

Tải file kịch bản: tích test case, bấm "Simulator Runner (n)", bấm "Tải ZIP toàn bộ .xosc (n)".

## 8. Đọc kết quả

### 8.1. Danh sách và chi tiết phiên chạy

1. Bấm "Simulator Runner" trên thanh Project.
2. Bấm mã phiên (dạng `SIM-0001`).

Trang tự cập nhật khi phiên chạy còn chờ hoặc đang chạy.

| Phán quyết | Ý nghĩa |
|---|---|
| "Xử lý được" | Ego không va chạm. |
| "Không xử lý được" | Ego va chạm tác nhân gây sự cố trước tiên. |
| "Không hợp lệ" | Ego va chạm vật khác trước, hoặc kịch bản kết thúc trước khi sự cố bắt đầu. Test case chưa kiểm tra được tình huống. |
| "Lỗi" / "Lỗi kịch bản" | Lần chạy gặp lỗi. Xem dòng lỗi dưới phán quyết. |

Bảng "Tỉ lệ xử lý được theo yếu tố" chia tỉ lệ "Xử lý được" theo: "Mức độ khó", "Hành vi", "Thời tiết", "Ánh sáng", "Dải tốc độ". Bảng chỉ tính test case "Xử lý được" hoặc "Không xử lý được"; bỏ qua "Không hợp lệ" và lỗi.

### 8.2. Xem lại lần chạy (Preview)

1. Trên trang phiên chạy, bấm "Xem preview" ở dòng test case.
2. Chọn tab "Thực tế (phiên chạy)" để xem lần chạy có ADS.
3. Chọn tab "Kịch bản (ego vô tri)" để xem kịch bản gốc với ego giữ làn, giữ tốc độ.
4. Bấm nút phát. Chọn "Bám ego" hoặc "Toàn cảnh".

Phím tắt: Space phát / dừng, ← → tua 1 s, cuộn chuột để phóng to.
Dòng so sánh phía trên cho biết kết quả không có ADS và kết quả với ADS.

### 8.3. Lịch sử chạy của một test case

1. Mở trang chi tiết test case.
2. Cuộn tới bảng "Lịch sử chạy".

Bảng liệt kê mọi phiên chạy có test case này, kèm va chạm / TTC và kết quả.

## 9. Quản lý thành viên (Quản trị viên)

1. Bấm "Phân quyền" trên thanh Project.
2. Bấm "Thêm thành viên".
3. Nhập "Email", chọn "Vai trò", tích "Nhiệm vụ".
4. Bấm "Thêm".

| Nhiệm vụ | Cho phép |
|---|---|
| "Tạo test case" | Tạo phiên sinh, sửa, loại bỏ test case mình tạo |
| "Duyệt test case" | Sửa, phê duyệt hoặc không phê duyệt test case người khác |
| "Tự duyệt test case của mình" | Duyệt cả test case mình tạo hoặc sửa gần nhất; cần kèm "Duyệt test case" |

Mọi thành viên xem được test case, chạy Simulator Runner và xem kết quả.

## 10. Thông báo thường gặp

| Thông báo | Nguyên nhân | Cách làm |
|---|---|---|
| "Hệ thống không cấp API key: bạn cần nhập API key OpenAI của mình trong Cài đặt AI để sinh kịch bản." | Không có key dùng được | Làm mục 4. |
| "Bạn đã tạo quá nhiều phiên chạy trên máy mặc định trong 1 giờ qua. Hãy thử lại sau." | Vượt 5 phiên chạy mỗi giờ | Chờ rồi chạy lại. |
| "Máy mặc định chạy tối đa 10 test case mỗi phiên; bạn đang chọn n." | Chọn quá 10 test case | Bỏ bớt test case. |
| "Có test case không thuộc chế độ chạy hiện tại của Project …" | Test case sinh cho chế độ chạy khác | Bỏ chọn test case đó. |
| "Chưa có Bridge – kết nối ở Start up" | Project chưa ghép Bridge | Làm mục 3.2. |
| "Trang này gặp lỗi" / "Ứng dụng vừa được cập nhật. Tải lại trang để dùng bản mới." | Ứng dụng vừa deploy bản mới | Bấm "Tải lại trang". |
