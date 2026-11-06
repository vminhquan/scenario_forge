"""Cài đặt AI: users' own OpenAI key and model (docs/23-user-llm-key.md)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.llm import service
from app.shared.config import get_settings


@pytest.fixture()
def system(monkeypatch):
    """Switch the system key on/off for one test."""
    def set_on(on: bool) -> None:
        settings = get_settings()
        monkeypatch.setattr(settings, "openai_api_key", "sk-system-key-0123456789" if on else None)
        monkeypatch.setattr(settings, "system_llm_enabled", on)
    return set_on


def stored(monkeypatch, row) -> None:
    async def credential(session, user_id):
        return row
    async def not_a_guest(session, user_id):
        return None
    monkeypatch.setattr(service, "credential", credential)
    monkeypatch.setattr(service, "guest_quota_left", not_a_guest)


def test_keys_are_encrypted_and_only_a_hint_is_shown() -> None:
    key = "sk-proj-abcdefghijklmnopqrstuvwxyz1234"
    token = service.encrypt(key)
    assert key not in token and service.decrypt(token) == key
    assert service.hint(key) == "sk-…1234"
    assert service.decrypt("not-a-token") is None


def test_the_system_switch_needs_both_the_flag_and_a_key(system, monkeypatch) -> None:
    system(True)
    assert get_settings().system_llm_on
    monkeypatch.setattr(get_settings(), "openai_api_key", None)
    assert not get_settings().system_llm_on  # OPENAI_ENABLED=true but the workflow blanked no key: still off
    system(False)
    assert not get_settings().system_llm_on


def test_own_key_wins_and_without_one_the_system_key_or_nothing(system, monkeypatch) -> None:
    row = SimpleNamespace(api_key_encrypted=service.encrypt("sk-user-0123456789abcdefgh"), model="gpt-4.1-mini",
                          key_hint="sk-…efgh", validated_at=None)
    for on in (True, False):
        system(on)
        stored(monkeypatch, row)
        assert asyncio.run(service.resolve(None, 1)) == ({"api_key": "sk-user-0123456789abcdefgh", "model": "gpt-4.1-mini"}, "user")
    stored(monkeypatch, None)
    system(True)
    assert asyncio.run(service.resolve(None, 1)) == (None, "system")
    system(False)
    with pytest.raises(service.LlmKeyRequired):
        asyncio.run(service.resolve(None, 1))
    view = service.view(None)
    assert view["required"] and not view["configured"] and view["source"] is None and view["effective_model"] is None


def test_only_chat_models_are_offered_suggested_first() -> None:
    ids = ["whisper-1", "gpt-4o-audio-preview", "text-embedding-3-small", "gpt-4.1", "gpt-4o-mini", "o3-mini", "gpt-image-1", "gpt-4o-realtime-preview"]
    assert service.chat_models(ids) == ["gpt-4o-mini", "gpt-4.1", "o3-mini"]


def test_saving_checks_the_model_against_what_the_key_may_use(monkeypatch) -> None:
    stored(monkeypatch, None)

    async def models(key):
        return ["gpt-4o-mini", "gpt-4.1"]
    monkeypatch.setattr(service, "list_models", models)
    monkeypatch.setattr(service, "limiter", service._Limiter(limit=10))
    with pytest.raises(service.LlmModelUnavailable):
        asyncio.run(service.save(SimpleNamespace(), 1, "sk-user-0123456789abcdefgh", "gpt-5-turbo"))
    with pytest.raises(service.LlmKeyRequired):
        asyncio.run(service.save(SimpleNamespace(), 1, "  ", "gpt-4o-mini"))


def test_key_checks_are_rate_limited() -> None:
    limiter = service._Limiter(limit=2, window_s=60)
    limiter.hit(1)
    limiter.hit(1)
    with pytest.raises(service.RateLimited):
        limiter.hit(1)
    limiter.hit(2)
