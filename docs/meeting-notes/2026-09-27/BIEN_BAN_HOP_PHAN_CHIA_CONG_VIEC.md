# Biên bản làm việc về phân chia và quản trị dự án Scenario Forge

**Ngày họp:** 27/09/2026. **Mục đích:** thống nhất hướng kết nối CARLA của khách hàng, chia hai luồng làm việc và xác định đầu ra cần trao đổi giữa Minh và đội kỹ thuật. Bản này biên tập lại ghi chép cuộc họp; các phương án kỹ thuật và chỉ tiêu trong tài liệu kế hoạch triển khai vẫn cần nhóm xác nhận trước khi coi là cam kết.

## 1. Hướng sản phẩm và vấn đề cần giải

Khách hàng có thể đã có CARLA và máy GPU riêng. Sản phẩm cần đọc đúng khả năng, map và dữ liệu cần thiết từ môi trường đó, sinh `.xosc` phù hợp rồi đưa kịch bản trở lại để chạy trên CARLA của họ. Nhóm không mặc định sẽ thuê và vận hành GPU thay khách. Không lấy dữ liệu cá nhân; phạm vi metadata, topology và log được phép chuyển lên server vẫn cần xác định với khách pilot.

Cuộc họp nêu hai cách lấy dữ liệu: một thành phần cài gần CARLA chủ động đồng bộ dữ liệu cần thiết với dịch vụ tập trung, hoặc khách xuất/tải lên tệp như `.xodr` rồi cập nhật khi dữ liệu thay đổi. Nhóm ưu tiên kiểm chứng khả thi trên máy local trước. Kiến trúc worker dùng cho pilot và ranh giới dữ liệu được phân tích tại [kế hoạch hai luồng](../../project-management/KE_HOACH_HAI_LUONG_SAU_HOP_27_09_2026.md); đây là đề xuất cần chốt, không phải kết luận đã triển khai.

Ghi chép có câu FE, BE và CARLA đều ở server của nhóm, đồng thời yêu cầu CARLA chạy trên hạ tầng khách. Hai phát biểu này chưa thống nhất. Cần quyết định nơi chạy CARLA trong pilot trước khi thiết kế onboarding và công bố khả năng tích hợp.

## 2. Phân công và điểm bàn giao

**Luồng A — Tài, Tuân.** Tài dẫn phần CARLA, kết nối và dữ liệu từ môi trường khách; Tài và Tuân cùng xử lý Agent/model, dữ liệu đầu vào, sinh và kiểm `.xosc`, chạy thử qua CARLA/ScenarioRunner. Đầu ra cần trao đổi: catalog/capability có version, lỗi khi thiếu hoặc không khớp, scenario/revision, file `.xosc`, trạng thái job/run và bằng chứng kết quả.

**Luồng B — Quân, Minh.** Quân phụ trách web, Backend/Frontend và nối UI với Luồng A. Minh phụ trách nhu cầu người dùng, BA/PO, flow, UI/UX, mock và tự kiểm thử để trao đổi với dev. Đầu ra cần trao đổi: mock có dữ liệu giả theo hợp đồng chung, flow test, quyết định UI và danh sách khác biệt cần thống nhất với Quân/Tài/Tuân.

**Cả nhóm.** Hai luồng triển khai song song, không chờ nhau hoàn thành; thống nhất schema/API và dùng fixture giả cho UI, sau đó so lại với output thật. Mỗi người giữ phần việc rõ để tránh sửa chồng. Đầu ra chung là hợp đồng dữ liệu có ID/revision/status, đầu mối xác nhận thay đổi và vòng tích hợp định kỳ.

Phương án “một người thiết kế, một người code” hoặc “một người FE, một người BE” được nêu để thảo luận trong Luồng B, chưa phải phân công mới. Phân công hiện hành trong [PM](../../project-management/PROJECT_MANAGEMENT.md) vẫn là nguồn theo dõi người phụ trách và tiến độ.

