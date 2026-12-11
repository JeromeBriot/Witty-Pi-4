# @file service.py
# @brief Optional systemd coordination with the wittypi daemon service.
# @author Jerome Briot
# @date 11/12/2026
"""Coordination with the ``wittypi`` systemd service [EVO-10].

Heavy write operations (alarms, schedules) should be performed while the
daemon is stopped, so the firmware does not evaluate a half-written alarm
state (see report v2.7). :class:`ServiceCoordinator` mirrors
``wittypi_service_stop``/``wittypi_service_restart`` of ``utilities.sh``:
it stops the service, waits (bounded) for the ``.wittypi.lock`` to be
released, and restarts the service on demand only if it was active before.

The module-level :func:`stop_service`/:func:`restart_service` helpers use a
process-wide default coordinator, as required by the scoping document;
callers that prefer explicit state can instantiate
:class:`ServiceCoordinator` themselves.
"""

import logging
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

from .constants import SERVICE_NAME
from .lock import default_lock_path

logger = logging.getLogger("wittypi")

# Bounded wait for the daemon to release its lock after "systemctl stop"
# (20 * 0.5 s in wittypi_service_stop).
LOCK_WAIT_TIMEOUT = 10.0
LOCK_WAIT_POLL = 0.5


class ServiceCoordinator:
    """Stop/restart the wittypi service around write operations."""

    def __init__(self, service_name: str = SERVICE_NAME,
                 lock_path: Optional[Path] = None) -> None:
        self.service_name = service_name
        self.lock_path = lock_path or default_lock_path()
        self._was_active = False

    def is_active(self) -> bool:
        """Return True when the systemd service is active."""
        if shutil.which("systemctl") is None:
            return False
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", self.service_name],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return result.returncode == 0

    def stop(self) -> None:
        """Stop the service if active, then wait for the lock to be released."""
        if self.is_active():
            self._was_active = True
            logger.info("Stopping %s service while configuring...", self.service_name)
            subprocess.run(["systemctl", "stop", self.service_name],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            waited = 0.0
            while self.lock_path.exists() and waited < LOCK_WAIT_TIMEOUT:
                time.sleep(LOCK_WAIT_POLL)
                waited += LOCK_WAIT_POLL

    def restart(self) -> None:
        """Restart the service only if it was active when stop() was called."""
        if self._was_active:
            if shutil.which("systemctl") is not None:
                logger.info("Restarting %s service...", self.service_name)
                subprocess.run(["systemctl", "start", self.service_name],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._was_active = False


_default_coordinator = ServiceCoordinator()


def stop_service() -> None:
    """Stop the wittypi service and wait for its lock (see class docstring)."""
    _default_coordinator.stop()


def restart_service() -> None:
    """Restart the wittypi service if it was stopped by :func:`stop_service`."""
    _default_coordinator.restart()
