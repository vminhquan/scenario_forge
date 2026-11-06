# Chuẩn bị Gate 2 — MVP

Hạn theo ảnh Minh cung cấp và dashboard Phoenix: **23:59 Chủ nhật 04/10/2026 (Asia/Saigon)**. Ảnh ghi pass +100 XP/member; đây là yêu cầu nộp, chưa phải kết quả đã đạt. Chưa nộp gate trong session này.

| Deliverable | Hiện có / còn thiếu | Chuẩn bị trước và phụ thuộc |
|---|---|---|
| Video demo 3 phút, user flow end-to-end | UI prototype dùng fixture; chưa xác minh luồng tích hợp chạy CARLA thật | Minh dựng kịch bản 3 phút từ UI bàn giao; Quân nối FE/BE; Tài/Tuân cung cấp Agent/worker/run thật trước khi ghi hình |
| Architecture diagram, components/data flow | Có [ARCHITECTURE](../../ARCHITECTURE.md), [UI flow](../product/ui/UI_FLOW.md); chưa đồng bộ hoàn toàn thứ tự run/review | Minh làm rõ flow hiện hành; Quân/Tài/Tuân chốt service, dispatch/callback và artifact flow theo code thật |
| Ít nhất 10 PR merged | Đã kiểm trên GitHub: 7 PR merged (#1–#7), còn thiếu tối thiểu 3 tại thời điểm rà | PR phải là thay đổi thực, có review/kiểm chứng; branch push/commit/PR mở chưa được tính là merged. Không tách commit giả để đủ số |
| README: setup, env vars, sample queries | Có README/.env.example/service guide nhưng README còn nội dung template và flow cũ | Nhóm chốt một lệnh chạy staging, profile tương thích, sample query và điều kiện lỗi; Minh có thể chuẩn bị nội dung, dev xác minh lệnh |
| Eval evidence: ít nhất 5 manual test cases với output thật | Có UI tests; chúng chưa thay evidence tích hợp của MVP | Minh chuẩn bị 5 case bên dưới; Quân/Tài/Tuân trả revision/hash, run ID, output/log/artifact thật để điền kết quả |

## Năm case chuẩn bị UAT

| ID | Tình huống | Output cần ghi từ môi trường tích hợp |
|---|---|---|
| G2-01 | Prompt hợp lệ → xác nhận plan → sinh → chạy → reviewer duyệt → Library/suite | Input, plan version/catalog, revision/hash, run ID, evidence/KPI, quyết định review và suite reference |
| G2-02 | Sửa ODD/lock hoặc đổi catalog sau khi xác nhận | Xác nhận cũ bị mất hiệu lực; không dispatch plan stale; lỗi/response thật |
| G2-03 | Case invalid / hard constraint sai / cấu hình trùng | Validator/dedup chặn đúng nguồn; không gửi worker hoặc không lẫn vào case accepted |
| G2-04 | Worker offline / infra error / timeout → retry | Status/lỗi rõ; retry có lineage và không nhân job; không tự báo SUT pass |
| G2-05 | Case valid có evidence nhưng SUT fail/collision; approve rồi regression | Reviewer giữ được case có giá trị; suite ghim revision; run mới không ghi đè evidence/approval cũ |

Năm dòng này là **kế hoạch**, chưa phải 5 test đã chạy. Ghi ngày, môi trường, người thử, output thật và Pass/Fail khi thực hiện.

## Gói nộp

Một thành viên đại diện nộp bằng `/gate submit` trong Discord. Link là folder tổng hợp video, diagram, repo/PR, README và eval evidence (GitHub/Drive theo ảnh). Minh có thể chuẩn bị cấu trúc/link và nội dung trước; chỉ nộp sau khi nhóm kiểm được deliverables. Yêu cầu XP của git push là việc riêng, xem [rà Git/AI logs](GIT_AI_LOG_REVIEW.md).

**CI hiện tại:** run [36316278225](https://github.com/AI20K-Build-Phase-Cohort-4/P-065/actions/runs/36316278225) của main không bắt đầu job vì vấn đề thanh toán/hạn mức GitHub Actions của tổ chức. Cần chủ repo/BTC xử lý hoặc chốt runner phù hợp; không coi trạng thái đỏ này là bằng chứng test code thất bại.
