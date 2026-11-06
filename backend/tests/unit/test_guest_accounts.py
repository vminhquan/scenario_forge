"""Guest accounts: try the app without signing up (docs/24-guest-accounts.md)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.identity import guest
from app.modules.identity.dependencies import SIGNED_IN_STATUSES, AuthenticatedUser, ensure_not_guest
from app.modules.identity.schemas import UserResponse
from app.modules.llm import service
from app.shared.config import get_settings
from app.shared.domain.errors import Forbidden, TooManyRequests
from app.shared.infrastructure.models import AccountStatus


@pytest.fixture()
def system_key(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", "sk-system-key-0123456789")
    monkeypatch.setattr(settings, "system_llm_enabled", True)


def quota(monkeypatch, left, row=None) -> None:
    async def guest_quota_left(session, user_id):
        return left
    async def credential(session, user_id):
        return row
    monkeypatch.setattr(service, "guest_quota_left", guest_quota_left)
    monkeypatch.setattr(service, "credential", credential)


def test_guests_hold_sessions_but_suspended_users_do_not() -> None:
    assert AccountStatus.GUEST in SIGNED_IN_STATUSES and AccountStatus.ACTIVE in SIGNED_IN_STATUSES
    assert AccountStatus.SUSPENDED not in SIGNED_IN_STATUSES
    assert AccountStatus.PENDING_REGISTRATION not in SIGNED_IN_STATUSES


def test_the_placeholder_email_is_a_valid_but_undeliverable_address() -> None:
    email = f"guest-0123456789ab@{guest.GUEST_EMAIL_DOMAIN}"
    assert guest.is_guest_email(email) and not guest.is_guest_email("ban@example.org")
    # API responses validate emails with EmailStr, which rejects .invalid / .local.
    assert UserResponse(id=1, email=email, display_name="Khách", account_status=AccountStatus.GUEST).email == email


def test_guests_are_kept_out_of_member_only_features() -> None:
    with pytest.raises(Forbidden) as caught:
        ensure_not_guest(AuthenticatedUser(id=1, email="g@guest.example.com", is_guest=True))
    assert caught.value.details == {"reason": "GUEST"}
    ensure_not_guest(AuthenticatedUser(id=2, email="ban@example.org"))


def test_guests_generate_on_the_system_key_until_the_quota_is_used(system_key, monkeypatch) -> None:
    quota(monkeypatch, 2)
    assert asyncio.run(service.resolve(None, 1)) == (None, "system")
    quota(monkeypatch, 0)
    with pytest.raises(service.LlmKeyRequired) as caught:
        asyncio.run(service.resolve(None, 1))
    assert caught.value.details == {"reason": "GUEST_QUOTA"}
    # A guest who saves their own key keeps generating.
    own = SimpleNamespace(api_key_encrypted=service.encrypt("sk-user-0123456789abcdefgh"), model="gpt-4o-mini")
    quota(monkeypatch, 0, own)
    assert asyncio.run(service.resolve(None, 1))[1] == "user"


def test_guest_creation_is_capped_per_ip() -> None:
    limiter = guest._IpLimiter()
    for _ in range(3):
        limiter.hit("203.0.113.7", 3)
    with pytest.raises(TooManyRequests):
        limiter.hit("203.0.113.7", 3)
    limiter.hit("203.0.113.8", 3)


def test_guest_mode_can_be_switched_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "guest_enabled", False)
    with pytest.raises(Forbidden):
        asyncio.run(guest.create_guest(None, "203.0.113.7"))
