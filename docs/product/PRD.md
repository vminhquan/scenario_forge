# Scenario Forge RAV-03

> Cập nhật bàn giao 02/10/2026: luồng hiện hành là chat/plan đã xác nhận → sinh/validate → initial run → review bằng chứng → Library/regression. Xem [UI_FLOW](ui/UI_FLOW.md) và [contract sau run](../project-management/POST_RUN_REVIEW_IMPLEMENTATION.md). Nội dung chi tiết trước 01/10 bên dưới còn thứ tự review trước run và cần biên tập lại; chưa phải đặc tả nghiệm thu của flow mới.

## Tài liệu yêu cầu sản phẩm

Phiên bản 1.0 · cập nhật UI 30/09/2026 · Nhóm P-065

Tài liệu mô tả hành vi cần có của MVP để nhóm sản phẩm, thiết kế và phát triển triển khai thống nhất. Các yêu cầu và wireframe dưới đây là đặc tả; trạng thái triển khai được quản lý trong PCCV.

### Lịch sử phiên bản

| Phiên bản | Ngày | Nội dung |
|---|---|---|
| 0.3 | 20/09/2026 | Luồng kiểm thử dựa trên dữ liệu nguồn, sinh, chạy, duyệt và thư viện; có mô tả chức năng và wireframe. |
| Bản rút gọn | 23/09/2026 | Chuyển trọng tâm sang sinh scenario trong ODD, review và xuất `.xosc`; tách tìm biên PASS/FAIL khỏi MVP. |
| 1.0 | 23/09/2026 | Bổ sung người dùng, quyền, luồng nghiệp vụ có nhánh lỗi, đặc tả từng chức năng, wireframe và yêu cầu phi chức năng theo định hướng mới. |
| 1.0 cập nhật UI | 30/09/2026 | Bổ sung Admin cấp tài khoản/role, Creator chỉ xem hàng chờ và Reviewer xem hồ sơ cạnh bảng; chờ tích hợp quyền server. |
| 1.0 rà UI nghiệm thu | 30/09/2026 | Chuẩn hóa bảng, làm rõ trạng thái review và đường sửa ODD/gửi lại; lịch sử theo sự kiện; không đưa ghi chú thử nghiệm lên giao diện khách. |

<!-- toc -->

## 1 Tổng quan sản phẩm

### 1.1 Bài toán và mục tiêu

Kỹ sư kiểm thử ADAS cần nhiều biến thể cho cùng một tình huống nhưng phải mất công chuyển mô tả thành tham số, kiểm tra cấu hình và viết file chạy. Scenario Forge hỗ trợ tạo bộ corner-case trong phạm vi vận hành đã chọn, để kỹ sư kiểm tra và phê duyệt trước khi sử dụng trong bộ kiểm thử chính thức.

Luồng MVP là mô tả và tham số → Agent sinh cấu hình → kiểm tra và preview → human review → library → xuất `.xosc` → chạy CARLA. Mục tiêu là giảm công tạo case, tăng số biến thể hợp lệ và đo được mức phù hợp, độ đa dạng, chi phí cùng thời gian sinh. Chưa có số liệu chứng minh mức tiết kiệm hay cam kết thương mại.

### 1.2 Phạm vi và thuật ngữ

Khởi đầu với một map và một family, ưu tiên xe máy cắt vào trước ô tô. Tên map, blueprint và cặp CARLA/runner được nhóm kỹ thuật chọn sau khi chạy mẫu tương thích. Bộ tham số được mở rộng trong phạm vi ODD đã chốt, không mặc định sản phẩm phục vụ một quốc gia hoặc một khách hàng đã ký kết.

| Thuật ngữ | Ý nghĩa trong tài liệu |
|---|---|
| Scenario và revision | Một tình huống có ID ổn định; mỗi lần sửa nội dung tạo revision riêng để duyệt, xuất và đối chiếu kết quả. |
| Catalog | Snapshot có phiên bản của map, làn/waypoint, actor và các khả năng được hỗ trợ trong môi trường CARLA đã chọn. |
| ODD | Phạm vi vận hành do nhóm/người dùng xác định: điều kiện, dải tham số, đơn vị, nhóm giá trị và tổ hợp được phép. Catalog không tự xác định ODD. |
| Preview | Hình học và quỹ đạo 2D dự kiến từ cấu hình scenario; không phải replay hoặc bằng chứng đã chạy CARLA. |
| Runner profile | Cấu hình CARLA/runner, phiên bản định dạng và tập tính năng được phép xuất; chỉ cho phép chọn sau khi nhóm kỹ thuật kiểm chứng. |
| Lượt sinh và lượt chạy | Hai bản ghi độc lập: một lần gọi quy trình sinh; một lần thực thi một revision trong CARLA. |

MVP có login và cấp tài khoản cơ bản với ba vai trò Admin, Creator, Reviewer; sinh biến thể có giới hạn, validator, preview 2D, review, library/export và báo cáo chất lượng cơ bản. Chạy CARLA có thể thực hiện ngoài web. Quản trị danh tính nâng cao, tự chạy chiến dịch, phân tích failure, tìm biên PASS/FAIL, preview 3D, training và sensor/hardware failure nằm ngoài MVP.

## 2 Người dùng và giá trị sử dụng

### 2.1 Vai trò và nhu cầu

