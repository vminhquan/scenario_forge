# 16 — Phân quyền và các màn hình theo vai trò

Tài liệu này mô tả **ai được làm gì, ở màn nào**. Mọi quy tắc đều được backend kiểm tra; frontend chỉ ẩn nút người dùng không có quyền bấm. Chi tiết kỹ thuật (token, endpoint, ma trận quyền gốc): [06](06-auth-rbac-approval.md). Vòng đời test case: [20](20-kich-ban-khong-version.md).

Nguồn: `frontend/src/shared/ui/app-shell.tsx`, `frontend/src/app/(protected)/projects/[projectId]/*`, `backend/app/shared/domain/policies.py`.

## 1. Ba khái niệm

Quyền tính **riêng trong từng Project**.

| Khái niệm | Giá trị | Quyết định điều gì |
|---|---|---|
| **Vai trò** | Quản trị viên (`ADMIN`), Thành viên (`MEMBER`) | Quản trị Project: thành viên, sửa Project, Nhật ký, nhập catalog, hồ sơ ODD |
| **Nhiệm vụ** | Tạo test case, Duyệt test case, Tự duyệt | Làm việc với test case: sinh, sửa, loại bỏ, duyệt |
| **Người tạo Project** | Người bấm "Tạo Project" | Luôn là Quản trị viên, không bị xóa/hạ vai trò, không rời được, là người duy nhất xóa được Project |

- **Quản trị viên không tự có nhiệm vụ.**
- **"Tự duyệt" chỉ có hiệu lực khi đã có "Duyệt".** Tick "Tự duyệt" tự tick "Duyệt"; bỏ "Duyệt" bỏ luôn "Tự duyệt".

**Creator** = có nhiệm vụ *Tạo*; **Reviewer** = có nhiệm vụ *Duyệt*.

## 2. Bảng quyền

| Quyền | Mọi thành viên | Quản trị viên | Người tạo Project | Tạo | Duyệt | Tự duyệt |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Xem test case, phiên chạy, kết quả, danh sách phân quyền | ✓ | | | | | |
| Chạy test case, đổi chế độ chạy (`SHARED`/`OWN`), ghép Bridge, đồng bộ catalog | ✓ | | | | | |
| Thêm/xóa thành viên, đổi vai trò, giao nhiệm vụ | | ✓ | | | | |
| Sửa tên, mô tả Project; xem Nhật ký (API) | | ✓ | | | | |
| Nhập catalog CARLA, sửa hồ sơ ODD | | ✓ | | ✓ | | |
| Xóa Project | | | ✓ | | | |
| Sinh test case (Test Case Builder), tạo tay | | | | ✓ | | |
| Quản lý bộ `test_suites` (API, chưa có giao diện) | | | | ✓ | | |
| Sửa test case chưa khóa | | | | ✓ | ✓ | |
| Loại bỏ / khôi phục test case **mình tạo** | | | | ✓ | | |
| Phê duyệt / Không phê duyệt, hoàn tác quyết định của mình | | | | | ✓ | |
| Duyệt test case mình tạo **hoặc sửa gần nhất** | | | | | ✓ (cần thêm) | ✓ |

Quyền thực tế = quyền chung + vai trò + từng nhiệm vụ (+ xóa Project nếu là người tạo). Backend trả sẵn trong `ProjectSummary.permissions`; với từng test case trả thêm `can` (`edit`, `discard`, `restore`, `decide`).

## 3. Quản lý thành viên

| Hành động | Ai | Giới hạn |
|---|---|---|
| Tạo Project | Bất kỳ ai đã đăng nhập | Người tạo là Quản trị viên với đủ 3 nhiệm vụ |
| Thêm người bằng email | Quản trị viên | Email chưa có tài khoản ⇒ "Chưa đăng ký"; người đó đăng ký hoặc đăng nhập Google bằng đúng email |
| Đổi vai trò | Quản trị viên | Không đổi vai trò người tạo. Quản trị viên khác được tự hạ xuống Thành viên |
| Giao/sửa nhiệm vụ | Quản trị viên | Áp dụng cho mọi người, kể cả chính mình và người tạo |
| Xóa khỏi Project | Quản trị viên | Không xóa chính mình, không xóa người tạo |
| Rời Project | Mọi thành viên | Trừ người tạo |
| Sửa tên, mô tả | Quản trị viên | Mã Project không đổi |
| Xóa Project | Người tạo | Xóa mềm |

