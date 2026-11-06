from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.identity.email_codes import code_hash
from app.modules.identity.schemas import ResetPasswordRequest, VerifyEmailRequest
from app.shared.infrastructure.models import EmailCodePurpose


def test_code_hash_is_bound_to_email_and_purpose() -> None:
    register = code_hash("a@x.vn", EmailCodePurpose.REGISTER, "123456")
    assert register == code_hash("a@x.vn", EmailCodePurpose.REGISTER, "123456")
    assert register != code_hash("a@x.vn", EmailCodePurpose.RESET_PASSWORD, "123456")
    assert register != code_hash("b@x.vn", EmailCodePurpose.REGISTER, "123456")
    assert "123456" not in register


def test_codes_must_be_six_digits_and_new_passwords_twelve_characters() -> None:
    assert VerifyEmailRequest(email="a@x.vn", code=" 123456 ").code.strip() == "123456"
    with pytest.raises(ValidationError):
        VerifyEmailRequest(email="a@x.vn", code="12345a")
    with pytest.raises(ValidationError):
        ResetPasswordRequest(email="a@x.vn", code="123456", new_password="short")