| Vai trò | Công việc và giá trị nhận được |
|---|---|
| Admin | Đại diện khách hàng khởi tạo tài khoản, gán Creator/Reviewer và theo dõi tài khoản đang hoạt động; không quyết định thay Reviewer. |
| Creator | Kỹ sư tạo case chọn catalog/ODD, mô tả tình huống, khóa tham số, sinh và sửa biến thể. Cần giảm nhập liệu lặp, thấy rõ lỗi và biết revision nào đã được duyệt. |
| Reviewer | Kỹ sư được giao phê duyệt đánh giá tính hợp lý, mức đúng yêu cầu và giá trị kiểm thử. Cần đủ cấu hình, preview, cảnh báo và lịch sử để quyết định trên một revision xác định. |
| Người vận hành CARLA | Trách nhiệm kỹ thuật do nhóm phân công, không thêm vai trò ứng dụng bắt buộc. Chuẩn bị catalog/profile, chạy gói đã xuất và đưa kết quả về đúng revision. |

VinFast là hướng tiếp cận người dùng. Thị trường, quy trình kiểm thử thực tế và nhu cầu mua/sử dụng cần được xác minh; tài liệu không giả định đã có đối tác triển khai.

### 2.2 Quyền thao tác

Admin đầu tiên được nhóm triển khai bàn giao cho khách hàng qua kênh an toàn; sau đó chỉ Admin tạo tài khoản, đặt mật khẩu ban đầu, gán một vai trò Creator hoặc Reviewer, đổi vai trò và khóa/mở khóa tài khoản. UI có bảng email, tên, vai trò, trạng thái và thao tác. Email phải duy nhất; mật khẩu không hiện lại trong bảng. Người dùng không tự đổi role hoặc tự đăng ký. Server kiểm quyền cho mọi thao tác đọc hồ sơ review, ghi và tải file; thay role/khóa tài khoản phải có hiệu lực với phiên đang dùng. Reviewer không được tự phê duyệt revision do mình tạo.

| Thao tác | Admin | Creator | Reviewer |
|---|---|---|---|
| Tạo/khóa tài khoản, gán Creator/Reviewer, xem bảng phân quyền | Có | Không | Không |
| Xem catalog/ODD, scenario trong dự án | Không theo role Admin | Có | Có |
| Tạo scenario, sửa nháp của mình, sinh biến thể | Không | Có | Không |
| Gửi/thu hồi yêu cầu duyệt của mình | Không | Có | Không |
| Xem bảng hàng chờ | Không theo role Admin | Có, chỉ bảng | Có |
| Mở hồ sơ review và duyệt/yêu cầu sửa/từ chối | Không | Không | Có, với revision của người khác |
| Tải revision đã duyệt và xem kết quả | Không theo role Admin | Có | Có |
| Ghi kết quả chạy | Không theo role Admin | Creator được giao chạy case | Theo quyền vận hành được cấp riêng |

Việc xuất bản catalog/ODD do người phụ trách kỹ thuật thực hiện qua cấu hình hoặc công cụ nội bộ. UI đọc/chọn các bản đã công bố; việc có quyền Creator không mặc nhiên cho phép thay catalog dùng chung.

### 2.3 Giá trị trong quy trình làm việc

Creator mô tả mục tiêu một lần và tái dùng cấu hình, dải tham số cho nhiều biến thể. Reviewer tập trung vào bản đã qua kiểm tra tĩnh và có preview nhất quán. Library giữ revision, cấu hình xuất và bằng chứng chạy để nhóm tìm lại đúng case. Đo công viết tay và công sử dụng công cụ trên cùng family/ODD là cơ sở kiểm chứng giá trị này.

## 3 Quy trình nghiệp vụ

### 3.1 Quy ước và điểm bắt đầu

Các sơ đồ dùng làn trách nhiệm, mũi tên thứ tự xử lý, hình thoi cho điều kiện và nhánh quay lại khi cần sửa. Đây là luồng nghiệp vụ, không mô tả triển khai dịch vụ. Mã B01–B15 liên kết các bước từ tạo case đến ghi kết quả; các nhánh lỗi được mô tả ngay sau sơ đồ.

Đầu vào: tài khoản có quyền, catalog/profile dùng được, ODD có phiên bản, mô tả và các tham số cần giữ. Đầu ra thành công: revision đã duyệt, gói `.xosc` có thể truy vết và kết quả chạy thực tế. Sinh thiếu số case, bị từ chối hoặc lỗi hạ tầng là kết quả cần lưu, không được biến thành thành công.

### 3.2 Tạo và chuẩn bị bản gửi duyệt

![Luồng tạo và kiểm tra scenario](ui/prd-assets/process-generation.png)

| Bước | Thực hiện và đầu ra |
|---|---|
| B01 Chọn ngữ cảnh | Creator chọn catalog, profile, ODD, map và actor. Hệ thống kiểm tra các tham chiếu có tương thích; lưu phiên bản vào yêu cầu sinh. |
| B02 Nhập yêu cầu | Creator mô tả tình huống, dải biến thiên, tham số khóa và số case. Hệ thống chỉ ra trường thiếu hoặc mâu thuẫn trước khi tạo job. |
| B03 Sinh cấu hình | Agent đọc dữ liệu đã chọn, hỏi lại điểm chưa rõ hoặc sinh candidate. Mỗi candidate gắn lượt sinh, model và tham số đầu vào. |
| B04 Kiểm tra | Validator kiểm tra schema, đơn vị, ODD, map/actor và profile. Candidate lỗi được ghi nguyên nhân; chỉ sửa/sinh lại trong giới hạn của job. |
| B05 Loại trùng và lưu nháp | Hệ thống chuẩn hóa cấu hình để nhận diện trùng trong batch và thư viện; không tính case trùng vào số case mới. Candidate duy nhất được lưu thành nháp. |
| B06 Preview và sửa | Creator kiểm tra preview 2D, tham số và cảnh báo. Sửa nội dung tạo revision mới, làm mất hiệu lực kiểm tra của bản mới; quay lại B04. |
| B07 Gửi duyệt | Khi bản hiện tại qua kiểm tra, Creator gửi review. Hệ thống đóng băng revision và lưu người gửi, thời điểm, bộ kiểm tra được áp dụng. |