Mọi thay đổi trên được ghi Nhật ký.

## 4. Điều hướng

```mermaid
flowchart LR
    subgraph Rail["Thanh ngoài"]
        P[Projects]
        A[Avatar các Project]
        AI[Cài đặt AI]
        U[Thông tin cá nhân · Đăng xuất]
    end
    subgraph Nav["Thanh trong Project"]
        S0[Start up]
        D[Tổng quan]
        B[Test Case Builder]
        T[Test Suite]
        R[Simulator Runner]
        Q[Phân quyền]
    end
    P --> Nav
```

| Mục | Route (`/projects/{pid}/…`) | Hiện khi |
|---|---|---|
| Start up | `start-up` | `testcase:read` (mọi thành viên) |
| Tổng quan | `dashboard` (mặc định của `/projects/{pid}`) | mọi thành viên |
| Test Case Builder | `test-case-builder`, `test-case-builder/create`, `test-case-builder/{id}` | mọi thành viên; trang `create` chỉ dùng được với Creator |
| Test Suite | `test-suite` | mọi thành viên |
| Simulator Runner | `simulator-runs`, `simulator-runs/{id}`, `simulator-runs/{id}/cases/{caseId}` | mọi thành viên |
| Phân quyền | `users` | `member:read` (mọi thành viên) |

Chi tiết test case: `test-cases/{id}`. `test-cases` redirect về `test-suite`; `test-cases/{id}/versions/{versionId}` redirect về `test-cases/{id}`.

Đầu thanh trong Project có tên Project, vai trò, ô tìm trong Test Suite và menu **⋯** (Chỉnh sửa / Rời / Xóa Project theo quyền).

**Cài đặt AI** (thanh ngoài): API key LLM của người dùng ([23](23-user-llm-key.md)).

## 5. Từng màn

### 5.1. Đăng nhập, Đăng ký, Quên mật khẩu

Công khai: `/login`, `/register`, `/forgot-password`. Đăng ký và đặt lại mật khẩu bằng mã 6 số gửi email; nút Google hiện khi backend có `GOOGLE_CLIENT_ID`. Người được mời đăng ký bằng đúng email được mời và thấy ngay Project.

### 5.2. Projects

Danh sách Project đang tham gia, nút **Tạo Project**. Menu **⋯** mỗi thẻ:

| Vai trò trong Project | Tùy chọn |
|---|---|
| Người tạo | Chỉnh sửa, Xóa Project |
| Quản trị viên khác | Chỉnh sửa, Rời Project |
| Thành viên | Rời Project |

Xóa và Rời có hộp xác nhận.

### 5.3. Start up

Chọn nơi chạy cho Project ([22](22-shared-runtime.md)):

- **Máy CARLA mặc định** (`SHARED`): trạng thái, hàng đợi, map đã đồng bộ; không cần Bridge.
- **CARLA của bạn** (`OWN`): ghép Bridge bằng mã OTP, đồng bộ catalog ([21](21-simulator-runner-bridge.md)).

Đổi chế độ hủy mọi phiên chưa xong của chế độ cũ (có hộp xác nhận). Mọi thành viên làm được.

### 5.4. Tổng quan

- Nút "Tạo kịch bản" (chỉ Creator), trạng thái CARLA, liên kết Start up.
- Chọn khoảng thời gian; KPI; biểu đồ sinh kịch bản theo ngày (Lượt sinh / Hợp lệ) và kết quả mô phỏng theo ngày (Pass / Fail / Error).
- Thẻ "Test case" và "Duyệt & chi phí LLM" (tỷ lệ phê duyệt, chi phí, chi phí/kịch bản hợp lệ, độ trễ p50/p95).

### 5.5. Test Case Builder

