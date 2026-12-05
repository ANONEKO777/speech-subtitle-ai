"""One service per data folder.

The queue in `queue.db` belongs to the service that runs it: a second one would take the running
item as left over from a dead service and run it again. The window keeps itself to one instance,
and this lock also covers a service started by hand. The operating system frees it when the
process ends, however it ends.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import BinaryIO

from backend.core.notices import SERVICE_DATA_IN_USE, SERVICE_DATA_UNUSABLE, noticed

LOCK_FILE = "service.lock"
WAIT_S = 3.0
"""How long to wait for a service that is still ending to let go."""
_POLL_S = 0.1


class DataFolderUnusable(RuntimeError):
    """The data folder cannot be used as it is."""


class DataFolderInUse(DataFolderUnusable):
    """Another service holds the data folder."""


def _open_lock(path: Path) -> BinaryIO:
    try:
        return os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT, 0o666), "r+b")
    except PermissionError:
        # A read-only lock file locks as well as any other.
        return path.open("rb")


def try_lock(fd: int) -> bool:
    """Lock the first byte of an open file until it is closed. False when another process, or
    another open of the file, holds it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    return True


class DataFolderLock:
    def __init__(self, handle: BinaryIO) -> None:
        self._handle = handle
        """Closing it frees the lock."""

    @classmethod
    def acquire(cls, user_data: Path) -> DataFolderLock:
        """Hold `user_data` for this service. Raises `DataFolderInUse` when another service
        holds it, and `DataFolderUnusable` when it cannot be locked at all."""
        try:
            user_data.mkdir(parents=True, exist_ok=True)
            handle = _open_lock(user_data / LOCK_FILE)
        except OSError as exc:
            said = SERVICE_DATA_UNUSABLE(folder=str(user_data), error=str(exc))
            raise noticed(DataFolderUnusable, said) from exc
        deadline = time.monotonic() + WAIT_S
        while not try_lock(handle.fileno()):
            if time.monotonic() >= deadline:
                handle.close()
                raise noticed(DataFolderInUse, SERVICE_DATA_IN_USE(folder=str(user_data)))
            time.sleep(_POLL_S)
        return cls(handle)

    def release(self) -> None:
        self._handle.close()
