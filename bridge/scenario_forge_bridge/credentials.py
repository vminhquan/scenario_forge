"""Lưu device token vào keychain của OS (Windows Credential Manager / Secret Service trên Ubuntu) qua `keyring`.

Ubuntu server không có giao diện thường không có Secret Service. Khi đó token được ghi vào file chỉ user đọc được.
"""
from __future__ import annotations

import os
import stat

import keyring
from keyring.errors import KeyringError, NoKeyringError

from scenario_forge_bridge.config import APP_NAME, config_dir

KEY = "device-token"
# Token để tạm khi máy làm việc ở chế độ còn lại: token của máy CARLA mặc định (shared) khi máy đang pair với một
# project, và token của Bridge đã pair khi máy quay lại làm máy mặc định. Luôn lưu trong file: systemd service của
# máy mặc định không có keychain.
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
    # Backend "fail" / "null" nghĩa là không có keychain thật.
    return backend.__class__.__module__.split(".")[-1] not in {"fail", "null"} and getattr(backend, "priority", 1) > 0


def save_token(token: str, key: str = KEY, file_only: bool = False) -> str:
    """Lưu token và trả về nơi lưu ("keyring" hoặc đường dẫn file).

    file_only: ghi file và xoá bản trong keychain (systemd service chỉ đọc file).
    """
    if file_only and _keyring_usable():
        try:
            keyring.delete_password(APP_NAME, key)
        except Exception:  # noqa: BLE001 - chưa lưu gì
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
    except OSError:  # ACL của Windows đã giới hạn thư mục AppData theo user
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
        except Exception:  # noqa: BLE001 - chưa lưu gì
            pass
    _file(key).unlink(missing_ok=True)
