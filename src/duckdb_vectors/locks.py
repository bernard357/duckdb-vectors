"""One lock file, that processes and threads take one after the other.

The system releases the lock when the process that holds it dies, so the file can
stay: only the lock on it counts. Network folders do not honour it reliably.
"""

import contextlib
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO

_FIRST_DELAY = 0.01
_MAX_DELAY = 0.2


class LockBusyError(TimeoutError):
    """Another process or thread kept the lock for the whole wait."""


# The type checker follows this test, and not one on ``os.name``.
if sys.platform == "win32":
    import msvcrt

    def _take(file: IO[bytes]) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

    def _give_back(file: IO[bytes]) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _take(file: IO[bytes]) -> None:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _give_back(file: IO[bytes]) -> None:
        fcntl.flock(file, fcntl.LOCK_UN)


@contextlib.contextmanager
def file_lock(path: Path, timeout: float) -> Iterator[None]:
    """Hold the lock file ``path``, which is created with its folder.

    A thread that has it already must not ask for it again: it would wait for
    itself.

    Raises:
        LockBusyError: the lock was not free within ``timeout`` seconds.
        OSError: the file cannot be created.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    delay = _FIRST_DELAY
    with open(path, "ab") as file:
        while True:
            try:
                _take(file)
                break
            except (BlockingIOError, PermissionError):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise LockBusyError(
                        f"{path} is held by another writer after {timeout:g} s"
                    ) from None
                time.sleep(min(delay, left))
                delay = min(delay * 2, _MAX_DELAY)
        try:
            yield
        finally:
            _give_back(file)
