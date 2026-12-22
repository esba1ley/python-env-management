"""One sync run per host at a time."""

import fcntl
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LockHeld(RuntimeError):
    """Another run on this host holds the lock."""


@contextmanager
def host_lock(path: Path) -> Iterator[None]:
    """Hold an exclusive, non-blocking ``flock`` on ``path``.

    Parameters
    ----------
    path : pathlib.Path
        Lock file; it and its parent directory are created if missing.
        The file is left in place, since removing it would let two runs
        lock different files of the same name.

    Raises
    ------
    LockHeld
        If another holder already has the lock.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise LockHeld(f"another run holds {path}") from exc
        yield
    finally:
        os.close(fd)
