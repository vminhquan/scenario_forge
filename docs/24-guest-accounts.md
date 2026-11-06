# 24 — Tài khoản khách (Dùng thử không cần đăng nhập)

Người dùng bấm **"Dùng thử không cần đăng nhập"** ở trang đăng nhập/đăng ký. Hệ thống tạo ngay một tài khoản khách và đăng nhập luôn.

## Mô hình

Guest là một dòng `users` thật:

| Trường | Giá trị |
|---|---|
| `account_status` | `GUEST` (migration `0018_guest_accounts`) |
| `email` | `guest-<12 hex>@guest.example.com`: không nhận được mail, nhưng vẫn hợp lệ với `EmailStr` (`.invalid` / `.local` bị từ chối) |
| `password_hash` | `NULL` |

Mỗi guest có **một project sandbox** (`GUEST-<hex>`, `runtime_mode = SHARED`). Guest là owner và có vai trò `ADMIN` với đủ responsibility, nên mọi route theo project chạy như của member bình thường.

## Giới hạn

| Tính năng | Guest |
|---|---|
| Tạo / sửa / review test case, Builder | Được |
| Sinh kịch bản bằng key hệ thống | Tối đa `GUEST_LLM_QUOTA` lần (mặc định 5). Đếm theo `agent_calls` có `llm_source = 'system'`. Hết lượt thì trả `409 LLM_KEY_REQUIRED` với `details.reason = "GUEST_QUOTA"` |
| Sinh kịch bản bằng key cá nhân (Cài đặt AI) | Được, không giới hạn |
| Chạy CARLA trên máy shared | Được, chung giới hạn `SHARED_RUN_MAX_CASES` và `SHARED_RUNS_PER_USER_PER_HOUR` |
| Pair Bridge riêng, chuyển sang `OWN` | `403` (`details.reason = "GUEST"`) |
| Tạo / xoá project, thêm member, đổi mật khẩu | `403` (`details.reason = "GUEST"`) |

Mỗi IP chỉ tạo được `GUEST_CREATIONS_PER_IP_PER_HOUR` guest mỗi giờ (mặc định 3; `0` = không giới hạn). Bộ đếm nằm trong bộ nhớ của từng process và không áp dụng khi `APP_ENV` là `development` hoặc `test`. `GUEST_ENABLED=false` sẽ tắt chế độ này và ẩn nút trên giao diện.

## Đăng ký (giữ dữ liệu)

Banner trong app dẫn tới `/register`. Frontend gửi kèm access token của guest vào:

- `POST /auth/register/verify`, hoặc
- `POST /auth/google`.

Nếu email mới **chưa có tài khoản**, chính dòng guest sẽ được đổi email, mật khẩu và status thành `ACTIVE`. Project sandbox vẫn giữ nguyên. Các phiên guest khác bị thu hồi. Audit ghi `GUEST_CLAIMED`.

Nếu email đã có tài khoản (kể cả đang được mời), luồng đăng ký chạy như bình thường. Khi đó dữ liệu guest **không** được gộp vào tài khoản đó.

## Dọn dữ liệu

`guest_cleanup_loop` chạy mỗi giờ trong backend. Guest bị xử lý khi `auth_sessions` mới nhất (mỗi lần refresh tạo một session mới), hoặc `users.created_at` nếu chưa có session, cũ hơn `GUEST_RETENTION_DAYS` ngày (mặc định 7). Khi đó:

- user chuyển sang `SUSPENDED`;
- project bị xoá mềm (`deleted_at`);
- các session bị thu hồi;
- audit ghi `GUEST_EXPIRED`.

Hiện chưa xoá cứng dữ liệu, giống như xoá project thường.

## API

`POST /api/v1/auth/guest` → `201 TokenResponse`. Cấu trúc giống `/auth/login`, trong đó `user.account_status = "GUEST"` và `active_project` là project sandbox. Trả `429` nếu vượt giới hạn IP, `403` nếu chế độ khách đang tắt.

`GET /auth/providers` trả thêm `guest_enabled`. `GET /me/llm` trả thêm `guest_quota_left` (`null` với member).