Nếu Agent thiếu thông tin, job chuyển “Cần bổ sung”; câu trả lời được gắn với cùng yêu cầu. Nếu hết ngân sách/lần thử hoặc timeout, job dừng với số case thực có; Creator vẫn xem và sửa các bản đã lưu. CARLA offline không chặn sinh từ snapshot hợp lệ. Snapshot thiếu map/actor hoặc không khớp profile chặn sinh/xuất cho ngữ cảnh đó.

### 3.3 Review và xuất bộ kiểm thử

![Luồng review và xuất file](ui/prd-assets/process-review.png)

| Bước | Thực hiện và đầu ra |
|---|---|
| B08 Xem hồ sơ review | Reviewer mở revision chờ duyệt, đối chiếu mô tả, ODD, tham số khóa, preview và kết quả kiểm tra. UI hiển thị tác giả và revision. |
| B09 Ra quyết định | Duyệt khi hợp lý; yêu cầu sửa khi có điểm cần bổ sung; từ chối khi không phù hợp mục tiêu. Quyết định bắt buộc và ghi chú tùy chọn được lưu cùng người, thời gian, revision/hash. |
| B10 Xử lý sửa đổi | Với “Cần sửa”, Creator tạo revision mới từ bản cũ, chỉnh nội dung rồi đi lại B04–B07. Bản cũ và quyết định vẫn đọc được. |
| B11 Đưa vào thư viện | Quyết định duyệt chỉ áp dụng cho đúng revision đã xem. Library hiển thị revision đã duyệt cùng trạng thái chạy độc lập. |
| B12 Xuất gói | Người dùng tải revision đã duyệt. Hệ thống kiểm quyền và tính phù hợp của profile, trả `.xosc` cùng manifest/cấu hình chạy; ghi bản xuất. |

Creator được thu hồi yêu cầu đang chờ duyệt để sửa; thao tác này không xóa lịch sử gửi. Nếu hai người cùng thao tác, quyết định thứ hai trên dữ liệu đã thay đổi bị chặn và yêu cầu tải lại. Không tự động duyệt toàn bộ batch. Từ chối không xóa scenario và không tự động gọi Agent; Creator chủ động tạo bản sửa hoặc một case mới.

### 3.4 Chạy CARLA và ghi nhận chất lượng

![Luồng thực thi và ghi nhận kết quả](ui/prd-assets/process-run.png)

| Bước | Thực hiện và đầu ra |
|---|---|
| B13 Chuẩn bị chạy | Người vận hành nhận gói xuất, đối chiếu CARLA/runner/map/profile và khởi chạy bên ngoài web. Việc tải file chưa được tính là đã chạy. |
| B14 Ghi kết quả | Ghi run ID, revision/hash, môi trường, thời điểm, trạng thái và log/bằng chứng. Lỗi scenario khác lỗi hạ tầng; lần chạy lại có run ID mới. |
| B15 Tổng hợp | Hệ thống tính validity, coverage/diversity, relevance/danger và cost/time theo tập dữ liệu/bộ lọc xác định. Người dùng truy ngược được các bản ghi đóng góp cho chỉ số. |

Lỗi scenario tạo căn cứ sửa revision rồi review lại. Lỗi hạ tầng cho phép chạy lại cùng gói sau khi xử lý môi trường. Lượt chưa chạy, timeout, hủy hoặc thiếu bằng chứng không được gán kết luận ADAS PASS/FAIL. Báo cáo luôn thể hiện phần chưa có dữ liệu.

### 3.5 Vòng đời và dữ liệu đi kèm

| Nhóm trạng thái | Giá trị và quy tắc chuyển |
|---|---|
| Job sinh | Chờ → Đang sinh → Hoàn tất / Hoàn tất một phần / Cần bổ sung / Lỗi / Đã hủy. Khi thử lại phải giữ liên kết job gốc và chi phí đã dùng. |
| Kiểm tra revision | Chưa kiểm tra → Đạt / Có lỗi chặn. Cảnh báo lưu riêng. Mỗi lần sửa nội dung, đổi ODD/catalog/profile phải kiểm tra lại bản mới. |
| Review revision | Nháp → Chờ duyệt → Đã duyệt / Cần sửa / Từ chối. Thu hồi yêu cầu chờ đưa bản về Nháp; sửa bản đã có quyết định tạo revision mới. |
| Thực thi | Chưa chạy; mỗi run có Đang chạy / Hoàn tất / Lỗi scenario / Lỗi hạ tầng / Timeout / Hủy. Web chỉ ghi nhận trạng thái thực, không giả lập tiến trình chạy. |

ID scenario, revision, hash cấu hình, catalog/ODD/profile và kết quả kiểm tra là chuỗi tham chiếu bắt buộc. Quyết định review, bản xuất và run không được chuyển sang revision khác khi người dùng sửa scenario. Mô tả và nhãn dùng để sinh/đánh giá cũng là nội dung được kiểm soát phiên bản.

