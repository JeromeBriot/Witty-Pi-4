# @file __init__.py
# @brief Witty Pi 4 Python library: package public API.
# @author Jerome Briot
# @date 11/12/2026
"""wittypi: Python library for the Witty Pi 4 (and 4 Mini) board.

Typical usage::

    from wittypi import WittyPi

    with WittyPi() as wp:
        if wp.init():
            logging.getLogger("wittypi").info("Vin=%.2fV T=%.1fC",
                                             wp.input_voltage, wp.temperature)
"""

from .constants import (
    DEFAULT_I2C_ADDRESS,
    DEFAULT_I2C_BUS,
    MAX_ATTEMPTS,
    ActionReason,
    Register,
    register_name,
)
from .exceptions import (
    ScheduleError,
    WittyPiCommunicationError,
    WittyPiError,
    WittyPiLockError,
    WittyPiNotConnectedError,
)
from .lock import WittyPiLock, default_lock_path
from .schedule import (
    NextEvents,
    Schedule,
    ScheduleState,
    apply_schedule,
    compute_next_events,
    parse_schedule,
)
from .service import ServiceCoordinator, restart_service, stop_service
from .transport import I2CTransport, SMBus2Transport
from .utils import bcd_to_dec, dec_to_bcd, decode_signed_byte, encode_signed_byte
from .wittypi import AlarmTime, WittyPi

__version__ = "0.1.0"

__all__ = [
    "DEFAULT_I2C_ADDRESS",
    "DEFAULT_I2C_BUS",
    "MAX_ATTEMPTS",
    "ActionReason",
    "AlarmTime",
    "I2CTransport",
    "NextEvents",
    "Register",
    "SMBus2Transport",
    "Schedule",
    "ScheduleError",
    "ScheduleState",
    "ServiceCoordinator",
    "WittyPi",
    "WittyPiCommunicationError",
    "WittyPiError",
    "WittyPiLock",
    "WittyPiLockError",
    "WittyPiNotConnectedError",
    "apply_schedule",
    "bcd_to_dec",
    "compute_next_events",
    "dec_to_bcd",
    "decode_signed_byte",
    "default_lock_path",
    "encode_signed_byte",
    "parse_schedule",
    "register_name",
    "restart_service",
    "stop_service",
]
