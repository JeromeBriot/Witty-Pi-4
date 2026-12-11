# @file exceptions.py
# @brief Typed exception hierarchy of the Witty Pi Python library.
# @author Jerome Briot
# @date 11/12/2026
"""Exception hierarchy of the wittypi package.

Every error raised by the library is a subclass of :class:`WittyPiError`,
so a calling application can catch all library failures with a single
``except WittyPiError``. The library never prints to stdout/stderr and never
terminates the hosting process.
"""


class WittyPiError(Exception):
    """Base class of all errors raised by the wittypi library."""


class WittyPiNotConnectedError(WittyPiError):
    """Raised when an operation requires the board but init() did not detect it."""


class WittyPiCommunicationError(WittyPiError):
    """Raised when an I2C transaction failed after all retries [BUG-CRIT-02]."""


class WittyPiLockError(WittyPiError):
    """Raised when the .wittypi.lock instance lock cannot be acquired."""


class ScheduleError(WittyPiError):
    """Raised when a schedule.wpi file is invalid [EVO-06] [BUG-CRIT-01]."""
