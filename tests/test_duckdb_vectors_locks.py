"""The lock file: one holder at a time, across threads and processes."""

import subprocess
import sys
import threading
import time

import pytest

from duckdb_vectors.locks import LockBusyError, file_lock

pytestmark = [pytest.mark.requirement("176-agentic-memory", "FR-030")]

HOLD = """
import sys, time
from pathlib import Path
from duckdb_vectors.locks import file_lock
with file_lock(Path(sys.argv[1]), 5):
    print("held", flush=True)
    time.sleep(60)
"""


@pytest.fixture
def holder(tmp_path):
    """A process that holds the lock until it is killed."""
    path = tmp_path / "work" / "memory.lock"
    process = subprocess.Popen(
        [sys.executable, "-c", HOLD, str(path)], stdout=subprocess.PIPE, text=True
    )
    assert process.stdout is not None
    assert process.stdout.readline().strip() == "held"
    yield path, process
    process.kill()
    process.wait()
    process.stdout.close()


def test_a_wait_ends(holder):
    path, _ = holder
    start = time.monotonic()
    with pytest.raises(LockBusyError, match="another writer"):
        with file_lock(path, 0.3):
            pass
    assert 0.2 < time.monotonic() - start < 5


def test_a_process_that_dies_gives_the_lock_back(holder):
    path, process = holder
    process.kill()
    process.wait()
    with file_lock(path, 5):
        pass


def test_threads_go_one_after_the_other(tmp_path):
    inside: list[int] = []
    most: list[int] = []

    def work() -> None:
        for _ in range(5):
            with file_lock(tmp_path / "memory.lock", 20):
                inside.append(1)
                most.append(len(inside))
                time.sleep(0.001)
                inside.pop()

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == [1] * 20


def test_an_error_gives_the_lock_back(tmp_path):
    path = tmp_path / "memory.lock"
    with pytest.raises(KeyError):
        with file_lock(path, 1):
            raise KeyError
    with file_lock(path, 0):
        pass
