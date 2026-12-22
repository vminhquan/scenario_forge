"""Mỗi CARLA server trên một máy chỉ có một Bridge.

Hai Bridge trên cùng một CARLA làm hỏng lần chạy của nhau. Ví dụ: systemd service của máy mặc định và một lệnh `pair`
trong terminal. Mỗi Bridge dọn sạch world trước case của nó (CLEANUP_CODE), nên xoá mất ego của Bridge kia giữa chừng.

Lock là một file trong thư mục temp của hệ thống, dùng chung cho mọi user, đặt tên theo địa chỉ CARLA. OS tự nhả lock
khi tiến trình thoát, kể cả khi crash.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path


class CarlaBusy(Exception):
    """Một tiến trình Bridge khác đang giữ CARLA này."""


def lock_path(host: str, port: int) -> Path:
    return Path(tempfile.gettempdir()) / f"scenario-forge-bridge-carla-{re.sub(r'[^A-Za-z0-9.-]', '_', host)}-{port}.lock"


def _open(path: Path) -> int:
    # Mở file có sẵn không kèm O_CREAT trước: fs.protected_regular của Ubuntu từ chối O_CREAT trên file của user
    # khác trong /tmp.
    for flags in (os.O_RDWR, os.O_RDONLY):
        try:
            return os.open(path, flags)
        except FileNotFoundError:
            break
        except PermissionError:
            continue
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        os.chmod(path, 0o666)  # Bridge của user khác cũng phải mở được file
    except OSError:
        pass
    return fd


def acquire(host: str, port: int) -> int:
    """Khoá CARLA host:port cho tiến trình này và trả về descriptor cần giữ mở. Ném CarlaBusy nếu đã bị khoá."""
    path = lock_path(host, port)
    fd = _open(path)
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        raise CarlaBusy(f"Một Bridge khác đang dùng CARLA {host}:{port} trên máy này") from exc
    return fd


def release(fd: int) -> None:
    try:
        os.close(fd)
    except OSError:
        pass