## 4 Đặc tả chức năng

FR01–FR09 phục vụ luồng MVP xuyên suốt của S2. FR10 quy định số liệu cần ghi từ đầu và báo cáo hoàn thiện trong S3. Ảnh FR02, FR03, FR04, FR06, FR07 và FR08 chụp trực tiếp từ mockup Claude; FR01, FR05, FR09 và FR10 là màn bổ sung theo cùng bố cục. Tên, phiên bản và số liệu trong ảnh là dữ liệu mẫu. Quy tắc xử lý bên dưới là yêu cầu của MVP.

### 4.1 Đăng nhập và phân quyền FR01

**Mục đích:** xác định người thao tác, cho khách hàng tự cấp Creator/Reviewer và bảo vệ việc tạo, duyệt, xuất case. **Người dùng:** Admin, Creator, Reviewer. **Tiền điều kiện:** Admin đầu tiên đã được bàn giao an toàn hoặc tài khoản đã được Admin cấp.

![Đăng nhập và vai trò](ui/prd-assets/w01-login.png)

| Trường hoặc thao tác | Đặc tả |
|---|---|
| Tài khoản, mật khẩu | Bắt buộc; mật khẩu được che. Không hiển thị tài khoản có tồn tại hay không qua thông báo lỗi đăng nhập. |
| Đăng nhập | Kiểm tra ở server; thành công mở bảng phân quyền (Admin), Builder (Creator) hoặc hàng chờ review (Reviewer) và hiển thị vai trò đang được cấp. |
| Đăng xuất | Kết thúc phiên; không cho tiếp tục thao tác bằng phiên cũ. |
| Admin cấp tài khoản | Nhập họ tên, email duy nhất, mật khẩu khởi tạo và chọn Creator hoặc Reviewer; tạo tài khoản, theo dõi trong bảng tên/email/role/trạng thái, đổi role và khóa/mở khóa. Chỉ Admin được dùng thao tác. |

Luồng: nhập thông tin → xác thực → tải quyền dự án → mở màn phù hợp. Sai thông tin thì giữ tên đăng nhập, báo lỗi và cho nhập lại; không giữ lại mật khẩu. Phiên hết hạn khi đang lưu phải yêu cầu đăng nhập lại, giữ bản nháp chưa gửi trong phiên trình duyệt để người dùng chủ động lưu sau đó. Nội dung chưa lưu không được báo là đã lưu trên server.

Admin vào bảng tài khoản; Creator vào Builder; Reviewer vào hàng chờ. Server chặn truy cập ID/file và hồ sơ duyệt ngoài quyền, kể cả gọi API trực tiếp. Reviewer không được duyệt bản do mình tạo. Server băm mật khẩu, không lưu/ghi log mật khẩu thô; ghi audit người cấp/đổi/khóa, thời điểm và role trước/sau. MVP không có đăng ký tự do, self-service đặt lại mật khẩu, SSO hoặc nhóm quyền tùy biến. Kết quả của chức năng là phiên có user ID và role được kiểm lại cho từng hành động.

### 4.2 Catalog và cấu hình môi trường FR02

**Mục đích:** dùng dữ liệu thật của môi trường được chọn để hạn chế cấu hình không thể chạy. **Người dùng:** Creator/Reviewer đọc; người phụ trách kỹ thuật công bố snapshot/profile.

![Catalog CARLA — ảnh mockup Claude](ui/prd-assets/w02-catalog.png)

MVP khởi đầu với một map đã kiểm chứng. Số map, phiên bản, thời gian và GPU trong ảnh không phải kết quả đo; tự tắt CARLA sau sync không phải yêu cầu mặc định. Catalog chỉ ghi dữ liệu kỹ thuật; ODD được xác định riêng.

| Dữ liệu | Quy tắc |
|---|---|
| Snapshot ID, thời điểm, version/hash | Bắt buộc; hiển thị cùng trạng thái kết nối hiện tại. CARLA offline không làm snapshot biến mất. |
| Map, lane/waypoint, blueprint, thời tiết | Lấy từ snapshot/profile; mục không có hoặc không được hỗ trợ không được chọn như dữ liệu hợp lệ. |
| Runner profile | Ghi rõ cặp phiên bản và tính năng xuất đã kiểm chứng; không hard-code version ghi trong mockup. |
| Đồng bộ / chọn snapshot | Đồng bộ tạo bản mới; chọn snapshot gắn ID vào bản nháp/yêu cầu mới, không thay ngầm các scenario cũ. |

Luồng kỹ thuật: kết nối nguồn CARLA → đọc catalog → kiểm tra cấu trúc và tham chiếu → công bố snapshot hoàn chỉnh. Lỗi kết nối/đọc dở không ghi đè snapshot đang dùng; giữ trạng thái lỗi và thời điểm lần thành công gần nhất. Đồng bộ không tự tắt server CARLA dùng chung.

Creator chọn snapshot và profile trước map/actor. Khi đổi snapshot, hệ thống rà lại các lựa chọn phụ thuộc, chỉ ra mục cần chọn lại và yêu cầu xác nhận thay đổi. Nếu profile chưa kiểm chứng hoặc tài nguyên thiếu, giữ được nháp nhưng chặn sinh/xuất có phụ thuộc. Dữ liệu sensor/driving model không tự suy ra chỉ từ tên xe ego.

### 4.3 Chọn ODD và ràng buộc tham số FR03

