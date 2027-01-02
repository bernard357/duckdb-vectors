"""One lock, that processes and threads take one after the other.

It is made of two files. The first one has a lock of the system, which threads
honour too, and every release takes it. Node cannot take it, so the second one is
a small DuckDB file, which both languages can open and which refuses a second
process (#203). The order is always the same, so that nobody waits for ever.

The system releases both when the process that holds them dies, so the files can
stay: only the locks on them count. Network folders do not honour them reliably.
"""

import contextlib
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO

import duckdb

from duckdb_vectors import extensions

# Added to the name of the lock file, for the one that Node opens.
SHARED_SUFFIX = ".duckdb"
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


def _wait(path: Path, deadline: float, timeout: float, delay: float) -> float:
    """Sleep before another try, and give the next delay.

    Raises:
        LockBusyError: the time is over.
    """
    left = deadline - time.monotonic()
    if left <= 0:
        raise LockBusyError(
            f"{path} is held by another writer after {timeout:g} s"
        ) from None
    time.sleep(min(delay, left))
    return min(delay * 2, _MAX_DELAY)


def _open_shared(path: Path) -> duckdb.DuckDBPyConnection | None:
    """The DuckDB file ``path``, or ``None`` when another process has it.

    Raises:
        OSError: the file cannot be opened for another reason.
    """
    try:
        return extensions.connect(str(path))
    except duckdb.Error as error:
        # Windows words a file in use as any file that cannot be opened.
        held = "Could not set lock" in str(error) or sys.platform == "win32"
        if held:
            return None
        raise OSError(f"{path} cannot be used as a lock: {error}") from error


@contextlib.contextmanager
def file_lock(path: Path, timeout: float) -> Iterator[None]:
    """Hold the lock file ``path``, which is created with its folder.

    A thread that has it already must not ask for it again: it would wait for
    itself.

    Raises:
        LockBusyError: the lock was not free within ``timeout`` seconds.
        OSError: a file cannot be created.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    shared_path = path.with_name(path.name + SHARED_SUFFIX)
    deadline = time.monotonic() + timeout
    delay = _FIRST_DELAY
    with open(path, "ab") as file:
        while True:
            try:
                _take(file)
                break
            except (BlockingIOError, PermissionError):
                delay = _wait(path, deadline, timeout, delay)
        try:
            delay = _FIRST_DELAY
            while (shared := _open_shared(shared_path)) is None:
                delay = _wait(shared_path, deadline, timeout, delay)
            try:
                yield
            finally:
                shared.close()
        finally:
            _give_back(file)
