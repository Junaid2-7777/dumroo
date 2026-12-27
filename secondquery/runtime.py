"""One command owns the operator reports and server for a workspace at a time."""

from __future__ import annotations

import os
import socket
from contextlib import contextmanager
from pathlib import Path


class InUse(RuntimeError):
    """Operator resources already in use."""


@contextmanager
def operator_lease(root: Path):
    """An OS lock is released on process exit, including abnormal termination."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = root / "operator.lock"
    if file.is_symlink():
        raise InUse("Unsafe operator lock")
    with file.open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise InUse(
                "This workspace is in use. Stop the running operator before refreshing."
            ) from exc
        yield


@contextmanager
def loopback(port: int):
    """Reserve the requested port before a lengthy import or a release."""
    if not 1 <= port <= 65535:
        raise InUse("Choose a port between 1 and 65535.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise InUse("Local port unavailable. Select another port with --port.") from exc
        yield sock
