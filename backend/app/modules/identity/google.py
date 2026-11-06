"""Verifies Google Identity Services ID tokens ("Sign in with Google") against Google's published keys."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

import jwt

from app.shared.config import get_settings
from app.shared.domain.errors import Unauthorized, ValidationFailed

GOOGLE_CERTS = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
# Caches Google's signing keys between requests (they rotate rarely).
_keys = jwt.PyJWKClient(GOOGLE_CERTS, cache_keys=True, lifespan=3600)


@dataclass(frozen=True)
class GoogleIdentity:
    email: str
    name: str | None


def _verify(credential: str, client_id: str) -> dict:
    key = _keys.get_signing_key_from_jwt(credential).key
    claims = jwt.decode(credential, key, algorithms=["RS256"], audience=client_id, options={"require": ["exp", "iss", "aud"]})
    if claims["iss"] not in GOOGLE_ISSUERS:
        raise jwt.InvalidIssuerError("Not issued by Google")
    return claims


async def verify_google_credential(credential: str) -> GoogleIdentity:
    client_id = get_settings().google_client_id
    if not client_id:
        raise ValidationFailed("Đăng nhập Google chưa được bật (GOOGLE_CLIENT_ID).")
    try:
        # PyJWKClient fetches over blocking urllib: keep it off the event loop.
        claims = await asyncio.to_thread(_verify, credential, client_id)
    except (jwt.PyJWTError, OSError) as exc:
        raise Unauthorized("Không xác thực được tài khoản Google.") from exc
    # Only addresses Google has verified may sign in to (or claim) an account with that email.
    if not claims.get("email") or claims.get("email_verified") is not True:
        raise Unauthorized("Email Google chưa được xác minh.")
    return GoogleIdentity(email=str(claims["email"]).lower(), name=claims.get("name"))
