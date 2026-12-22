from __future__ import annotations

from datetime import UTC, datetime

import jwt
from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.identity.dependencies import (
    SIGNED_IN_STATUSES,
    AuthenticatedUser,
    bearer,
    current_user,
    ensure_not_guest,
    get_user_or_404,
    membership_view,
    to_user_response,
)
from app.modules.identity.email_codes import CODE_TTL, RESEND_AFTER, consume_code, issue_code
from app.modules.identity.google import verify_google_credential
from app.modules.identity.guest import claim_guest, create_guest
from app.modules.identity.schemas import (
    AuthProviders,
    ChangePasswordRequest,
    CodeSent,
    CurrentSessionResponse,
    ForgotPasswordRequest,
    GoogleLoginRequest,
    LoginRequest,
    ProfileUpdate,
    ResetPasswordRequest,
    UserResponse,
    VerifyEmailRequest,
    ProjectSummary,
    RefreshRequest,
    RegisterRequest,
    SelectProjectRequest,
    TokenResponse,
)
from app.shared.config import get_settings
from app.shared.domain.errors import Conflict, Forbidden, TooManyRequests, Unauthorized, ValidationFailed
from app.shared.infrastructure.audit import record_audit
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import (
    AccountStatus,
    AuthSession,
    EmailCodePurpose,
    Project,
    ProjectStatus,
    ProjectUser,
    User,
)
from app.shared.infrastructure.security import (
    decode_access_token,
    hash_password,
    hash_refresh_token,
    issue_access_token,
    new_refresh_token,
    refresh_expiry,
    verify_password,
)

router = APIRouter(tags=["auth"])


async def project_summaries(session: AsyncSession, user_id: int) -> list[ProjectSummary]:
    rows = (
        await session.execute(
            select(Project, ProjectUser)
            .join(ProjectUser, ProjectUser.project_id == Project.id)
            .where(ProjectUser.user_id == user_id, Project.deleted_at.is_(None))
            .order_by(Project.name)
        )
    ).tuples().all()
    return [
        ProjectSummary(
            id=project.id,
            code=project.code,
            name=project.name,
            status=project.status,
            **membership_view(project, membership),
        )
        for project, membership in rows
    ]


async def issue_session(
    session: AsyncSession,
    user: User,
    project_id: int | None = None,
) -> TokenResponse:
    projects = await project_summaries(session, user.id)
    active = next((item for item in projects if item.id == project_id), None)
    if project_id is not None and (active is None or active.status is not ProjectStatus.ACTIVE):
        raise Forbidden("Project access is inactive or unavailable")
    if project_id is None:
        active = next((item for item in projects if item.status is ProjectStatus.ACTIVE), None)
    raw_refresh = new_refresh_token()
    session.add(
        AuthSession(
            user_id=user.id,
            project_id=active.id if active else None,
            refresh_token_hash=hash_refresh_token(raw_refresh),
            expires_at=refresh_expiry(),
        )
    )
    return TokenResponse(
        access_token=issue_access_token(
            user.id,
            active.id if active else None,
            active.role.value if active else None,
        ),
        refresh_token=raw_refresh,
        user=to_user_response(user),
        projects=projects,
        active_project=active,
    )


def active_project_from_token(credentials: HTTPAuthorizationCredentials | None) -> int | None:
    if credentials is None:
        return None
    try:
        value = decode_access_token(credentials.credentials).get("project_id")
        return int(value) if value is not None else None
    except (jwt.InvalidTokenError, TypeError, ValueError):
        return None


