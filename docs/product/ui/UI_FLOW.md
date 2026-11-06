# Quy trình UI Scenario Forge

Cập nhật 02/10/2026 theo yêu cầu Minh: **chạy CARLA trước, review trên bằng chứng sau**. [Kế hoạch triển khai và hợp đồng kết quả](../../project-management/POST_RUN_REVIEW_IMPLEMENTATION.md) là phương án hiện hành; các sơ đồ review trước chạy đã được thay.

```mermaid
flowchart TD
    Z[Chọn mặc định hoặc catalog đồng bộ] --> A[Nhập mục tiêu + số scenario hoặc gửi trực tiếp trong chat]
    A --> B[Agent trả lời các tổ hợp ODD trong hội thoại]
    B --> C[Chat chỉnh kế hoạch và khóa tham số]
    C --> D{Xác nhận và sinh}
    D -->|Chưa xác nhận hoặc thay đầu vào| B
    D -->|Đã chốt| E[Sinh scenario từ plan version]
    E --> F[Dedup + kiểm điều kiện cứng]
    F -->|Sai điều kiện cứng| C
    F -->|Trùng| G[Loại khỏi tập mới; báo số thiếu]
    G --> C
    F -->|Hợp lệ| H[Creator chọn case và gửi chạy]
    H --> K[Hàng đợi và kết quả chạy demo]
    K --> L[Tổng hợp log / KPI / artifact / video nếu có]
    L --> M{Run và case hợp lệ; bằng chứng đủ?}
    M -->|Lỗi hạ tầng| K
    M -->|Lỗi scenario| C
    M -->|Thiếu hồ sơ| N[Bổ sung hoặc để chưa đánh giá]
    N --> L
    M -->|Có| O[Reviewer xem scenario và run đúng revision]
    O --> P{Quyết định có lý do}
    P -->|Duyệt| Q[Thư viện revision đã duyệt]
    P -->|Yêu cầu sửa| R[Creator tạo revision mới giữ nguồn và lý do]
    R --> C
    P -->|Từ chối| S[Lưu quyết định và lý do trong audit]
    Q --> T[Bộ kiểm thử ghim revision + cấu hình + bằng chứng]
    T --> U[Regression chạy lại với SUT đã chọn]
    U --> L
```

**Duyệt case không đồng nghĩa SUT đạt.** Case phát hiện lỗi SUT vẫn có giá trị làm regression. Không giới hạn review vào case tai nạn: case không tai nạn cũng có thể là baseline hữu ích; reviewer quyết định giá trị sử dụng trên bằng chứng.

Thư viện giữ bản được duyệt để tìm/tái sử dụng. Bộ kiểm thử là tập tham chiếu các bản này, kèm mục tiêu/SUT/tiêu chí; không nhân đôi case. Revision yêu cầu sửa/từ chối và các quyết định cũ giữ trong lịch sử/audit.

| Kết luận | Câu hỏi được trả lời |
|---|---|
| Thực thi | Runner đã hoàn tất hay lỗi môi trường/scenario? |
| Case hợp lệ | Cấu hình/trigger/dữ liệu run có dùng được không? |
| Hiện tượng | Có va chạm, suýt va chạm, không ghi nhận tai nạn hay chưa xác định? |
| SUT | Đạt/không đạt tiêu chí đã ghim hay chưa đánh giá? |
| Review | Có giữ revision này cho thư viện/regression không? |

Bản prototype chỉ mô phỏng UI. Builder và Cài đặt chia sẻ nguồn dữ liệu; mặc định cho thử toàn luồng demo mà không ghép CARLA. SUT demo 1.2/KPI demo v1 được ghim sẵn trong hồ sơ chạy; không có form ngân sách/ngoại lệ/SUT ở Builder. Giới hạn subscription thuộc tích hợp sau. Các quyết định gate, quyền, manifest và plan/run/review bền cần cùng một state machine ở Backend. Kết quả CARLA là run mô phỏng; nhập lại hồ sơ ngoài web là kênh provenance. Đối chiếu với phép đo đời thực là phần nghiên cứu riêng.