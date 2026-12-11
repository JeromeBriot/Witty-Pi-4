# @file test_lock.py
# @brief Tests of the .wittypi.lock instance lock.
# @author Jerome Briot
# @date 11/12/2026

import os
import subprocess

import pytest

from wittypi.exceptions import WittyPiLockError
from wittypi.lock import WittyPiLock, default_lock_path


def dead_pid() -> int:
    """Find a PID that no process owns."""
    pid = 99999
    while True:
        try:
            os.kill(pid, 0)
        except OSError:
            return pid  # ProcessLookupError on POSIX, OSError on Windows
        pid += 1


def test_acquire_and_release(tmp_path):
    lock = WittyPiLock(tmp_path / ".wittypi.lock")
    assert not lock.held
    lock.acquire()
    assert lock.held
    assert (tmp_path / ".wittypi.lock").read_text().strip() == str(os.getpid())
    lock.release()
    assert not lock.held
    assert not (tmp_path / ".wittypi.lock").exists()


def test_context_manager(tmp_path):
    path = tmp_path / ".wittypi.lock"
    with WittyPiLock(path) as lock:
        assert lock.held
        assert path.exists()
    assert not path.exists()


def test_double_acquire_same_process_raises(tmp_path):
    # the lock is not reentrant: same PID holder must raise, not block
    lock = WittyPiLock(tmp_path / ".wittypi.lock")
    lock.acquire()
    with pytest.raises(WittyPiLockError):
        lock.acquire()
    other = WittyPiLock(tmp_path / ".wittypi.lock")
    with pytest.raises(WittyPiLockError):
        other.acquire()
    lock.release()


def test_live_holder_blocks_acquisition(tmp_path):
    path = tmp_path / ".wittypi.lock"
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        path.write_text(str(sleeper.pid))
        lock = WittyPiLock(path)
        with pytest.raises(WittyPiLockError):
            lock.acquire()
        assert not lock.held
    finally:
        sleeper.kill()
        sleeper.wait()


def test_stale_lock_takeover(tmp_path):
    path = tmp_path / ".wittypi.lock"
    path.write_text(str(dead_pid()))  # holder no longer exists
    lock = WittyPiLock(path)
    lock.acquire()  # takeover succeeds and is verified [BUG-MIN-12]
    assert lock.held
    assert path.read_text().strip() == str(os.getpid())
    lock.release()


def test_default_path_resolution_env(monkeypatch, tmp_path):
    monkeypatch.setenv("WITTYPI_LOCK", str(tmp_path / "custom.lock"))
    assert default_lock_path() == tmp_path / "custom.lock"
    monkeypatch.delenv("WITTYPI_LOCK")
    monkeypatch.setenv("WITTYPI_HOME", str(tmp_path / "home"))
    assert default_lock_path() == tmp_path / "home" / ".wittypi.lock"
    monkeypatch.delenv("WITTYPI_HOME")
    assert default_lock_path().name == ".wittypi.lock"
    assert default_lock_path().parent.name == "Witty_Pi"
