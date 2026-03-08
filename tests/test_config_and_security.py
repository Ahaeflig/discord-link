from __future__ import annotations

import pyotp
import pytest

from discord_codex_bridge.config import (
    _parse_timeout_seconds,
    parse_bool,
    parse_csv_ids,
    parse_workspace_profiles,
)
from discord_codex_bridge.security import is_user_allowed, verify_totp_if_enabled


class DummySettings:
    def __init__(self) -> None:
        self.bridge_channel_ids = {100}
        self.allowed_user_ids = {1}
        self.allowed_role_ids = {200}
        self.control_totp_secret = None


def test_parse_csv_ids() -> None:
    assert parse_csv_ids("1, 2,3") == {1, 2, 3}
    assert parse_csv_ids(None) == set()


def test_parse_bool() -> None:
    assert parse_bool("true", default=False) is True
    assert parse_bool("0", default=True) is False
    assert parse_bool(None, default=True) is True


def test_parse_timeout_seconds_zero_disables_timeout() -> None:
    assert _parse_timeout_seconds("0", default=240, name="CODEX_EXEC_TIMEOUT_SECONDS") is None


def test_parse_workspace_profiles_defaults(tmp_path) -> None:
    profiles = parse_workspace_profiles(None, fallback_cwd=tmp_path)
    assert set(profiles) == {"default"}
    assert profiles["default"].cwd == tmp_path.resolve()


def test_parse_workspace_profiles_explicit(tmp_path) -> None:
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()

    raw = f"alpha={repo_a},beta={repo_b}"
    profiles = parse_workspace_profiles(raw, fallback_cwd=tmp_path)

    assert set(profiles) == {"alpha", "beta"}
    assert profiles["alpha"].cwd == repo_a.resolve()
    assert profiles["beta"].cwd == repo_b.resolve()


def test_parse_workspace_profiles_rejects_relative_paths(tmp_path) -> None:
    with pytest.raises(ValueError):
        parse_workspace_profiles("alpha=relative/path", fallback_cwd=tmp_path)


def test_is_user_allowed_by_user_id() -> None:
    settings = DummySettings()
    auth = is_user_allowed(user_id=1, role_ids=set(), channel_id=100, settings=settings)
    assert auth.allowed is True


def test_is_user_allowed_by_role() -> None:
    settings = DummySettings()
    auth = is_user_allowed(user_id=2, role_ids={200}, channel_id=100, settings=settings)
    assert auth.allowed is True


def test_is_user_denied_wrong_channel() -> None:
    settings = DummySettings()
    auth = is_user_allowed(user_id=1, role_ids=set(), channel_id=999, settings=settings)
    assert auth.allowed is False


def test_totp_verification() -> None:
    settings = DummySettings()
    settings.control_totp_secret = pyotp.random_base32()

    code = pyotp.TOTP(settings.control_totp_secret).now()
    ok = verify_totp_if_enabled(settings, code)
    bad = verify_totp_if_enabled(settings, "000000")

    assert ok.allowed is True
    assert bad.allowed is False