def guest_id_from_token(credentials: HTTPAuthorizationCredentials | None) -> int | None:
    """User trong access token hợp lệ gửi kèm khi đăng ký: nếu đó là khách thì khách được nhận (`claim_guest` kiểm tra)."""
    if credentials is None:
        return None
    try:
        return int(decode_access_token(credentials.credentials)["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        return None


def code_sent(email: str) -> CodeSent:
    return CodeSent(
        email=email,
        expires_in_seconds=int(CODE_TTL.total_seconds()),
        resend_after_seconds=int(RESEND_AFTER.total_seconds()),
    )


@router.get("/auth/providers", response_model=AuthProviders)
async def auth_providers() -> AuthProviders:
    """Các cách đăng nhập trang login hiển thị (đọc lúc chạy, nên không cần build lại frontend)."""
    settings = get_settings()
    return AuthProviders(google_client_id=settings.google_client_id or None, guest_enabled=settings.guest_enabled)


@router.post("/auth/guest", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def guest_login(request: Request, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    """"Dùng thử": tài khoản khách có project sandbox riêng, được đăng nhập ngay."""
    user = await create_guest(session, request.client.host if request.client else "unknown")
    token = await issue_session(session, user)
    await session.commit()
    return token


@router.post("/auth/register", response_model=CodeSent, status_code=status.HTTP_202_ACCEPTED)
async def register(
    body: RegisterRequest,
    session: AsyncSession = Depends(get_session),
) -> CodeSent:
    """Bước 1: gửi mail mã để chứng minh địa chỉ tồn tại và thuộc về người dùng. Gọi lại thì gửi lại mã."""
    email = body.email.lower()
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None and user.account_status is not AccountStatus.PENDING_REGISTRATION:
        raise Conflict("Email is already registered")
    # Tài khoản không đổi gì (user được mời có thể đang PENDING) cho đến khi mã được xác nhận.
    await issue_code(session, email, EmailCodePurpose.REGISTER, {
        "password_hash": hash_password(body.password), "display_name": body.display_name,
    })
    await session.commit()
    return code_sent(email)


@router.post("/auth/register/verify", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def verify_registration(
    body: VerifyEmailRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    """Bước 2: mã đã gửi mail kích hoạt tài khoản và đăng nhập người dùng.

    Nếu gửi kèm access token của khách, khách trở thành tài khoản này và giữ project sandbox."""
    email = body.email.lower()
    code = await consume_code(session, email, EmailCodePurpose.REGISTER, body.code)
    user = await session.scalar(select(User).where(User.email == email).with_for_update())
    if user is None:
        user = await claim_guest(session, guest_id_from_token(credentials), email)
    if user is None:
        user = User(email=email, account_status=AccountStatus.ACTIVE)
        session.add(user)
    elif user.account_status not in (AccountStatus.PENDING_REGISTRATION, AccountStatus.GUEST):
        raise Conflict("Email is already registered")
    user.password_hash = code.payload["password_hash"]
    user.display_name = code.payload["display_name"]
    user.account_status = AccountStatus.ACTIVE
    await session.flush()
    token = await issue_session(session, user)
    await record_audit(
        session,
        project_id=token.active_project.id if token.active_project else None,
        actor_user_id=user.id,
        action="USER_REGISTERED",
        entity_type="USER",
        entity_id=user.id,
    )
    await session.commit()
    return token


@router.post("/auth/password/forgot", response_model=CodeSent, status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    body: ForgotPasswordRequest,
    session: AsyncSession = Depends(get_session),
) -> CodeSent:
    """Gửi mail mã đặt lại. Response giống nhau dù email có tài khoản hay không (chống dò tài khoản)."""
    email = body.email.lower()
    user = await session.scalar(select(User).where(User.email == email))
    if user is not None and user.account_status is AccountStatus.ACTIVE:
        try:
            await issue_code(session, email, EmailCodePurpose.RESET_PASSWORD)
        except TooManyRequests:
            # Vừa gửi mã cách đây ít lâu; chỉ trả 429 cho tài khoản thật sẽ làm lộ chúng.
            return code_sent(email)
        await session.commit()
    return code_sent(email)


@router.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    body: ResetPasswordRequest,
    session: AsyncSession = Depends(get_session),
) -> Response:
    email = body.email.lower()
    await consume_code(session, email, EmailCodePurpose.RESET_PASSWORD, body.code)
    user = await session.scalar(select(User).where(User.email == email).with_for_update())
    if user is None or user.account_status is not AccountStatus.ACTIVE:
        raise ValidationFailed("Mã đã hết hạn hoặc không tồn tại. Hãy gửi lại mã mới.")
    user.password_hash = hash_password(body.new_password)
    # Ai biết mật khẩu cũ đều bị đăng xuất ở mọi nơi.
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(session, project_id=None, actor_user_id=user.id, action="PASSWORD_RESET", entity_type="USER", entity_id=user.id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/google", response_model=TokenResponse)
async def google_login(
    body: GoogleLoginRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    """Đăng nhập bằng Google ID token. Email Google đã xác minh mà chưa có tài khoản thì được tạo tài khoản
    (dùng tài khoản khách đang đăng nhập, khi có gửi kèm access token của khách)."""
    identity = await verify_google_credential(body.credential)
    user = await session.scalar(
        select(User).where(User.email == identity.email).options(selectinload(User.project_links)).with_for_update()
    )
    created = user is None
    if user is None:
        user = await claim_guest(session, guest_id_from_token(credentials), identity.email)
        if user is not None:
            user.display_name = identity.name or identity.email.split("@")[0]
            user.account_status = AccountStatus.ACTIVE
    if user is None:
        user = User(email=identity.email, display_name=identity.name or identity.email.split("@")[0],
                    account_status=AccountStatus.ACTIVE)
        session.add(user)
        await session.flush()
    elif user.account_status is AccountStatus.PENDING_REGISTRATION:
        # Được mời trước khi đăng ký: Google đã xác minh địa chỉ, nên lời mời được nhận.
        user.account_status = AccountStatus.ACTIVE
        user.display_name = user.display_name or identity.name
    elif user.account_status is not AccountStatus.ACTIVE:
        raise Unauthorized("User is inactive or unavailable")
    token = await issue_session(session, user)
    if created:
        await record_audit(session, project_id=None, actor_user_id=user.id, action="USER_REGISTERED",
                           entity_type="USER", entity_id=user.id, after_data={"provider": "google"})
    await session.commit()
    return token


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    user = await session.scalar(
        select(User)
        .where(User.email == body.email.lower())
        .options(selectinload(User.project_links))
    )
    if (
        user is None
        or user.account_status is not AccountStatus.ACTIVE
        or user.password_hash is None
        or not verify_password(body.password, user.password_hash)
    ):
        raise Unauthorized("Invalid email or password")
    # Đăng nhập không đổi dữ liệu project, nên không ghi vào audit log.
    token = await issue_session(session, user)
    await session.commit()
    return token


@router.post("/auth/select-project", response_model=TokenResponse)
async def select_project(
    body: SelectProjectRequest,
    authenticated: AuthenticatedUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    user = await get_user_or_404(session, authenticated.id)
    token = await issue_session(session, user, body.project_id)
    if body.refresh_token:
        previous = await session.scalar(
            select(AuthSession)
            .where(
                AuthSession.refresh_token_hash == hash_refresh_token(body.refresh_token),
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
            )
            .with_for_update()
        )
        if previous is not None:
            previous.revoked_at = datetime.now(UTC)
    # Mở một project không đổi gì, nên không ghi vào audit log.
    await session.commit()
    return token


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    token_hash = hash_refresh_token(body.refresh_token)
    auth_session = await session.scalar(
        select(AuthSession)
        .where(AuthSession.refresh_token_hash == token_hash)
        .with_for_update()
    )
    if (
        auth_session is None
        or auth_session.revoked_at
        or auth_session.expires_at < datetime.now(UTC)
    ):
        raise Unauthorized("Refresh token is invalid or expired")
    user = await get_user_or_404(session, auth_session.user_id)
    if user.account_status not in SIGNED_IN_STATUSES:
        raise Unauthorized("User is inactive or unavailable")
    auth_session.revoked_at = datetime.now(UTC)
    auth_session.last_used_at = datetime.now(UTC)
    try:
        token = await issue_session(session, user, auth_session.project_id)
    except Forbidden:
        # Project của session đã bị archive hoặc quyền thành viên bị thu hồi: giữ user đăng nhập và
        # chuyển sang project active đầu tiên, thay vì để mọi lần refresh sau đều lỗi.
        token = await issue_session(session, user, None)
    await session.commit()
    return token


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: RefreshRequest, session: AsyncSession = Depends(get_session)) -> Response:
    auth_session = await session.scalar(
        select(AuthSession).where(
            AuthSession.refresh_token_hash == hash_refresh_token(body.refresh_token)
        )
    )
    if auth_session and auth_session.revoked_at is None:
        auth_session.revoked_at = datetime.now(UTC)
        await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me", response_model=CurrentSessionResponse)
async def me(
    authenticated: AuthenticatedUser = Depends(current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> CurrentSessionResponse:
    user = await get_user_or_404(session, authenticated.id)
    projects = await project_summaries(session, user.id)
    active_id = active_project_from_token(credentials)
    return CurrentSessionResponse(
        user=to_user_response(user),
        projects=projects,
        active_project=next((item for item in projects if item.id == active_id), None),
    )


@router.patch("/auth/me", response_model=UserResponse)
async def update_profile(
    body: ProfileUpdate,
    authenticated: AuthenticatedUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> UserResponse:
    user = await get_user_or_404(session, authenticated.id)
    user.display_name = body.display_name.strip()
    await session.commit()
    return to_user_response(user)


@router.post("/auth/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: ChangePasswordRequest,
    authenticated: AuthenticatedUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    ensure_not_guest(authenticated)
    user = await get_user_or_404(session, authenticated.id)
    if user.password_hash is not None and not verify_password(body.current_password or "", user.password_hash):
        raise ValidationFailed("Mật khẩu hiện tại không đúng.")
    user.password_hash = hash_password(body.new_password)
    keep = hash_refresh_token(body.refresh_token) if body.refresh_token else None
    await session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
            *( [AuthSession.refresh_token_hash != keep] if keep else [] ),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    await record_audit(session, project_id=None, actor_user_id=user.id, action="PASSWORD_CHANGED", entity_type="USER", entity_id=user.id)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/auth/revoke-all", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_all(
    authenticated: AuthenticatedUser = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await session.execute(
        update(AuthSession)
        .where(AuthSession.user_id == authenticated.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