**Mục đích:** xác định không gian biến thể được phép sinh và mẫu số coverage. **Đầu vào:** ODD đã được nhóm công bố, catalog/profile tương thích. Creator có thể thu hẹp dải cho một yêu cầu; mở rộng ra ngoài ODD cần bản ODD mới được chốt.

![Tham số và khóa — ảnh mockup Claude](ui/prd-assets/w03-odd.png)

Ảnh minh họa cách chọn dải và khóa giá trị. MVP bổ sung ID/phiên bản ODD, đơn vị và các ràng buộc được mô tả dưới đây.

| Trường | Quy tắc dữ liệu |
|---|---|
| ODD ID và revision | Bắt buộc; lưu cùng scenario. Phải xác định map/family và các điều kiện áp dụng. |
| Tham số, đơn vị, min/max hoặc tập giá trị | Ghi rõ kiểu số/danh mục, đơn vị và biên cho phép; min không lớn hơn max. Chuyển đơn vị phải nhất quán với compiler. |
| Nhóm giá trị và tổ hợp khả thi | Dùng để tính coverage; loại tổ hợp bất khả thi bằng rule có căn cứ. Không dùng tích mọi lựa chọn làm mẫu số nếu có tổ hợp bị cấm. |
| Khóa tham số | Giá trị khóa nằm trong ODD; Agent không được thay. UI phân biệt “khóa giá trị” với “cho biến thiên trong dải”. |

Luồng: chọn ODD → xem dải/đơn vị → thu hẹp dải và đặt khóa → kiểm tra giao của các ràng buộc → lưu vào yêu cầu sinh. Nếu khóa mâu thuẫn mô tả hoặc không còn tổ hợp khả thi, chỉ rõ cặp điều kiện xung đột và chặn sinh; không tự bỏ khóa hay nới ODD. Thay ODD của scenario đã gửi/duyệt tạo revision mới.

Kết quả là một tập ràng buộc có phiên bản, dùng chung cho Agent, validator, preview, compiler và cách tính coverage. Trường không được hỗ trợ trong family đầu tiên phải báo rõ thay vì tự quy về giá trị mặc định.

### 4.4 Tạo scenario và sinh biến thể FR04

**Mục đích:** chuyển yêu cầu thành nhiều candidate có cấu trúc, giữ quyền kiểm soát của Creator. **Tiền điều kiện:** FR01–FR03 thỏa mãn.

![Builder và danh sách candidate — ảnh mockup Claude](ui/prd-assets/w04-builder.png)

Nút “Phê duyệt tất cả” trong mockup không áp dụng cho MVP: mỗi revision phải được Reviewer xem và quyết định riêng. Độ khó do AI dự đoán không thay thế kết quả đo.

| Trường hoặc thao tác | Yêu cầu xử lý |
|---|---|
| Mô tả, mục tiêu tình huống | Bắt buộc; có thể chọn gợi ý rồi sửa. Thông tin cần cho family mà chưa có phải được hỏi lại. |
| Ego, actor, map, vị trí, hành vi | Tham chiếu catalog và schema của family; không chỉ lưu tên hiển thị. |
| Số case, dải biến thể và khóa | Số nguyên dương trong giới hạn cấu hình; hiển thị số yêu cầu, số sinh được, số trùng/lỗi riêng. |
| Sinh, hủy, thử lại | Mỗi lần tạo job có ID; nhấn lặp không tạo các job trùng do cùng một yêu cầu gửi. Hủy dừng các bước chưa thực hiện, vẫn giữ chi phí và output đã có. |

Luồng: kiểm input → tạo job → Agent LangGraph đọc catalog/rule và lập cấu hình → validator kiểm từng candidate → sửa trong số lần thử cho phép → loại trùng → lưu nháp → trả danh sách kết quả. Candidate không đạt vẫn có lý do để Creator hiểu phần chưa đáp ứng; không đếm vào số case hợp lệ.

Agent không được bỏ qua khóa, tự chạy mã tùy ý hoặc dùng thông số ngoài ODD để đủ số lượng. Giới hạn case, số lần sửa, timeout và ngân sách là cấu hình triển khai hiển thị trước khi chạy. Đạt giới hạn thì trả kết quả một phần, không tự mở job mới. Chi phí/tokens thiếu từ nhà cung cấp ghi “Chưa ghi nhận”. Thử lại giữ input đã nhập và liên kết với job cũ; kết quả cũ không bị xóa.

### 4.5 Kiểm tra cấu hình và biên dịch FR05

**Mục đích:** chỉ cho gửi review/xuất các revision đáp ứng quy tắc tĩnh và tập tính năng đã chọn. **Đầu vào:** cấu hình có revision và hash; **đầu ra:** báo cáo kiểm tra và bản biên dịch nội bộ nếu thành công.

![Kết quả kiểm tra theo trường](ui/prd-assets/w05-validation.png)

| Lớp kiểm tra | Xử lý |
|---|---|
| Schema và đơn vị | Kiểm trường bắt buộc, kiểu, cấu trúc actor, đơn vị và phép đổi đơn vị. |
| ODD và tham chiếu | Kiểm range/khóa, tổ hợp, map, blueprint, làn/waypoint và tham chiếu còn tồn tại. |
| Hình học và hành vi | Kiểm vị trí, tuyến/quỹ đạo, điều kiện kích hoạt theo khả năng validator; phần chưa thể kết luận phải thành cảnh báo rõ ràng. |
| Compiler/profile | Chỉ biên dịch các action/condition được profile cho phép; kiểm file đầu ra và báo tính năng không hỗ trợ. |

