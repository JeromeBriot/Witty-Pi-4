# @file wittypi.py
# @brief Facade class WittyPi: high-level access to the Witty Pi 4 board.
# @author Jerome Briot
# @date 11/12/2026
"""Facade class of the wittypi library.

:class:`WittyPi` gives programmatic access to a Witty Pi 4 (or 4 Mini)
board over I2C bus 1 at address 0x08, with functional coverage equivalent
to the interactive ``wittyPi.sh``. All hardware semantics (register map,
BCD encoding, alarm arming order, LM75B proxy registers, retry policy) are
faithful to the shell reference scripts; where this document and the shell
scripts diverge, the shell scripts prevail.

The class never touches smbus2 directly: it only uses the injected (or
default) :class:`wittypi.transport.I2CTransport`. The constructor performs
no bus transaction; hardware access starts at :meth:`WittyPi.init`.

The library is an embeddable component: it never prints, never reads stdin,
never terminates the hosting process, and never configures logging;
notifications go through the ``wittypi`` logger. All errors are raised as subclasses of
:class:`wittypi.exceptions.WittyPiError`.
"""

import functools
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Dict, NamedTuple, Optional, Union

from .constants import (
    ActionReason,
    ADJUSTMENT_MAX,
    ADJUSTMENT_MIN,
    ALARM_DAY_MAX,
    ALARM_DAY_MIN,
    ALARM_HOUR_MAX,
    ALARM_HOUR_MIN,
    ALARM_MINUTE_MAX,
    ALARM_MINUTE_MIN,
    ALARM_SECOND_MAX,
    ALARM_SECOND_MIN,
    DEFAULT_I2C_ADDRESS,
    DEFAULT_ON_DELAY_MAX,
    DEFAULT_ON_DELAY_MIN,
    DEFAULT_ON_DELAY_MIN_FW_REVISION,
    DEFAULT_RETRY_DELAY,
    DETECT_ATTEMPTS,
    DUMP_REGISTER_FIRST,
    DUMP_REGISTER_LAST,
    DUMMY_LOAD_DURATION_MAX,
    DUMMY_LOAD_DURATION_MIN,
    FIRMWARE_ID_L3V7,
    FIRMWARE_ID_POWER_CUT_DELAY_25V,
    LED_DURATION_MAX,
    LED_DURATION_MIN,
    LOW_VOLTAGE_MAX,
    LOW_VOLTAGE_MAX_L3V7,
    LOW_VOLTAGE_MIN,
    LOW_VOLTAGE_MIN_L3V7,
    NETWORK_TIME_TIMEOUT,
    NETWORK_TIME_URL,
    PULSE_INTERVAL_MAX,
    PULSE_INTERVAL_MIN,
    Register,
    TEMP_ACTION_NONE,
    TEMP_ACTION_SHUTDOWN,
    TEMP_ACTION_STARTUP,
    TEMP_POINT_MAX,
    TEMP_POINT_MIN,
    THRESHOLD_DISABLED,
    register_name,
)
from .exceptions import WittyPiCommunicationError, WittyPiError, WittyPiNotConnectedError
from .transport import I2CTransport, SMBus2Transport
from .utils import bcd_to_dec, dec_to_bcd, decode_signed_byte, encode_signed_byte

logger = logging.getLogger("wittypi")


class AlarmTime(NamedTuple):
    """A scheduled alarm time as stored in the alarm registers.

    Fields are ``day`` (day of month, 1-31), ``hour`` (0-23), ``minute``
    (0-59) and ``second`` (0-59); all values are decoded from BCD.
    """

    day: int
    hour: int
    minute: int
    second: int


