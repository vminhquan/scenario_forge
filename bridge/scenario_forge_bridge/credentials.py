"""Device token storage: OS keychain (Windows Credential Manager / Secret Service on Ubuntu) via `keyring`.

Headless Ubuntu servers often have no Secret Service; the token then goes to a file only the user can read.
"""
from __future__ import annotations

import os
import stat

import keyring
from keyring.errors import KeyringError, NoKeyringError

from scenario_forge_bridge.config import APP_NAME, config_dir

KEY = "device-token"
# Parked tokens while the machine works in the other mode: the default (shared) CARLA machine's token while it is paired
# to a project, and the paired Bridge's token while it serves as the default machine again. Always in files: the
# systemd service of the default machine has no keychain.
SHARED_KEY = "shared-device-token"
PROJECT_KEY = "project-device-token"


def _file(key: str = KEY):
    return config_dir() / key


def _keyring_usable() -> bool:
    if os.environ.get("SF_BRIDGE_TOKEN_STORE") == "file":
        return False
    try:
        backend = keyring.get_keyring()
    except Exception:  # noqa: BLE001
        return False
    # The "fail" / "null" backends mean no real keychain is available.
    return backend.__class__.__module__.split(".")[-1] not in {"fail", "null"} and getattr(backend, "priority", 1) > 0


def save_token(token: str, key: str = KEY, file_only: bool = False) -> str:
    """Stores the token and returns where it went ("keyring" or the file path).

    file_only: write the file and drop the keychain copy (a systemd service reads only the file)."""
    if file_only and _keyring_usable():
        try:
            keyring.delete_password(APP_NAME, key)
        except Exception:  # noqa: BLE001 - nothing stored
            pass
    if not file_only and _keyring_usable():
        try:
            keyring.set_password(APP_NAME, key, token)
            _file(key).unlink(missing_ok=True)
            return "keyring"
        except (KeyringError, NoKeyringError):
            pass
    target = _file(key)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(token, encoding="utf-8")
    try:
        os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:  # Windows ACLs already limit the per-user AppData folder
        pass
    return str(target)


def load_token(key: str = KEY) -> str | None:
    if _keyring_usable():
        try:
            token = keyring.get_password(APP_NAME, key)
            if token:
                return token
        except (KeyringError, NoKeyringError):
            pass
    try:
        return _file(key).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def delete_token(key: str = KEY) -> None:
    if _keyring_usable():
        try:
            keyring.delete_password(APP_NAME, key)
        except (KeyringError, NoKeyringError, Exception):  # noqa: BLE001 - nothing stored
            pass
    _file(key).unlink(missing_ok=True)
