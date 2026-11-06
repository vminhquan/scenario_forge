# 06 — Xác thực, phân quyền (RBAC) và duyệt test case

Nguồn: `backend/app/modules/identity`, `backend/app/modules/project/router.py`, `backend/app/shared/domain/policies.py`, `backend/app/shared/infrastructure/security.py`, `frontend/src/shared/auth/session-context.tsx`. Mô tả màn hình theo vai trò: [16](16-phan-quyen-va-man-hinh.md). Vòng đời test case chi tiết: [20](20-kich-ban-khong-version.md).

## 1. Xác thực

Mọi endpoint dưới `/api/v1`. Màn công khai của frontend: `/login`, `/register`, `/forgot-password`.

| Endpoint | Việc |
|---|---|
| `GET /auth/providers` | `{google_client_id}`; rỗng ⇒ frontend ẩn nút Google |
| `POST /auth/register` | Bước 1: gửi mã 6 số qua email (202). Email đã `ACTIVE` ⇒ 409. Mật khẩu, tên lưu tạm trong payload của mã, chưa đụng tới tài khoản |
| `POST /auth/register/verify` | Bước 2: mã đúng ⇒ tạo/kích hoạt user (`ACTIVE`), trả session (201) |
| `POST /auth/login` | Email + mật khẩu. Sai, không `ACTIVE` hoặc không có mật khẩu ⇒ 401 |
| `POST /auth/google` | ID token của Google Identity Services. Email phải `email_verified`. Chưa có tài khoản ⇒ tạo mới; đang `PENDING_REGISTRATION` (được mời) ⇒ kích hoạt |
| `POST /auth/password/forgot` | Gửi mã đặt lại. Luôn trả cùng một phản hồi, kể cả email không tồn tại hoặc đang chờ gửi lại (không lộ tài khoản) |
| `POST /auth/password/reset` | Mã + mật khẩu mới ⇒ đổi mật khẩu, revoke mọi refresh token |
| `POST /auth/select-project` | Cấp session mới gắn `project_id`; revoke refresh token cũ nếu gửi kèm |
| `POST /auth/refresh` | Đổi refresh token lấy session mới (rotation) |
| `POST /auth/logout` | Revoke refresh token gửi lên |
| `GET /auth/me`, `PATCH /auth/me` | Thông tin user, danh sách Project, Project đang chọn; sửa tên hiển thị |
| `POST /auth/me/password` | Đổi mật khẩu (tài khoản Google chưa có mật khẩu thì bỏ qua mật khẩu cũ). Revoke mọi refresh token trừ token hiện tại |
| `POST /auth/revoke-all` | Revoke mọi refresh token của user |

Mã email (`email_codes.py`):

- 6 chữ số, lưu HMAC-SHA256 (khóa `JWT_SECRET`), không lưu mã gốc.
- Hiệu lực 10 phút; gửi lại sau 60 s (429 kèm `retry_after_seconds`); tối đa 5 lần nhập sai rồi phải xin mã mới.
- Mã mới vô hiệu mã cũ cùng mục đích (`REGISTER` / `RESET_PASSWORD`).
- Gửi qua Resend (`RESEND_API_KEY`, `MAIL_FROM`). Không có key: `APP_ENV` development/test ghi email ra log backend, môi trường khác trả 503 `MAIL_UNAVAILABLE`.

Mật khẩu: Argon2id (`argon2-cffi`), dài 12–256 ký tự.

## 2. Token

| Token | Dạng | Thời hạn | Lưu |
|---|---|---|---|
| Access | JWT HS256, claim `sub`, `project_id`, `role`, `iat`, `exp` | `JWT_ACCESS_TTL_MINUTES` (mặc định 15) | Gửi header `Authorization: Bearer` |
| Refresh | Chuỗi ngẫu nhiên 48 byte | `JWT_REFRESH_TTL_DAYS` (mặc định 7) | DB chỉ giữ SHA-256 (`auth_sessions`) |

- Session trả về: `access_token`, `refresh_token`, `user`, `projects` (kèm quyền), `active_project`.
- Frontend lưu cả session trong `localStorage`. Refresh token gửi trong body, **không dùng cookie**. Khi access token sắp hết hạn (lúc mở trang, lúc focus lại tab) frontend gọi `/auth/refresh`; tab khác đã rotate token thì đọc lại session trong `localStorage`.
- Refresh mà Project của session không còn truy cập được ⇒ không lỗi, cấp session gắn Project `ACTIVE` đầu tiên.
- Đăng nhập, mở Project không ghi Nhật ký. Ghi: `USER_REGISTERED`, `PASSWORD_RESET`, `PASSWORD_CHANGED`.

## 3. Project hiện hành trong request

- Router theo Project mount dưới `/api/v1/projects/{project_id}/…`. `project_id` trên URL quyết định Project; ngoài prefix này mới dùng `project_id` trong token.
- Mỗi request đọc lại membership từ DB (`_project_principal`): đổi role/nhiệm vụ có hiệu lực ngay, không chờ token hết hạn.
- Project phải `ACTIVE` và chưa `deleted_at`; không phải thành viên ⇒ 403.
- WebSocket trình duyệt (không gửi được header) kiểm tra token qua `principal_from_token`, cùng quy tắc.

## 4. Role, nhiệm vụ, quyền

Hai trục, gắn theo từng Project (`project_users`):

- **Role**: `ADMIN`, `MEMBER`.
- **Responsibility**: `TESTCASE_CREATE`, `TESTCASE_REVIEW`, `TESTCASE_SELF_REVIEW`. `SELF_REVIEW` cần `REVIEW` (`validate_responsibilities` ⇒ 422).

Role `ADMIN` không tự có nhiệm vụ nào.

