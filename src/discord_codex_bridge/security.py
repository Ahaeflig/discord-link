from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import pyotp

from .config import Settings


@dataclass(slots=True)
class AuthorizationResult:
    allowed: bool
    reason: str | None = None


def is_user_allowed(
    *,
    user_id: int,
    role_ids: Iterable[int],
    channel_id: int,
    settings: Settings,
) -> AuthorizationResult:
    if channel_id not in settings.bridge_channel_ids:
        return AuthorizationResult(False, "This channel is not authorized for bridge control.")

    if user_id in settings.allowed_user_ids:
        return AuthorizationResult(True)

    if settings.allowed_role_ids and set(role_ids).intersection(settings.allowed_role_ids):
        return AuthorizationResult(True)

    return AuthorizationResult(False, "You are not on the bridge allowlist.")


def verify_totp_if_enabled(settings: Settings, totp_code: str | None) -> AuthorizationResult:
    if not settings.control_totp_secret:
        return AuthorizationResult(True)

    if not totp_code:
        return AuthorizationResult(False, "TOTP code is required for this command.")

    totp = pyotp.TOTP(settings.control_totp_secret)
    if totp.verify(totp_code, valid_window=1):
        return AuthorizationResult(True)

    return AuthorizationResult(False, "Invalid TOTP code.")
