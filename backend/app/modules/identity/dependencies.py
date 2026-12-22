from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Depends, Path, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.schemas import UserResponse
from app.shared.domain.errors import Forbidden, NotFound, Unauthorized
from app.shared.domain.policies import permissions_of, require_permission
from app.shared.infrastructure.db import get_session
from app.shared.infrastructure.models import (
    AccountStatus,
    Project,
    ProjectStatus,
    ProjectUser,
    ResponsibilityCode,
    RoleCode,
    User,
)
from app.shared.infrastructure.security import decode_access_token

bearer = HTTPBearer(auto_error=False)

# Các tài khoản được giữ session: khách dùng app như thành viên cho đến khi đăng ký hoặc hết hạn.
SIGNED_IN_STATUSES = frozenset({AccountStatus.ACTIVE, AccountStatus.GUEST})


@dataclass(frozen=True)
class AuthenticatedUser:
    id: int
    email: str
    is_guest: bool = False


@dataclass(frozen=True)
class Principal:
    id: int
    email: str
    project_id: int
    role: RoleCode
    responsibilities: frozenset[ResponsibilityCode]
    is_project_owner: bool
    is_guest: bool = False

    @property
    def permissions(self) -> frozenset[str]:
        return permissions_of(self.role, self.responsibilities, is_owner=self.is_project_owner)


async def _authenticated_user(
    credentials: HTTPAuthorizationCredentials | None,
    session: AsyncSession,
) -> tuple[AuthenticatedUser, dict]:
    if credentials is None:
        raise Unauthorized("Authentication is required")
    try:
        payload = decode_access_token(credentials.credentials)
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError) as exc:
        raise Unauthorized("Invalid or expired access token") from exc
    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None or user.account_status not in SIGNED_IN_STATUSES:
        raise Unauthorized("User is inactive or unavailable")
    return AuthenticatedUser(id=user.id, email=user.email, is_guest=user.account_status is AccountStatus.GUEST), payload


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> AuthenticatedUser:
    user, _ = await _authenticated_user(credentials, session)
    return user


def project_path_param(project_id: int = Path(ge=1, description="Project the request belongs to")) -> int:
    """Khai báo trên mọi router theo project (/projects/{project_id}/…) để id được kiểm tra và có trong tài liệu."""
    return project_id


async def current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    user, payload = await _authenticated_user(credentials, session)
    # Project trong URL quyết định request tác động lên project nào (quyền thành viên được kiểm tra bên dưới).
    # Các route ngoài /projects/{project_id}/ dùng project đã chọn trong token.
    try:
        project_id = int(request.path_params.get("project_id") or payload["project_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise Forbidden("Select an active project before using this resource") from exc
    return await _project_principal(session, user, project_id)


async def principal_from_token(session: AsyncSession, token: str | None, project_id: int) -> Principal:
    """Kiểm tra giống `current_principal`, dành cho bên gọi không gửi được header (WebSocket của trình duyệt)."""
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token) if token else None
    user, _ = await _authenticated_user(credentials, session)
    return await _project_principal(session, user, project_id)


async def _project_principal(session: AsyncSession, user: AuthenticatedUser, project_id: int) -> Principal:
    # Role và responsibilities được đọc ở mọi request để thay đổi của admin có hiệu lực ngay,
    # không phải đợi access token hết hạn.
    row = (
        await session.execute(
            select(ProjectUser, Project.created_by)
            .join(Project, Project.id == ProjectUser.project_id)
            .where(
                ProjectUser.project_id == project_id,
                ProjectUser.user_id == user.id,
                Project.status == ProjectStatus.ACTIVE,
                Project.deleted_at.is_(None),
            )
        )
    ).tuples().first()
    if row is None:
        raise Forbidden("Project access is inactive or unavailable")
    membership, owner_id = row
    return Principal(
        id=user.id,
        email=user.email,
        project_id=project_id,
        role=membership.role,
        responsibilities=membership.responsibilities,
        is_project_owner=owner_id == user.id,
        is_guest=user.is_guest,
    )


def ensure_not_guest(actor: AuthenticatedUser | Principal) -> None:
    """Khách chỉ ở trong sandbox: không tạo project, thành viên, Bridge riêng hay mật khẩu."""
    if actor.is_guest:
        raise Forbidden("Tài khoản khách không dùng được tính năng này: hãy đăng ký để tiếp tục", {"reason": "GUEST"})


def require(permission: str):
    async def dependency(principal: Principal = Depends(current_principal)) -> Principal:
        require_permission(principal.permissions, permission)
        return principal

    return dependency


async def get_user_or_404(session: AsyncSession, user_id: int) -> User:
    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None:
        raise NotFound("User not found")
    return user


def to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        account_status=user.account_status,
        has_password=user.password_hash is not None,
    )


def membership_view(project: Project, membership: ProjectUser) -> dict:
    """Role, responsibilities và quyền thực tế của một thành viên, dùng cho response của API."""
    responsibilities = membership.responsibilities
    is_owner = project.created_by == membership.user_id
    return {
        "role": membership.role,
        "responsibilities": sorted(responsibilities, key=lambda item: item.value),
        "is_owner": is_owner,
        "permissions": sorted(permissions_of(membership.role, responsibilities, is_owner=is_owner)),
    }