Creator chọn Kiểm tra; server kiểm đúng revision, hiển thị mã lỗi, trường/actor liên quan, giá trị gây lỗi và hướng sửa. “Lỗi chặn” ngăn gửi duyệt/xuất; cảnh báo có thể tiếp tục nhưng phải hiện trong hồ sơ review. Ví dụ khóa tốc độ nằm ngoài dải ODD phải báo tại trường khóa, không thay ngầm tốc độ.

Kết quả kiểm tra gắn hash cấu hình, validator và compiler/profile version. Sửa nội dung làm kết quả cũ chỉ còn giá trị cho revision cũ. Hợp cú pháp XML chưa được gắn nhãn “chạy được”; chạy CARLA là phép kiểm riêng ở FR09. Nếu compiler lỗi nội bộ, giữ nháp, trả thông báo dễ hiểu và mã tra cứu, không phát hành file dở dang.

### 4.6 Preview và chỉnh sửa scenario FR06

**Mục đích:** giúp Creator và Reviewer hiểu tương tác trước khi quyết định. Preview dùng cùng cấu hình chuẩn hóa với compiler.

![Preview 2D — ảnh mockup Claude](ui/prd-assets/w06-preview.png)

| Vùng giao diện | Nội dung và hành vi |
|---|---|
| Map/làn và actor | Phân biệt ego/actor bằng nhãn và màu; hiển thị vị trí bắt đầu và hướng chuyển động. |
| Quỹ đạo và trục thời gian | Kéo thời gian để xem trạng thái dự kiến; actor/đơn vị giữ nhất quán. Nếu thiếu dữ liệu thời gian, không giả lập chuyển động như đã biết. |
| Tham số và mã XML | Xem tham số, khóa, ODD/revision; XML chỉ đọc nếu biên dịch được. Sửa qua cấu hình có kiểm soát để tránh lệch giữa file và hình. |
| Chỉ số dự đoán | Chỉ hiện TTC/khoảng cách/độ nguy hiểm khi có phương pháp và dữ liệu; luôn gắn “Dự đoán”. Không có dữ liệu thì để trạng thái chưa tính. |

Luồng: mở candidate → tải đúng revision → dựng map/actor/quỹ đạo → xem tham số → Creator chỉnh nháp nếu cần → kiểm tra lại. Reviewer chỉ xem revision đã gửi, không sửa thay Creator. Nếu không dựng được preview do thiếu map/quỹ đạo, báo phần thiếu; vẫn cho xem dữ liệu cấu hình nhưng không hiển thị màn trống như một preview thành công.

Chỉ bật Gửi duyệt khi đã qua lỗi chặn và hồ sơ có đủ thông tin để review. Bản thay đổi khi đang mở phải có cảnh báo revision mới; không tự đổi nội dung Reviewer đang xem. Preview luôn có nhãn “Dự kiến, chưa phải kết quả CARLA”.

### 4.7 Gửi duyệt và quyết định review FR07

**Mục đích:** bảo đảm kỹ sư quyết định trước khi scenario vào bộ kiểm thử chính thức. **Tiền điều kiện:** revision hợp lệ, Creator và Reviewer được xác định.

![Hồ sơ và quyết định review — ảnh mockup Claude](ui/prd-assets/w07-review.png)

MVP bổ sung revision/hash, người tạo, ghi chú quyết định tùy chọn và thao tác “Yêu cầu sửa”. Không tự sinh lại khi Reviewer từ chối; Creator chủ động tạo revision mới.

| Trường hoặc thao tác | Quy tắc |
|---|---|
| Gửi duyệt | Đóng băng revision, lưu người gửi và thời điểm; khóa chỉnh trực tiếp bản đang chờ. |
| Hàng chờ | Creator chỉ xem bảng scenario đã gửi với ID/tên, map/ODD, điều kiện chính, tốc độ ego/gap, tác giả, thời điểm gửi và trạng thái Chờ duyệt/Đã duyệt/Cần sửa/Từ chối; không mở hồ sơ duyệt hoặc form quyết định từ màn Review. Reviewer xem bảng các bản đang chờ, bấm ID để tải hồ sơ cạnh bảng; chưa chọn thì hồ sơ ở trạng thái trống. Các bảng danh sách dùng cùng kiểu tìm/lọc, cỡ chữ và footer `đầu–cuối / tổng`, chọn 25/50/100, trang trước/sau. |
| Hồ sơ review | Mô tả, catalog/ODD/profile, tham số khóa, preview, kết quả validator và lịch sử. Không bắt buộc phải chạy CARLA trước khi review. |
| Duyệt / Yêu cầu sửa / Từ chối | Reviewer phải chọn một quyết định; ghi chú tùy chọn. Chỉ lưu trên revision đang hiển thị; kiểm quyền, tác giả, trạng thái và hash ở server. |
| Thu hồi / Tạo bản sửa | Creator thu hồi yêu cầu đang chờ; trong trạng thái Cần sửa, mở chi tiết từ Thư viện, đọc lý do, chỉnh mô tả, ODD, điều kiện và tham số rồi lưu revision mới, kiểm tra cấu hình và gửi lại. Nháp cũng có thể sửa; bản chờ/đã duyệt/từ chối và revision cũ chỉ đọc. Lịch sử hiển thị lần tạo, gửi, quyết định, sửa và gửi lại cùng người/thời điểm/revision. |