Ma trận (`policies.py`):

| Nguồn | Quyền |
|---|---|
| Mọi thành viên (`BASE_PERMISSIONS`) | `testcase:read`, `suite:read`, `suite:run`, `member:read` |
| `ADMIN` | `member:manage`, `project:update`, `audit:read`, `catalog:import`, `odd:manage` |
| Người tạo Project | `project:delete` |
| `TESTCASE_CREATE` | `testcase:create`, `testcase:edit`, `testcase:discard`, `suite:manage`, `catalog:import`, `odd:manage` |
| `TESTCASE_REVIEW` | `testcase:edit`, `review:decide` |
| `TESTCASE_SELF_REVIEW` | `review:decide_own` |

Quyền thực tế = hợp các dòng trên (`permissions_of`). API trả sẵn trong `ProjectSummary.permissions`; frontend dùng `can(permission)` để ẩn/hiện, backend kiểm tra lại bằng `require(permission)`.

Quyền thao tác trên **một** test case: field `can` của `TestCaseResponse` (`edit`, `discard`, `restore`, `decide`), tính bởi `actions_for` cùng logic với service.

## 5. Thành viên Project

| Hành động | Endpoint | Quyền | Ràng buộc |
|---|---|---|---|
| Tạo Project | `POST /projects` | Mọi user đăng nhập | Người tạo là `ADMIN` với cả 3 nhiệm vụ; mã `PRJ-XXXXXXXX` |
| Sửa Project | `PATCH /projects/{id}` | `project:update` | |
| Xóa Project | `DELETE /projects/{id}` | `project:delete` | Soft delete (`deleted_at`) |
| Rời Project | `POST /projects/{id}/leave` | Thành viên | Người tạo không rời được |
| Xem thành viên | `GET /projects/{id}/users` | `member:read` | |
| Thêm thành viên | `POST /projects/{id}/users` | `member:manage` | Email chưa có tài khoản ⇒ tạo user `PENDING_REGISTRATION`; người đó đăng ký (hoặc đăng nhập Google) bằng đúng email. Đã là thành viên ⇒ 409 |
| Đổi role | `PATCH /projects/{id}/users/{uid}/role` | `member:manage` | Không đổi role người tạo; Admin khác được tự hạ xuống `MEMBER` |
| Giao nhiệm vụ | `PUT /projects/{id}/users/{uid}/responsibilities` | `member:manage` | Áp dụng cả cho chính mình và người tạo |
| Xóa thành viên | `DELETE /projects/{id}/users/{uid}` | `member:manage` | Không xóa chính mình, không xóa người tạo |

Ràng buộc người tạo chỉ kiểm tra ở backend (`ensure_can_change_role`, `ensure_can_remove_member`, `ensure_can_leave`), không có trigger DB. Mọi thay đổi membership ghi Nhật ký.

## 6. Duyệt test case

Test case không có version (xem [20](20-kich-ban-khong-version.md)). Không có bước gửi duyệt, không nhận xét, không "yêu cầu chỉnh sửa". Module `backend/app/modules/review` hiện rỗng; luồng duyệt nằm trong `modules/testcase`.

```mermaid
stateDiagram-v2
    [*] --> PENDING: Builder sinh / tạo tay
    PENDING --> APPROVED: Phê duyệt
    PENDING --> REJECTED: Không phê duyệt
    PENDING --> DISCARDED: Người tạo loại bỏ
    DISCARDED --> PENDING: Người tạo khôi phục
    APPROVED --> PENDING: Sửa / hoàn tác (chưa khóa)
    REJECTED --> PENDING: Sửa / hoàn tác (chưa khóa)
```

| Thao tác | Endpoint (`/projects/{pid}/test-cases…`) | Điều kiện |
|---|---|---|
| Sửa | `PATCH /{id}`, `POST /{id}/xosc` | `testcase:edit`; chưa khóa; không `DISCARDED`. Có thay đổi ⇒ `PENDING`, `revision += 1`, `last_edited_by`. `expected_revision` lệch ⇒ 409 `REVISION_CONFLICT` |
| Phê duyệt / Không phê duyệt | `POST /{id}/decision` | `review:decide`; đang `PENDING` (khác ⇒ 409 `NOT_PENDING`); `expected_revision` lệch ⇒ 409 `REVISION_CONFLICT` |
| Duyệt hàng loạt | `POST /batch/decision` | Như trên, tối đa 200 id, kết quả từng dòng |
| Hoàn tác | `POST /{id}/decision/undo` | Quyết định mới nhất là của mình, case chưa đổi trạng thái/revision, chưa khóa ⇒ `PENDING`, đặt `undone_at` |
| Loại bỏ / Khôi phục | `POST /{id}/discard`, `/{id}/restore`, `POST /batch/discard` | `testcase:discard`, chỉ người tạo case, chưa khóa; discard cần `PENDING`, restore cần `DISCARDED` |
| Lịch sử quyết định | `GET /{id}/decisions` | `testcase:read` |

Tự duyệt (`ensure_can_decide`): case là "của mình" nếu `created_by` **hoặc** `last_edited_by` là mình; khi đó cần thêm `review:decide_own`, thiếu ⇒ 403.

Mỗi quyết định là một dòng `test_case_decisions` (`decision`, `revision`, `config_sha256`, `decided_by`, `undone_at`). Sửa case sau quyết định **không xóa** dòng cũ; chỉ xóa `decided_by/decided_at` trên case.

Khóa: đưa case vào phiên chạy ⇒ `locked_at` (vĩnh viễn). Case đã khóa không sửa, loại bỏ, khôi phục hay hoàn tác được (409 `TEST_CASE_LOCKED`). Chi tiết: [07](07-test-suite-and-run.md).