def _require_connected(method):
    """Decorator enforcing a successful init() before a public operation."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        self._check_connected()
        return method(self, *args, **kwargs)

    return wrapper


class WittyPi:
    """High-level interface to the Witty Pi 4 board.

    :param transport: optional pre-built transport. When None, a
        :class:`SMBus2Transport` is created (and its bus opened) by the
        constructor. Inject a fake in tests, or an SMBus-backed transport
        sharing the bus with other devices.
    :param i2c_bus: I2C bus number, used only when ``transport`` is None.
    :param address: MCU I2C address, used only when ``transport`` is None.
    :param retry_delay: delay in seconds between I2C attempts.
    :param owns_transport: whether :meth:`close` closes the transport.
        Defaults to True when the transport was created internally, False
        when it was injected (the caller keeps ownership).
    """

    def __init__(self, transport: Optional[I2CTransport] = None,
                 i2c_bus: int = 1, address: int = DEFAULT_I2C_ADDRESS,
                 retry_delay: float = DEFAULT_RETRY_DELAY,
                 owns_transport: Optional[bool] = None) -> None:
        if transport is None:
            transport = SMBus2Transport(bus=i2c_bus, address=address,
                                      retry_delay=retry_delay)
            self._owns_transport = True if owns_transport is None else owns_transport
        else:
            self._owns_transport = False if owns_transport is None else owns_transport
        self._transport = transport
        self._connected = False
        self._firmware_id: Optional[int] = None
        self._firmware_revision: Optional[int] = None
        # Serializes multi-register sequences of this instance against
        # other threads of the same process using the same instance.
        self._io_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _check_connected(self) -> None:
        """Single guard used by every public operation except init()."""
        if not self._connected:
            raise WittyPiNotConnectedError(
                "Witty Pi board not detected; call init() first and check its result")

    @property
    def is_connected(self) -> bool:
        """True after a successful :meth:`init` (last known detection state)."""
        return self._connected

    def init(self, detect_attempts: int = DETECT_ATTEMPTS) -> bool:
        """Detect the board and read its identity.

        The presence test reads the ``I2C_ID`` register with bounded
        retries (five attempts, mirroring ``daemon.sh``); no bus scan is
        ever performed. When the board is absent this method returns
        False without raising: a missing board is a nominal state, not a
        programming error. On success the firmware ID and revision are
        cached and an info line is logged.

        :param detect_attempts: number of detection attempts.
        :return: True when the board was detected, False otherwise.
        """
        self._connected = False
        self._firmware_id = None
        self._firmware_revision = None
        detected = False
        for attempt in range(1, detect_attempts + 1):
            try:
                self._firmware_id = self._transport.read_byte(Register.I2C_ID)
                detected = True
                break
            except WittyPiCommunicationError:
                logger.info("Witty Pi is not detected (attempt %d/%d), retrying...",
                            attempt, detect_attempts)
                if attempt < detect_attempts:
                    time.sleep(self._transport.retry_delay)
        if not detected:
            logger.info("Witty Pi board not detected after %d attempts.", detect_attempts)
            return False
        self._firmware_revision = self._transport.read_byte(Register.I2C_FW_REVISION)
        self._connected = True
        logger.info("Witty Pi detected: firmware ID 0x%02x, revision 0x%02x.",
                    self._firmware_id, self._firmware_revision)
        return True

    def close(self) -> None:
        """Close the transport when this instance owns it."""
        if self._owns_transport:
            self._transport.close()

    def __enter__(self) -> "WittyPi":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Identity and state
    # ------------------------------------------------------------------

    @property
    @_require_connected
    def firmware_id(self) -> int:
        """Firmware ID read at init (55 = L3V7, 0x26 observed on Witty Pi 4)."""
        return self._firmware_id

    @property
    @_require_connected
    def firmware_revision(self) -> int:
        """Firmware revision read at init."""
        return self._firmware_revision

    @property
    @_require_connected
    def power_mode(self) -> int:
        """Power mode register (0 = running on battery/output side)."""
        return self._transport.read_byte(Register.I2C_POWER_MODE)

    @property
    @_require_connected
    def low_voltage_shutdown_occurred(self) -> bool:
        """True when the last shutdown was caused by low voltage."""
        return self._transport.read_byte(Register.I2C_LV_SHUTDOWN) != 0

    @property
    @_require_connected
    def input_voltage(self) -> float:
        """Input voltage in volts (integer + decimal/100 registers)."""
        integer = self._transport.read_byte(Register.I2C_VOLTAGE_IN_I)
        decimal = self._transport.read_byte(Register.I2C_VOLTAGE_IN_D)
        return integer + decimal / 100.0

    @property
    @_require_connected
    def output_voltage(self) -> float:
        """Output voltage in volts (integer + decimal/100 registers)."""
        integer = self._transport.read_byte(Register.I2C_VOLTAGE_OUT_I)
        decimal = self._transport.read_byte(Register.I2C_VOLTAGE_OUT_D)
        return integer + decimal / 100.0

    @property
    @_require_connected
    def output_current(self) -> float:
        """Output current in amps (integer + decimal/100 registers)."""
        integer = self._transport.read_byte(Register.I2C_CURRENT_OUT_I)
        decimal = self._transport.read_byte(Register.I2C_CURRENT_OUT_D)
        return integer + decimal / 100.0

    @property
    @_require_connected
    def startup_reason(self) -> str:
        """Decoded startup reason (register I2C_ACTION_REASON)."""
        return self._decode_reason(self._transport.read_byte(Register.I2C_ACTION_REASON))

    @property
    @_require_connected
    def shutdown_reason(self) -> str:
        """Decoded shutdown reason (register I2C_ACTION_REASON)."""
        return self._decode_reason(self._transport.read_byte(Register.I2C_ACTION_REASON))

    @staticmethod
    def _decode_reason(value: int) -> str:
        """Decode an action reason byte; unknown values get an explicit label."""
        try:
            return ActionReason(value).name
        except ValueError:
            return "UNKNOWN_0x%02X" % value

    @property
    @_require_connected
    def temperature(self) -> float:
        """Board temperature in degrees Celsius (LM75B, 0.125 C resolution).

        Port of ``get_temperature_rec``: word read, byte swap, 11-bit
        extraction, two's complement, factor 0.125.
        """
        data = self._transport.read_word(Register.I2C_LM75B_TEMPERATURE)
        data = ((data & 0xFF) << 8) | ((data & 0xFF00) >> 8)
        data >>= 5
        if data >= 0x400:
            data = (data & 0x3FF) - 1024
        return data * 0.125

    # ------------------------------------------------------------------
    # Real-time clock
    # ------------------------------------------------------------------

    @property
    @_require_connected
    def rtc_has_bad_time(self) -> bool:
        """True when the RTC year register is zero (rtc_has_bad_time)."""
        return self._transport.read_byte(Register.I2C_RTC_YEARS) == 0

    @_require_connected
    def get_rtc_time(self) -> datetime:
        """Read the RTC and return it as a naive datetime.

        The RTC stores a two-digit year, interpreted as 20xx. The seconds
        register is masked with 0x7F like ``get_rtc_timestamp`` does.

        :return: naive :class:`datetime.datetime` in board local time.
        """
        with self._io_lock:
            sec = self._transport.read_byte(Register.I2C_RTC_SECONDS) & 0x7F
            minute = self._transport.read_byte(Register.I2C_RTC_MINUTES)
            hour = self._transport.read_byte(Register.I2C_RTC_HOURS)
            day = self._transport.read_byte(Register.I2C_RTC_DAYS)
            month = self._transport.read_byte(Register.I2C_RTC_MONTHS)
            year = self._transport.read_byte(Register.I2C_RTC_YEARS)
        return datetime(2000 + bcd_to_dec(year), bcd_to_dec(month), bcd_to_dec(day),
                        bcd_to_dec(hour), bcd_to_dec(minute), bcd_to_dec(sec))

    @_require_connected
    def set_rtc_from_system(self) -> None:
        """Write the system time into the RTC registers 58-64 (system_to_rtc)."""
        now = datetime.now()
        fields = [
            (Register.I2C_RTC_SECONDS, now.second),
            (Register.I2C_RTC_MINUTES, now.minute),
            (Register.I2C_RTC_HOURS, now.hour),
            (Register.I2C_RTC_DAYS, now.day),
            (Register.I2C_RTC_WEEKDAYS, now.isoweekday()),
            (Register.I2C_RTC_MONTHS, now.month),
            (Register.I2C_RTC_YEARS, now.year - 2000),
        ]
        with self._io_lock:
            for register, value in fields:
                self._transport.write_byte(register, dec_to_bcd(value))
        logger.info("System time written to RTC.")

    @_require_connected
    def set_system_from_rtc(self) -> None:
        """Apply the RTC time to the system clock (rtc_to_system).

        NTP is disabled first (``timedatectl set-ntp 0``) then ``date -s``
        is run; both commands execute only when the process is root.

        :raises WittyPiError: when not running as root or a command fails.
        """
        self._require_root("set_system_from_rtc")
        timestamp = int(self.get_rtc_time().timestamp())
        self._run_checked(["timedatectl", "set-ntp", "0"], "disable NTP")
        self._run_checked(["date", "-s", "@%d" % timestamp], "set system time")
        logger.info("RTC time written to system.")

    @_require_connected
    def sync_with_network_time(self) -> None:
        """Fetch network time over HTTPS and apply it to system then RTC.

        The date is taken from the ``Date`` header of a HEAD request to an
        HTTPS endpoint only, never plain HTTP [SEC-05], with a bounded
        timeout. Applying it to the system clock requires root.

        :raises WittyPiError: when the request fails, the header is missing,
            or the process is not root.
        """
        self._require_root("sync_with_network_time")
        request = urllib.request.Request(NETWORK_TIME_URL, method="HEAD")
        try:
            with urllib.request.urlopen(request, timeout=NETWORK_TIME_TIMEOUT) as response:
                header = response.headers.get("Date")
        except Exception as exc:
            raise WittyPiError("cannot get legit network time: %s" % exc)
        if not header:
            raise WittyPiError("network time response has no Date header")
        try:
            network_time = parsedate_to_datetime(header)
        except (TypeError, ValueError) as exc:
            raise WittyPiError("cannot parse network Date header %r: %s" % (header, exc))
        timestamp = int(network_time.timestamp())
        self._run_checked(["date", "-u", "-s", "@%d" % timestamp],
                          "apply network time to system")
        self.set_rtc_from_system()
        logger.info("System and RTC synchronized with network time.")

    # ------------------------------------------------------------------
    # Startup / shutdown alarms
    # ------------------------------------------------------------------

    @_require_connected
    def get_startup_time(self) -> AlarmTime:
        """Read alarm 1 (startup) as an :class:`AlarmTime` (BCD decoded)."""
        return self._get_alarm(Register.I2C_CONF_SECOND_ALARM1)

    @_require_connected
    def get_shutdown_time(self) -> AlarmTime:
        """Read alarm 2 (shutdown) as an :class:`AlarmTime` (BCD decoded)."""
        return self._get_alarm(Register.I2C_CONF_SECOND_ALARM2)

    def _get_alarm(self, second_register: Register) -> AlarmTime:
        base = int(second_register)
        with self._io_lock:
            second = bcd_to_dec(self._transport.read_byte(base))
            minute = bcd_to_dec(self._transport.read_byte(base + 1))
            hour = bcd_to_dec(self._transport.read_byte(base + 2))
            day = bcd_to_dec(self._transport.read_byte(base + 3))
        return AlarmTime(day=day, hour=hour, minute=minute, second=second)

    @_require_connected
    def set_startup_time(self, day: int, hour: int, minute: int, second: int) -> None:
        """Arm alarm 1 (startup). See :meth:`set_shutdown_time` for semantics."""
        self._set_alarm(Register.I2C_CONF_SECOND_ALARM1, day, hour, minute, second)

    @_require_connected
    def set_shutdown_time(self, day: int, hour: int, minute: int, second: int) -> None:
        """Arm alarm 2 (shutdown).

        The day register is written last to minimize the non-atomic write
        window [BUG-MAJ-01]. A warning is logged because alarm writes
        should be performed under the shared .wittypi.lock with the
        daemon stopped.

        :raises ValueError: when a field is out of range.
        """
        self._set_alarm(Register.I2C_CONF_SECOND_ALARM2, day, hour, minute, second)

    def _set_alarm(self, second_register: Register, day: int, hour: int,
                   minute: int, second: int) -> None:
        for name, value, low, high in (
                ("day", day, ALARM_DAY_MIN, ALARM_DAY_MAX),
                ("hour", hour, ALARM_HOUR_MIN, ALARM_HOUR_MAX),
                ("minute", minute, ALARM_MINUTE_MIN, ALARM_MINUTE_MAX),
                ("second", second, ALARM_SECOND_MIN, ALARM_SECOND_MAX)):
            if not isinstance(value, int) or not low <= value <= high:
                raise ValueError("%s value %r out of range %d-%d" % (name, value, low, high))
        logger.warning("Writing alarm registers without holding .wittypi.lock may "
                       "race with the daemon; stop the wittypi service and acquire "
                       "the lock for write operations.")
        base = int(second_register)
        with self._io_lock:
            # Day is written last to minimize the non-atomic write window
            # [BUG-MAJ-01].
            self._transport.write_byte(base, dec_to_bcd(second))
            self._transport.write_byte(base + 1, dec_to_bcd(minute))
            self._transport.write_byte(base + 2, dec_to_bcd(hour))
            self._transport.write_byte(base + 3, dec_to_bcd(day))

    @_require_connected
    def clear_startup_time(self) -> None:
        """Clear alarm 1 (startup) by zeroing its four registers."""
        self._clear_alarm(Register.I2C_CONF_SECOND_ALARM1)

    @_require_connected
    def clear_shutdown_time(self) -> None:
        """Clear alarm 2 (shutdown) by zeroing its four registers."""
        self._clear_alarm(Register.I2C_CONF_SECOND_ALARM2)

    def _clear_alarm(self, second_register: Register) -> None:
        base = int(second_register)
        with self._io_lock:
            for offset in range(4):
                self._transport.write_byte(base + offset, 0x00)

    @_require_connected
    def get_alarm_flags(self) -> Dict[str, bool]:
        """Read the alarm flags: config flags 39/40 and the RTC AF bit (CTRL2 bit 6)."""
        with self._io_lock:
            flag1 = self._transport.read_byte(Register.I2C_CONF_FLAG_ALARM1)
            flag2 = self._transport.read_byte(Register.I2C_CONF_FLAG_ALARM2)
            ctrl2 = self._transport.read_byte(Register.I2C_RTC_CTRL2)
        return {"alarm1": flag1 != 0, "alarm2": flag2 != 0, "rtc_af": bool(ctrl2 & 0x40)}

    @_require_connected
    def clear_alarm_flags(self) -> None:
        """Clear the alarm flags (clear_alarm_flags of utilities.sh).

        The AF bit of RTC_CTRL2 is cleared first, then both config flags.
        """
        with self._io_lock:
            ctrl2 = self._transport.read_byte(Register.I2C_RTC_CTRL2) & 0xBF
            self._transport.write_byte(Register.I2C_RTC_CTRL2, ctrl2)
            self._transport.write_byte(Register.I2C_CONF_FLAG_ALARM1, 0)
            self._transport.write_byte(Register.I2C_CONF_FLAG_ALARM2, 0)

    # ------------------------------------------------------------------
    # Voltage thresholds
    # ------------------------------------------------------------------

    @property
    @_require_connected
    def low_voltage_threshold(self) -> Optional[float]:
        """Low voltage threshold in volts, or None when disabled (0xFF)."""
        return self._get_voltage_threshold(Register.I2C_CONF_LOW_VOLTAGE)

    @_require_connected
    def get_low_voltage_threshold(self) -> Optional[float]:
        """Low voltage threshold in volts, or None when disabled (0xFF)."""
        return self.low_voltage_threshold

    @_require_connected
    def set_low_voltage_threshold(self, volts: float) -> None:
        """Set the low voltage threshold (stored in tenths of a volt).

        Range depends on the firmware: 3.0-4.2 V for L3V7 (ID 55),
        2.0-25.0 V otherwise. Passing 0 disables the threshold (0xFF).

        :raises ValueError: when volts is out of range.
        """
        self._set_voltage_threshold(Register.I2C_CONF_LOW_VOLTAGE, volts)

    @_require_connected
    def clear_low_voltage_threshold(self) -> None:
        """Disable the low voltage threshold (write 0xFF)."""
        self._transport.write_byte(Register.I2C_CONF_LOW_VOLTAGE, THRESHOLD_DISABLED)

    @property
    @_require_connected
    def recovery_voltage_threshold(self) -> Union[Optional[float], bool]:
        """Recovery threshold: volts (None when disabled), or a bool on L3V7.

        On the L3V7 (firmware ID 55) this register is boolean: True means
        "start up when USB 5V is connected".
        """
        value = self._transport.read_byte(Register.I2C_CONF_RECOVERY_VOLTAGE)
        if self._firmware_id == FIRMWARE_ID_L3V7:
            return value != 0
        return None if value == THRESHOLD_DISABLED else value / 10.0

    @_require_connected
    def get_recovery_voltage_threshold(self) -> Union[Optional[float], bool]:
        """Recovery threshold; see :attr:`recovery_voltage_threshold`."""
        return self.recovery_voltage_threshold

    @_require_connected
    def set_recovery_voltage_threshold(self, value: Union[float, bool]) -> None:
        """Set the recovery threshold.

        On the L3V7 (firmware ID 55) ``value`` is a bool (start on USB 5V).
        Otherwise it is a voltage in volts (2.0-25.0); 0 disables (0xFF).

        :raises ValueError: when value is out of range.
        """
        register = Register.I2C_CONF_RECOVERY_VOLTAGE
        if self._firmware_id == FIRMWARE_ID_L3V7:
            if not isinstance(value, bool):
                raise ValueError("on L3V7 the recovery register is boolean (USB 5V startup)")
            self._transport.write_byte(register, 1 if value else 0)
            return
        self._set_voltage_threshold(register, value)

    @_require_connected
    def clear_recovery_voltage_threshold(self) -> None:
        """Disable the recovery threshold (write 0xFF)."""
        self._transport.write_byte(Register.I2C_CONF_RECOVERY_VOLTAGE, THRESHOLD_DISABLED)

    def _get_voltage_threshold(self, register: Register) -> Optional[float]:
        value = self._transport.read_byte(register)
        return None if value == THRESHOLD_DISABLED else value / 10.0

    def _set_voltage_threshold(self, register: Register, volts: float) -> None:
        if not isinstance(volts, (int, float)) or isinstance(volts, bool):
            raise ValueError("threshold must be a number of volts, got %r" % volts)
        if volts == 0:
            self._transport.write_byte(register, THRESHOLD_DISABLED)
            return
        if self._firmware_id == FIRMWARE_ID_L3V7:
            low, high = LOW_VOLTAGE_MIN_L3V7, LOW_VOLTAGE_MAX_L3V7
        else:
            low, high = LOW_VOLTAGE_MIN, LOW_VOLTAGE_MAX
        if not low <= volts <= high:
            raise ValueError("threshold %.3f V out of range %.1f-%.1f V" % (volts, low, high))
        self._transport.write_byte(register, int(round(volts * 10)))

    # ------------------------------------------------------------------
    # Temperature actions
    # ------------------------------------------------------------------

    @_require_connected
    def get_over_temperature_action(self) -> int:
        """Over-temperature action code (0 none, 1 shutdown, 2 startup)."""
        return self._transport.read_byte(Register.I2C_CONF_OVER_TEMP_ACTION)

    @_require_connected
    def get_over_temperature_point(self) -> int:
        """Over-temperature threshold in Celsius (signed, from LM75B TOS)."""
        raw = self._transport.read_byte(Register.I2C_LM75B_TOS)
        return decode_signed_byte(raw, 256)

    @_require_connected
    def set_over_temperature_action(self, action: int, point: int) -> None:
        """Set the over-temperature action and threshold.

        The threshold is written to both the config register and the LM75B
        proxy register TOS, like ``set_over_temperature_action`` does.

        :param action: 0 none, 1 shutdown, 2 startup.
        :param point: threshold in Celsius, integer in -30..80.
        :raises ValueError: on invalid action or out-of-range point.
        """
        self._set_temperature_action(Register.I2C_CONF_OVER_TEMP_ACTION,
                                     Register.I2C_LM75B_TOS,
                                     Register.I2C_CONF_OVER_TEMP_POINT,
                                     action, point)

    @_require_connected
    def clear_over_temperature_action(self) -> None:
        """Disable the over-temperature action (action register to 0)."""
        self._transport.write_byte(Register.I2C_CONF_OVER_TEMP_ACTION, TEMP_ACTION_NONE)

    @_require_connected
    def get_below_temperature_action(self) -> int:
        """Below-temperature action code (0 none, 1 shutdown, 2 startup)."""
        return self._transport.read_byte(Register.I2C_CONF_BELOW_TEMP_ACTION)

    @_require_connected
    def get_below_temperature_point(self) -> int:
        """Below-temperature threshold in Celsius (signed, from LM75B THYST)."""
        raw = self._transport.read_byte(Register.I2C_LM75B_THYST)
        return decode_signed_byte(raw, 256)

    @_require_connected
    def set_below_temperature_action(self, action: int, point: int) -> None:
        """Set the below-temperature action and threshold.

        The threshold is written to both the config register and the LM75B
        proxy register THYST, like ``set_below_temperature_action`` does.

        :raises ValueError: on invalid action or out-of-range point.
        """
        self._set_temperature_action(Register.I2C_CONF_BELOW_TEMP_ACTION,
                                     Register.I2C_LM75B_THYST,
                                     Register.I2C_CONF_BELOW_TEMP_POINT,
                                     action, point)

    @_require_connected
    def clear_below_temperature_action(self) -> None:
        """Disable the below-temperature action (action register to 0)."""
        self._transport.write_byte(Register.I2C_CONF_BELOW_TEMP_ACTION, TEMP_ACTION_NONE)

    def _set_temperature_action(self, action_register: Register, proxy_register: Register,
                                point_register: Register, action: int, point: int) -> None:
        if action not in (TEMP_ACTION_NONE, TEMP_ACTION_SHUTDOWN, TEMP_ACTION_STARTUP):
            raise ValueError("action must be 0 (none), 1 (shutdown) or 2 (startup), got %r"
                             % action)
        if not isinstance(point, int) or not TEMP_POINT_MIN <= point <= TEMP_POINT_MAX:
            raise ValueError("temperature point must be an integer in %d..%d, got %r"
                             % (TEMP_POINT_MIN, TEMP_POINT_MAX, point))
        encoded = encode_signed_byte(point, 256)  # negative values stored as +256
        with self._io_lock:
            self._transport.write_byte(action_register, action)
            self._transport.write_byte(proxy_register, encoded)
            self._transport.write_byte(point_register, encoded)

    # ------------------------------------------------------------------
    # Other settings (registers 17-26 and 47)
    # ------------------------------------------------------------------

    @property
    @_require_connected
    def default_on(self) -> bool:
        """Default state at power-on (register 17)."""
        return self._transport.read_byte(Register.I2C_CONF_DEFAULT_ON) != 0

    @default_on.setter
    @_require_connected
    def default_on(self, value: bool) -> None:
        if not isinstance(value, (bool, int)) or value not in (0, 1):
            raise ValueError("default_on must be 0/1 or False/True, got %r" % value)
        self._transport.write_byte(Register.I2C_CONF_DEFAULT_ON, 1 if value else 0)

    @property
    @_require_connected
    def power_cut_delay(self) -> float:
        """Delay in seconds before power is cut after shutdown (register 21, tenths)."""
        return self._transport.read_byte(Register.I2C_CONF_POWER_CUT_DELAY) / 10.0

    @power_cut_delay.setter
    @_require_connected
    def power_cut_delay(self, seconds: float) -> None:
        max_delay = 25.0 if self._firmware_id >= FIRMWARE_ID_POWER_CUT_DELAY_25V else 8.0
        if not 0.0 <= seconds <= max_delay:
            raise ValueError("power cut delay %.3f s out of range 0.0-%.1f s"
                             % (seconds, max_delay))
        self._transport.write_byte(Register.I2C_CONF_POWER_CUT_DELAY,
                                   int(round(seconds * 10)))

    @property
    @_require_connected
    def pulse_interval(self) -> int:
        """Pulsing interval in seconds during sleep (register 18, 1-20)."""
        return self._transport.read_byte(Register.I2C_CONF_PULSE_INTERVAL)

    @pulse_interval.setter
    @_require_connected
    def pulse_interval(self, seconds: int) -> None:
        if not PULSE_INTERVAL_MIN <= seconds <= PULSE_INTERVAL_MAX:
            raise ValueError("pulse interval must be %d-%d s, got %r"
                             % (PULSE_INTERVAL_MIN, PULSE_INTERVAL_MAX, seconds))
        self._transport.write_byte(Register.I2C_CONF_PULSE_INTERVAL, seconds)

    @property
    @_require_connected
    def white_led_duration(self) -> int:
        """White LED duration in milliseconds (register 20, 0-254)."""
        return self._transport.read_byte(Register.I2C_CONF_BLINK_LED)

    @white_led_duration.setter
    @_require_connected
    def white_led_duration(self, milliseconds: int) -> None:
        if not LED_DURATION_MIN <= milliseconds <= LED_DURATION_MAX:
            raise ValueError("white LED duration must be %d-%d ms, got %r"
                             % (LED_DURATION_MIN, LED_DURATION_MAX, milliseconds))
        self._transport.write_byte(Register.I2C_CONF_BLINK_LED, milliseconds)

    @property
    @_require_connected
    def dummy_load_duration(self) -> int:
        """Dummy load duration in milliseconds (register 23, 0-254)."""
        return self._transport.read_byte(Register.I2C_CONF_DUMMY_LOAD)

    @dummy_load_duration.setter
    @_require_connected
    def dummy_load_duration(self, milliseconds: int) -> None:
        if not DUMMY_LOAD_DURATION_MIN <= milliseconds <= DUMMY_LOAD_DURATION_MAX:
            raise ValueError("dummy load duration must be %d-%d ms, got %r"
                             % (DUMMY_LOAD_DURATION_MIN, DUMMY_LOAD_DURATION_MAX, milliseconds))
        self._transport.write_byte(Register.I2C_CONF_DUMMY_LOAD, milliseconds)

    @property
    @_require_connected
    def vin_adjustment(self) -> float:
        """Input voltage adjustment in volts (register 24, signed hundredths)."""
        return decode_signed_byte(self._transport.read_byte(Register.I2C_CONF_ADJ_VIN), 255) / 100.0

    @vin_adjustment.setter
    @_require_connected
    def vin_adjustment(self, volts: float) -> None:
        self._set_adjustment(Register.I2C_CONF_ADJ_VIN, volts, "Vin")

    @property
    @_require_connected
    def vout_adjustment(self) -> float:
        """Output voltage adjustment in volts (register 25, signed hundredths)."""
        return decode_signed_byte(self._transport.read_byte(Register.I2C_CONF_ADJ_VOUT), 255) / 100.0

    @vout_adjustment.setter
    @_require_connected
    def vout_adjustment(self, volts: float) -> None:
        self._set_adjustment(Register.I2C_CONF_ADJ_VOUT, volts, "Vout")

    @property
    @_require_connected
    def iout_adjustment(self) -> float:
        """Output current adjustment in amps (register 26, signed hundredths)."""
        return decode_signed_byte(self._transport.read_byte(Register.I2C_CONF_ADJ_IOUT), 255) / 100.0

    @iout_adjustment.setter
    @_require_connected
    def iout_adjustment(self, amps: float) -> None:
        self._set_adjustment(Register.I2C_CONF_ADJ_IOUT, amps, "Iout")

    def _set_adjustment(self, register: Register, value: float, name: str) -> None:
        if not isinstance(value, (int, float)) or isinstance(value, bool) \
                or not ADJUSTMENT_MIN <= value <= ADJUSTMENT_MAX:
            raise ValueError("%s adjustment must be in %.2f..%.2f, got %r"
                             % (name, ADJUSTMENT_MIN, ADJUSTMENT_MAX, value))
        centi = int(round(value * 100))
        # Negative adjustments are stored as +255 (set_vin_adjustment).
        self._transport.write_byte(register, encode_signed_byte(centi, 255))

    @property
    @_require_connected
    def default_on_delay(self) -> int:
        """Auto-startup delay in seconds (register 47, 0-10).

        :raises WittyPiError: when the firmware revision is below 2.
        """
        self._check_default_on_delay_support()
        return self._transport.read_byte(Register.I2C_CONF_DEFAULT_ON_DELAY)

    @default_on_delay.setter
    @_require_connected
    def default_on_delay(self, seconds: int) -> None:
        self._check_default_on_delay_support()
        if not DEFAULT_ON_DELAY_MIN <= seconds <= DEFAULT_ON_DELAY_MAX:
            raise ValueError("default ON delay must be %d-%d s, got %r"
                             % (DEFAULT_ON_DELAY_MIN, DEFAULT_ON_DELAY_MAX, seconds))
        self._transport.write_byte(Register.I2C_CONF_DEFAULT_ON_DELAY, seconds)

    def _check_default_on_delay_support(self) -> None:
        if self._firmware_revision < DEFAULT_ON_DELAY_MIN_FW_REVISION:
            raise WittyPiError("register I2C_CONF_DEFAULT_ON_DELAY requires firmware "
                               "revision >= %d (got %d)"
                               % (DEFAULT_ON_DELAY_MIN_FW_REVISION, self._firmware_revision))

    # ------------------------------------------------------------------
    # Shutdown and full state dump
    # ------------------------------------------------------------------

    @_require_connected
    def request_shutdown(self) -> None:
        """Clear the alarm flags then shut the system down (do_shutdown).

        Requires root. GPIO handling (HALT pin restore) is out of scope for
        the library and stays with daemon.sh.

        :raises WittyPiError: when not root or the shutdown command fails.
        """
        self._require_root("request_shutdown")
        self.clear_alarm_flags()
        shutdown_bin = shutil.which("shutdown") or "/sbin/shutdown"  # [STD-03]
        try:
            subprocess.run([shutdown_bin, "-h", "now"], check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise WittyPiError("shutdown command failed: %s" % exc)
        logger.info("Shutdown requested.")

    @_require_connected
    def dump(self) -> Dict[str, Optional[int]]:
        """Read every accessible register (0-71) and return them by name.

        Strictly read-only: no write transaction is ever emitted, so the
        method is usable without the instance lock and without stopping the
        service. A register that fails to read gets the value None and is
        listed, with its error, under the ``dump_errors`` key.

        :return: ordered dict ``{register_name: value}`` plus ``dump_errors``.
        """
        result: Dict[str, Optional[int]] = {}
        errors: Dict[str, str] = {}
        with self._io_lock:
            for register in range(DUMP_REGISTER_FIRST, DUMP_REGISTER_LAST + 1):
                name = register_name(register)
                try:
                    result[name] = self._transport.read_byte(register)
                except WittyPiCommunicationError as exc:
                    result[name] = None
                    errors[name] = str(exc)
        result["dump_errors"] = errors  # type: ignore[assignment]
        logger.debug("dump: %d registers read, %d failures.",
                     len(result) - 1, len(errors))
        return result

    @_require_connected
    def dump_decoded(self) -> Dict[str, object]:
        """High-level decoded view of the board state.

        Reuses only the public readers of this class (no duplicated formula).

        :return: dict of interpreted values (voltages, current, temperature,
            RTC time, alarms, thresholds, settings, startup reason).
        """
        return {
            "firmware_id": self.firmware_id,
            "firmware_revision": self.firmware_revision,
            "power_mode": self.power_mode,
            "low_voltage_shutdown_occurred": self.low_voltage_shutdown_occurred,
            "input_voltage": self.input_voltage,
            "output_voltage": self.output_voltage,
            "output_current": self.output_current,
            "temperature": self.temperature,
            "rtc_time": self.get_rtc_time(),
            "rtc_has_bad_time": self.rtc_has_bad_time,
            "startup_time": self.get_startup_time(),
            "shutdown_time": self.get_shutdown_time(),
            "alarm_flags": self.get_alarm_flags(),
            "low_voltage_threshold": self.get_low_voltage_threshold(),
            "recovery_voltage_threshold": self.get_recovery_voltage_threshold(),
            "over_temperature_action": self.get_over_temperature_action(),
            "over_temperature_point": self.get_over_temperature_point(),
            "below_temperature_action": self.get_below_temperature_action(),
            "below_temperature_point": self.get_below_temperature_point(),
            "default_on": self.default_on,
            "power_cut_delay": self.power_cut_delay,
            "pulse_interval": self.pulse_interval,
            "white_led_duration": self.white_led_duration,
            "dummy_load_duration": self.dummy_load_duration,
            "vin_adjustment": self.vin_adjustment,
            "vout_adjustment": self.vout_adjustment,
            "iout_adjustment": self.iout_adjustment,
            "startup_reason": self.startup_reason,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _require_root(operation: str) -> None:
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            raise WittyPiError("%s requires root privileges" % operation)

    @staticmethod
    def _run_checked(command: list, description: str) -> None:
        binary = shutil.which(command[0]) or command[0]
        try:
            subprocess.run([binary] + command[1:], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise WittyPiError("failed to %s: %s" % (description, exc))
