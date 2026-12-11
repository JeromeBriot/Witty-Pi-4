# @file lock.py
# @brief Single-instance lock compatible with the shell .wittypi.lock.
# @author Jerome Briot
# @date 11/12/2026
"""Instance lock shared with ``daemon.sh``/``wittyPi.sh``.

The lock is a file named ``.wittypi.lock`` holding the PID of the holder,
created by exclusive open (noclobber) exactly like ``acquire_lock`` in
``utilities.sh`` [EVO-03]. A lock whose holder no longer exists is stale
and may be taken over, but the takeover write is verified [BUG-MIN-12].
The lock is not reentrant: acquiring it twice from the same process raises
:class:`WittyPiLockError` instead of blocking.

Default path resolution order: explicit parameter, then the
``WITTYPI_LOCK`` environment variable, then ``$WITTYPI_HOME/.wittypi.lock``,
then ``~/App/Witty_Pi/.wittypi.lock`` (home of the effective user, never a
hard-coded ``/home/pi``). Because the daemon runs as root, the effective path
must match the daemon install directory (visible in
``systemctl cat wittypi``) for the coordination to work; the calling code is
expected to set ``WITTYPI_LOCK`` accordingly.
"""

import os
from pathlib import Path
from typing import Optional, Union

from .exceptions import WittyPiLockError

LOCK_FILE_NAME = ".wittypi.lock"
ENV_LOCK_PATH = "WITTYPI_LOCK"
ENV_HOME = "WITTYPI_HOME"


def default_lock_path() -> Path:
    """Resolve the default lock file path.

    Order: ``WITTYPI_LOCK`` env var, then ``WITTYPI_HOME/.wittypi.lock``,
    then ``Path.home() / "App/Witty_Pi" / ".wittypi.lock"``.

    :return: the resolved lock path.
    """
    env_lock = os.environ.get(ENV_LOCK_PATH)
    if env_lock:
        return Path(env_lock)
    env_home = os.environ.get(ENV_HOME)
    if env_home:
        return Path(env_home) / LOCK_FILE_NAME
    return Path.home() / "App" / "Witty_Pi" / LOCK_FILE_NAME


def _pid_alive(pid: int) -> bool:
    """Return True when a process with this PID exists."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists but owned by another user
    except OSError:
        return False
    return True


class WittyPiLock:
    """File lock compatible with the shell daemon, usable as a context manager.

    :param path: explicit lock file path; when None, resolved with
        :func:`default_lock_path` at construction time.
    """

    def __init__(self, path: Optional[Union[str, Path]] = None) -> None:
        self.path = Path(path) if path is not None else default_lock_path()
        self._held = False

    @property
    def held(self) -> bool:
        """True while this instance holds the lock."""
        return self._held

    def acquire(self) -> None:
        """Acquire the lock, taking over a stale lock when the holder is dead.

        :raises WittyPiLockError: if a living process holds the lock, if this
            process already holds it (the lock is not reentrant), or if the
            takeover write cannot be verified.
        """
        if self._held:
            raise WittyPiLockError(
                "lock %s is already held by this process (PID %d)"
                % (self.path, os.getpid()))
        pid = os.getpid()
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            holder = self._read_holder()
            if holder == pid:
                raise WittyPiLockError(
                    "lock %s is already held by this process (PID %d); "
                    "the lock is not reentrant" % (self.path, pid))
            if holder is not None and _pid_alive(holder):
                raise WittyPiLockError(
                    "another instance is already running (PID %d), lock %s"
                    % (holder, self.path))
            # Stale lock: take over, and verify the write actually succeeded
            # [BUG-MIN-12].
            try:
                with open(self.path, "w") as handle:
                    handle.write(str(pid))
            except OSError as exc:
                raise WittyPiLockError(
                    "cannot acquire lock file %s: %s" % (self.path, exc))
            if self._read_holder() != pid:
                raise WittyPiLockError(
                    "stale lock takeover of %s could not be verified" % self.path)
        else:
            with os.fdopen(fd, "w") as handle:
                handle.write(str(pid))
        self._held = True

    def release(self) -> None:
        """Release the lock if held; never raises on a missing file."""
        if self._held:
            self._held = False
            try:
                os.unlink(self.path)
            except OSError:
                pass

    def _read_holder(self) -> Optional[int]:
        """Return the PID recorded in the lock file, or None if unreadable."""
        try:
            content = self.path.read_text().strip()
        except OSError:
            return None
        try:
            return int(content)
        except ValueError:
            return None

    def __enter__(self) -> "WittyPiLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.release()
