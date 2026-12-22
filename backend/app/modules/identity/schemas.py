from pydantic import BaseModel, EmailStr, Field

from app.shared.infrastructure.models import (
    AccountStatus,
    ProjectStatus,
    ResponsibilityCode,
    RoleCode,
)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=160)


class CodeSent(BaseModel):
    """Đã gửi mail mã 6 chữ số (hoặc, khi đặt lại mật khẩu cho địa chỉ không tồn tại, lặng lẽ không gửi)."""
    email: EmailStr
    expires_in_seconds: int
    resend_after_seconds: int


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\s*\d{6}\s*$")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\s*\d{6}\s*$")
    new_password: str = Field(min_length=12, max_length=256)


class GoogleLoginRequest(BaseModel):
    # ID token do Google Identity Services trả về trên trình duyệt.
    credential: str = Field(min_length=20, max_length=4096)


class AuthProviders(BaseModel):
    google_client_id: str | None
    # "Dùng thử không cần đăng nhập" (POST /auth/guest).
    guest_enabled: bool = False


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)


class ChangePasswordRequest(BaseModel):
    # Null với tài khoản tạo bằng Google, chưa từng có mật khẩu.
    current_password: str | None = Field(default=None, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)
    # Session của chính bên gọi vẫn đăng nhập; mọi session khác bị thu hồi.
    refresh_token: str | None = Field(default=None, max_length=512)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class SelectProjectRequest(BaseModel):
    project_id: int = Field(gt=0)
    # Nếu có, session trước của bên gọi bị thu hồi để việc đổi project không làm lộ refresh token còn hiệu lực.
    refresh_token: str | None = Field(default=None, max_length=512)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    display_name: str | None
    account_status: AccountStatus
    # False với tài khoản chỉ dùng Google: khi đó "đổi mật khẩu" không cần mật khẩu hiện tại.
    has_password: bool = True


class ProjectSummary(BaseModel):
    id: int
    code: str
    name: str
    status: ProjectStatus
    role: RoleCode
    responsibilities: list[ResponsibilityCode]
    is_owner: bool
    # Quyền thực tế, để client không phải lặp lại ma trận phân quyền.
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str
    user: UserResponse
    projects: list[ProjectSummary]
    active_project: ProjectSummary | None


class CurrentSessionResponse(BaseModel):
    user: UserResponse
    projects: list[ProjectSummary]
    active_project: ProjectSummary | None
