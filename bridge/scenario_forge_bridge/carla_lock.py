"""One Bridge per CARLA server on a machine.

Two Bridges on one CARLA (for example the systemd service of the default machine and a `pair` in a terminal) break
each other's runs: each one empties the world before its case (CLEANUP_CODE) and so destroys the other's ego mid-run.
The lock is a file in the system temp folder, shared by every user, keyed by the CARLA address; the OS drops it when
the process exits, even on a crash.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path


class CarlaBusy(Exception):
    """Another Bridge process holds this CARLA."""


def lock_path(host: str, port: int) -> Path:
    return Path(tempfile.gettempdir()) / f"scenario-forge-bridge-carla-{re.sub(r'[^A-Za-z0-9.-]', '_', host)}-{port}.lock"


def _open(path: Path) -> int:
    # Open an existing file without O_CREAT first: Ubuntu's fs.protected_regular refuses O_CREAT on another user's file in /tmp.
    for flags in (os.O_RDWR, os.O_RDONLY):
        try:
            return os.open(path, flags)
        except FileNotFoundError:
            break
        except PermissionError:
            continue
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    try:
        os.chmod(path, 0o666)  # the other user's Bridge must be able to open it too
    except OSError:
        pass
    return fd


def acquire(host: str, port: int) -> int:
    """Locks CARLA host:port for this process and returns the descriptor to keep open. Raises CarlaBusy."""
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
