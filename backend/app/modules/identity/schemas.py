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
    """A 6-digit code was mailed (or, for an unknown address on password reset, silently not)."""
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
    # ID token returned by Google Identity Services in the browser.
    credential: str = Field(min_length=20, max_length=4096)


class AuthProviders(BaseModel):
    google_client_id: str | None
    # "Dùng thử không cần đăng nhập" (POST /auth/guest).
    guest_enabled: bool = False


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)


class ChangePasswordRequest(BaseModel):
    # Null for accounts created with Google that never had a password.
    current_password: str | None = Field(default=None, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)
    # The caller's own session stays signed in; every other session is revoked.
    refresh_token: str | None = Field(default=None, max_length=512)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20)


class SelectProjectRequest(BaseModel):
    project_id: int = Field(gt=0)
    # When provided, the caller's previous session is revoked so project switches do not leak live refresh tokens.
    refresh_token: str | None = Field(default=None, max_length=512)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    display_name: str | None
    account_status: AccountStatus
    # False for Google-only accounts: "change password" then needs no current password.
    has_password: bool = True


class ProjectSummary(BaseModel):
    id: int
    code: str
    name: str
    status: ProjectStatus
    role: RoleCode
    responsibilities: list[ResponsibilityCode]
    is_owner: bool
    # Effective permissions so clients do not duplicate the policy matrix.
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