Reviewer xem mức đúng mô tả, tính hợp lý của actor/quỹ đạo, tuân thủ ODD/khóa và các cảnh báo còn lại. Duyệt đưa revision vào library; yêu cầu sửa trả lý do về Creator; từ chối giữ hồ sơ để tra cứu. Không có thao tác duyệt batch trong MVP.

Server dùng phiên bản/trạng thái khi lưu để chặn quyết định trùng, tự duyệt hoặc duyệt một yêu cầu đã thu hồi. Khi mạng lỗi sau khi bấm, UI kiểm trạng thái quyết định trước khi gửi lại để tránh ghi lặp. Kết quả gồm người duyệt, thời điểm, lý do và revision; quyết định không chứng nhận độ an toàn của ADAS.

### 4.8 Thư viện và xuất file FR08

**Mục đích:** tìm lại, sử dụng và tải đúng case được phê duyệt. Trong nhóm chức năng này, export `.xosc` là đầu ra của library sau khi qua FR05 và FR07.

![Thư viện và xuất gói — ảnh mockup Claude](ui/prd-assets/w08-library.png)

Cột PASS/FAIL trong ảnh là nhãn của mockup cũ. MVP hiển thị riêng trạng thái review và trạng thái thực thi theo mục 3.5; thao tác xuất chỉ tải gói chạy, không khởi động CARLA trên web.

| Trường hoặc thao tác | Yêu cầu xử lý |
|---|---|
| Tìm/lọc | Theo ID/tên, family, tag, ODD, review và trạng thái chạy; bộ lọc phải nhìn thấy và có thể xóa. Kết quả rỗng có hướng điều chỉnh lọc. |
| Chi tiết và lịch sử | Hiện tác giả, revision hiện xem, revision đã duyệt, tham số, quyết định và các run liên quan. Không gộp bằng chứng của nhiều revision. |
| Tải `.xosc` / gói chạy | Chỉ revision đã duyệt, kiểm tra phù hợp profile; tên và manifest có ID/revision/hash, catalog/ODD/profile, map và cấu hình phụ thuộc. |
| Tạo bản sửa/biến thể | Tạo nháp hoặc case mới có liên kết nguồn; không làm mất bản đã duyệt. |

Luồng: tìm case → chọn revision → xem trạng thái duyệt → yêu cầu tải → server kiểm quyền/approval/hash/profile → tạo gói → trả file và lưu bản xuất. Nếu hồ sơ có nháp mới hơn, UI cho biết đang tải bản đã duyệt nào; không tự tải “latest” chưa duyệt.

Compiler/profile thay đổi phải kiểm lại tính tương thích trước khi xuất. Nếu làm thay đổi nội dung thực thi, cần revision và review mới; không ghi đè gói đã phát hành. Không cho tải file rỗng, file dở hoặc thiếu phụ thuộc bắt buộc. Kết quả tải chỉ là “Đã xuất”; trạng thái chạy vẫn “Chưa chạy” cho đến khi có run ở FR09.

### 4.9 Chạy CARLA và lưu kết quả FR09

**Mục đích:** xác minh file xuất có thể thực thi và lưu bằng chứng. **Người thực hiện:** người được giao chạy, dùng môi trường CARLA/runner đã chuẩn bị. UI MVP phục vụ nhận và xem kết quả; không điều phối chiến dịch tự động.

![Ghi nhận và xem kết quả chạy](ui/prd-assets/w09-run.png)

| Trường | Quy tắc |
|---|---|
| Run ID, scenario/revision, hash bản xuất | Bắt buộc và duy nhất; liên kết đúng gói chạy. Không nhận kết quả nếu hash không khớp mà chưa được làm rõ. |
| Môi trường và cấu hình | CARLA/runner/map/profile, seed và bước thời gian nếu được dùng; ghi giá trị thực tế. |
| Trạng thái, bắt đầu/kết thúc | Phân biệt Hoàn tất, Lỗi scenario, Lỗi hạ tầng, Timeout, Hủy; thời điểm kết thúc không trước bắt đầu. |
| Log và bằng chứng | Log là căn cứ kiểm chứng; ảnh/clip/chỉ số kèm theo khi có. Ghi nguồn “nhập thủ công” hoặc “kết quả runner”; không tự nhận là đã xác minh khi thiếu căn cứ. |

Luồng: tải gói → chạy ngoài web → ghi/nhập kết quả theo mẫu → kiểm tra tham chiếu và dữ liệu → lưu run → mở lại từ scenario. UI có thể lưu bản ghi thiếu bằng chứng để bổ sung nhưng loại khỏi tập “đã kiểm chứng chạy được”, đồng thời hiện rõ lý do chưa được tính.

Chạy lại tạo run mới giữ liên kết lần trước. Lỗi scenario dẫn về tạo revision sửa; lỗi hạ tầng không làm thay đổi approval của scenario. Chỉ số va chạm/TTC chỉ ghi khi runner thực sự cung cấp và có định nghĩa đo; không suy ra từ preview.

### 4.10 Báo cáo chất lượng và chi phí FR10

**Mục đích:** trả lời đã tạo được bao nhiêu case dùng được, đa dạng và đúng yêu cầu, với công sức nào. **Người dùng:** Creator, Reviewer và nhóm phụ trách đánh giá.

![Báo cáo chất lượng](ui/prd-assets/w10-quality.png)