| Thao tác | Ai |
|---|---|
| Xem danh sách phiên sinh, lọc theo trạng thái / người tạo / map / ngày | Mọi thành viên |
| Tạo phiên mới (sinh test case bằng Agent, [19](19-agent-sinh-kich-ban.md)) | Creator |
| Ở chi tiết phiên: Phê duyệt / Không phê duyệt từng case hoặc hàng loạt | Reviewer (case của mình cần Tự duyệt) |
| Ở chi tiết phiên: Loại bỏ case | Người tạo case, khi `PENDING` |

Case đã khóa hiện "🔒 đã khóa".

### 5.6. Chi tiết test case

| Thao tác | Ai | Điều kiện |
|---|---|---|
| Xem cấu hình, tải `.xosc`, lịch sử duyệt, các phiên đã chạy | Mọi thành viên | |
| Thanh duyệt: Phê duyệt (`A`), Không phê duyệt (`R`), Trước/Sau (`K`/`J`), tự sang case kế | Reviewer | `PENDING`; case của mình cần Tự duyệt |
| Hoàn tác quyết định vừa ghi | Người vừa quyết định | Case chưa đổi, chưa khóa |
| Sửa (`E`) | Creator hoặc Reviewer | Chưa khóa, không `DISCARDED`; lưu xong về `PENDING` |
| Menu ⋯: Loại bỏ / Khôi phục | Người tạo case | Loại bỏ khi `PENDING`, khôi phục khi `DISCARDED`; chưa khóa |

### 5.7. Test Suite

Danh sách test case `APPROVED` của chế độ đang bật, lọc theo map, tác nhân, môi trường, mức nguy hiểm, thẻ, ngày duyệt.

| Thao tác | Ai |
|---|---|
| Xem, lọc, chọn case | Mọi thành viên |
| **Simulator Runner**: chạy case đã chọn trên Bridge (`OWN`, chọn ADS) hoặc máy mặc định (`SHARED`, tối đa 10 case/phiên, 5 phiên/giờ) | Mọi thành viên |
| Xuất `.xosc` đã chọn thành ZIP (làm ở trình duyệt) | Mọi thành viên |

Case đưa vào chạy bị khóa vĩnh viễn. Chi tiết: [07](07-test-suite-and-run.md).

### 5.8. Simulator Runner

Mọi thành viên xem danh sách phiên (chỉ của chế độ đang bật), chi tiết phiên (trạng thái từng job, verdict, va chạm, TTC, lỗi) và màn từng case (Run Replay từ trace). Giao diện **không có nút hủy** phiên/job.

### 5.9. Phân quyền

| Thao tác | Ai |
|---|---|
| Xem thành viên, vai trò, nhiệm vụ | Mọi thành viên |
| Thêm thành viên (email, vai trò, nhiệm vụ) | Quản trị viên |
| Chỉnh sửa phân quyền | Quản trị viên; ô vai trò của người tạo bị khóa |
| Xóa thành viên | Quản trị viên; không hiện với chính mình và người tạo |

## 6. Ví dụ

**An — người tạo Project.** Quản trị viên, đủ 3 nhiệm vụ: sinh, sửa, duyệt (kể cả của mình), quản lý thành viên, sửa và xóa Project. Không rời được, không bị hạ vai trò.

**Bình — Quản trị viên, chưa có nhiệm vụ.** Quản lý thành viên, nhập catalog, sửa ODD; không sinh, sửa hay duyệt test case. Tự hạ xuống Thành viên hoặc rời được.

**Chi — Thành viên, nhiệm vụ Tạo.** Sinh test case, sửa, loại bỏ/khôi phục case mình tạo. Không duyệt được.

**Dũng — Thành viên, nhiệm vụ Duyệt.** Duyệt, sửa test case; case mình đã sửa thì không tự duyệt được nếu thiếu Tự duyệt. Không sinh test case.

**Em — Thành viên, chưa có nhiệm vụ.** Xem mọi màn, vẫn chạy được test case `APPROVED` và đổi chế độ chạy.

## 7. Chưa có trong giao diện

- Màn **Nhật ký hoạt động**: chỉ có API `GET /audit-logs` (`audit:read`).
- Màn quản lý bộ `test_suites` có tên.
- Nút hủy phiên/job (API `POST /run-jobs/{id}/cancel` có, không báo Bridge).
- **Nhân bản** test case ([20](20-kich-ban-khong-version.md)).