## 3. Hành trình demo được nêu

1. Người dùng vào sản phẩm và đăng nhập.
2. Nếu chưa có CARLA, xem yêu cầu môi trường và cách cài. Nếu đã có, cài thành phần đồng bộ gần CARLA.
3. Nhập mã ghép nối hoặc phương thức xác thực tương đương; xem trạng thái kết nối, đồng bộ và lý do lỗi.
4. Hệ thống có dữ liệu phù hợp từ CARLA của khách; Agent dùng dữ liệu đó để sinh scenario và `.xosc`.
5. Người dùng kiểm tra, duyệt, đưa vào Test Suite, chạy ở môi trường phù hợp và xem kết quả gắn với đúng revision.

Đăng ký tự phục vụ, subscription và API credit là bài toán thương mại về sau; chưa có chính sách giá hay cách cấp mã chính thức. Mã ghép nối trong UI mock là dữ liệu minh họa, không dùng secret thật.

## 4. Việc Minh cần làm với đội kỹ thuật

Minh dựng UI mock đủ các trạng thái thường, chờ, lỗi và không tương thích; tự đi qua các flow bằng dữ liệu giả trước khi Luồng A hoàn tất. Minh xác định thông tin cần lưu, tìm lại, review và hiển thị kết quả; khi Tài/Tuân có output thật thì đối chiếu field, quyền và trạng thái với mock. Quân triển khai web và cùng Minh chỉnh phần UI có khả năng tích hợp.

Với mỗi màn, Minh cần kiểm câu hỏi của người dùng và tính khả thi kỹ thuật. Ví dụ màn sinh scenario: số trường bắt buộc, dữ liệu nào chọn từ catalog, mặc định nào an toàn, khi nào dùng text tự do, lúc thiếu thông tin phải hỏi lại ra sao. Nghiên cứu sản phẩm tương tự và trao đổi với kỹ sư ADAS dùng để kiểm giả định; chưa có dữ liệu khách hàng thì không ghi lựa chọn UI là nhu cầu đã xác nhận.

Minh chuẩn bị flow test, tự thử, ghi ảnh/bước tái hiện và mang khác biệt đến Quân/Tài/Tuân. Khi mong muốn trải nghiệm xung đột với độ ổn định, dữ liệu cho phép gửi hoặc công sức thực hiện, Minh ghi tác động tới user, phương án cắt cho pilot và phần để sau; nhóm chốt quyết định. Mục tiêu bản trình diễn là một mock có thể đi qua hành trình gần như đầy đủ, đủ rõ để dev phản biện và nối dữ liệu thật.

## 5. Điểm cần chốt, không suy thành quyết định họp

| Vấn đề | Cần xác nhận |
|---|---|
| Nơi chạy CARLA, worker và Agent | CARLA ở máy khách hay đội host trong pilot; thành phần nào được cài trong mạng khách. |
| Dữ liệu đồng bộ | Danh mục tối thiểu Agent cần, tần suất làm mới, quyền chuyển topology/log ra ngoài và cách xử lý dữ liệu thiếu. |
| Môi trường hỗ trợ | Một cặp CARLA–ScenarioRunner, map, family, máy GPU và người vận hành dùng để chứng minh chạy thật. |
| Hợp đồng hai luồng | Trường bắt buộc của form, ID/revision/hash, trạng thái review, job/run, error và API/fixture. |
| Mục tiêu demo | Màn nào dùng dữ liệu giả, màn nào có kết quả thật; tiêu chí để gọi một `.xosc` là chạy được. |

**Nguồn:** ghi chép Word `[27_9] Họp về phân chia & quản trị project.docx` và bốn hình nhúng trong file. Ví dụ `.env`/`resolver.py` trong ghi chép là ý tưởng kỹ thuật, không phải lệnh sửa code trong lần biên tập biên bản này. Tài liệu `Scenario Forge - Ke hoach trien khai.docx` là input kế hoạch độc lập, không phải biên bản quyết định.