| Chỉ số | Định nghĩa và mẫu số |
|---|---|
| Static validity | Số candidate qua validator / số candidate được validator xử lý trong tập lọc. Hiện số lỗi và số chưa kiểm; báo riêng revision hiện hành để tránh lẫn nhiều lần sửa. |
| Runtime validity | Số revision có ít nhất một run hoàn tất, đúng hash và đủ bằng chứng / số revision đã thử chạy trong tập lọc. Kèm tổng lượt chạy và phân loại lỗi, số revision chưa chạy. |
| Diversity | Số cấu hình độc nhất sau chuẩn hóa; tỷ lệ candidate bị loại vì trùng / tổng candidate sinh được. Hiển thị quy tắc xác định trùng. |
| Coverage | Số nhóm giá trị hoặc tổ hợp khả thi đã có case / tổng nhóm/tổ hợp định nghĩa trong ODD. Tách coverage của tập sinh, tập được duyệt và tập chạy được. |
| Relevance và danger | Tỷ lệ case được Reviewer xác nhận đúng mục tiêu trên số case đã đánh giá; đánh giá nguy hiểm dự kiến tách khỏi chỉ số mô phỏng thực. |
| Cost và time | Token/chi phí AI và thời gian sinh kể cả lỗi, sửa, thử lại. Công review và thời gian CARLA ghi riêng; khoản không ghi nhận không mặc định bằng 0. |

Người dùng chọn khoảng thời gian, family, ODD revision và tập đánh giá. Báo cáo hiển thị phạm vi, tử số/mẫu số, thời điểm cập nhật; mở được danh sách ID đóng góp cho từng chỉ số. Khi mẫu số bằng 0, hiện “Chưa có dữ liệu”; không chia cho 0 hoặc trình bày 0% như thất bại.

ODD thay phiên bản làm thay đổi không gian coverage nên không cộng gộp tỷ lệ giữa các ODD khác nhau. Không kết luận phủ toàn bộ tổ hợp từ việc đã phủ từng tham số. Nếu so công viết tay và công cụ, hai bên phải cùng family/ODD, quy tắc review và cách tính thời gian. Báo cáo không dùng số minh họa của mockup như kết quả thực nghiệm.

## 5 Yêu cầu phi chức năng

| Mã và khía cạnh | Yêu cầu và cách kiểm chứng |
|---|---|
| NFR01 Bảo mật và quyền | Mọi API ghi/tải kiểm phiên, quyền, dự án và tác giả. Kiểm bằng tài khoản đúng/sai quyền và truy cập trực tiếp ID. Mật khẩu được băm; secret không xuất hiện trong file tải, log hoặc giao diện. Dùng HTTPS ở môi trường triển khai. |
| NFR02 Toàn vẹn và đồng thời | Revision đã gửi/duyệt không bị ghi đè. Ghi quyết định và trạng thái phải nhất quán; hai thao tác đồng thời chỉ chấp nhận một chuyển trạng thái hợp lệ. Không có bản export gắn approval của revision khác. |
| NFR03 Truy vết | Từ scenario truy được job sinh, catalog/ODD/profile, validator, reviewer, gói xuất và run. Mỗi lỗi có mã tra cứu; thiếu dữ liệu được ghi rõ, không bù bằng số ước đoán không nhãn. |
| NFR04 Phục hồi | Lỗi Agent, compiler hoặc CARLA không làm mất bản đã lưu. Job có thời hạn và trạng thái kết thúc; thử lại có liên kết gốc. Ghi dữ liệu và manifest đầy đủ trước khi công bố trạng thái thành công; lỗi giữa chừng không để lại bản ghi thành công thiếu file. |
| NFR05 Hiệu năng và ngân sách | Sinh chạy bất đồng bộ, UI không bị khóa chờ LLM; người dùng xem trạng thái và có giới hạn case/lần thử/time budget. Báo cáo thời gian và tỷ lệ lỗi trên cấu hình, kích thước batch, số người dùng đồng thời đã ghi nhận. Ngưỡng SLA thương mại chỉ chốt sau đo thực tế. |
| NFR06 Tương thích | Mỗi profile được kiểm bằng file mẫu và file sinh thực trên cặp CARLA/runner cụ thể. Chặn tính năng không hỗ trợ; catalog/ODD/profile có version để không thay nghĩa của file cũ. |
| NFR07 Khả dụng giao diện | Giao diện tiếng Việt, đơn vị cạnh giá trị, lỗi cạnh trường và thông báo tổng hợp. Thao tác chính dùng được bằng bàn phím, có nhãn focus; trạng thái không chỉ phân biệt bằng màu. Kiểm trên trình duyệt desktop mục tiêu của bản demo. |
| NFR08 An toàn thực thi và dữ liệu | Mô tả/LLM output được xem là dữ liệu; chỉ nhận schema và tập action được cho phép. Không thực thi script tùy ý do LLM/người dùng chèn vào file. Chỉ simulation, không xe/robot thật và không dữ liệu cá nhân thật. |

## 6 Nguồn tham chiếu

- [Scope hiện hành](SCOPE_BASELINE.md) và [PCCV](../project-management/PROJECT_MANAGEMENT.md): phạm vi, vai trò và lịch triển khai.
- [Mockup Claude sau cuộc họp](https://claude.ai/artifact/8e247e60-14d6-4fdf-aa5f-0c74a66517db): ảnh chụp các màn có sẵn; màn bổ sung và khác biệt nghiệp vụ được ghi tại từng chức năng.
- [ScenarioRunner OpenSCENARIO support](https://scenario-runner.readthedocs.io/en/latest/openscenario_support/): khả năng hỗ trợ là một tập con; profile phải được kiểm chứng theo môi trường thực tế.
