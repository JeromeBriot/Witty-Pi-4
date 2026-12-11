# @file constants.py
# @brief Register map, addresses, reason codes and limits of the Witty Pi 4 MCU.
# @author Jerome Briot
# @date 11/12/2026
"""Constants of the Witty Pi 4 Python library.

The register map mirrors ``utilities.sh`` one to one (same names, same
values). If this module and the shell reference scripts ever diverge, the
shell scripts prevail.
"""

from enum import IntEnum

# Default I2C bus and MCU address (see utilities.sh).
DEFAULT_I2C_BUS = 1
DEFAULT_I2C_ADDRESS = 0x08

# Firmware IDs.
FIRMWARE_ID_L3V7 = 55       # Witty Pi 4 L3V7
FIRMWARE_ID_OBSERVED = 0x26  # Witty Pi 4 / Mini observed on user hardware

# Power cut delay upper bound depends on the firmware ID (wittyPi.sh):
# firmware ID >= 38 allows up to 25.0 s, older firmware up to 8.0 s.
FIRMWARE_ID_POWER_CUT_DELAY_25V = 38

# Low voltage threshold range (volts), per firmware family.
LOW_VOLTAGE_MIN_L3V7 = 3.0
LOW_VOLTAGE_MAX_L3V7 = 4.2
LOW_VOLTAGE_MIN = 2.0
LOW_VOLTAGE_MAX = 25.0

# Register value meaning "threshold disabled".
THRESHOLD_DISABLED = 0xFF

# Temperature action thresholds (degrees Celsius, integer).
TEMP_POINT_MIN = -30
TEMP_POINT_MAX = 80

# Temperature action codes.
TEMP_ACTION_NONE = 0
TEMP_ACTION_SHUTDOWN = 1
TEMP_ACTION_STARTUP = 2

# Adjustment range (volts or amps, stored in hundredths).
ADJUSTMENT_MIN = -1.27
ADJUSTMENT_MAX = 1.27

# Miscellaneous setting ranges.
PULSE_INTERVAL_MIN = 1
PULSE_INTERVAL_MAX = 20
LED_DURATION_MIN = 0
LED_DURATION_MAX = 254
DUMMY_LOAD_DURATION_MIN = 0
DUMMY_LOAD_DURATION_MAX = 254
DEFAULT_ON_DELAY_MIN = 0
DEFAULT_ON_DELAY_MAX = 10
# Register I2C_CONF_DEFAULT_ON_DELAY is only available from this firmware
# revision on (wittyPi.sh).
DEFAULT_ON_DELAY_MIN_FW_REVISION = 2

# Alarm field ranges (wittyPi.sh input validation).
ALARM_DAY_MIN = 1
ALARM_DAY_MAX = 31
ALARM_HOUR_MIN = 0
ALARM_HOUR_MAX = 23
ALARM_MINUTE_MIN = 0
ALARM_MINUTE_MAX = 59
ALARM_SECOND_MIN = 0
ALARM_SECOND_MAX = 59

# Retry policy of the I2C transport (mirrors i2c_read/i2c_write: the 4th
# failure is propagated, never silenced [BUG-CRIT-02]).
MAX_ATTEMPTS = 4
DEFAULT_RETRY_DELAY = 1.0
# Card detection mirrors daemon.sh: five attempts on the identity register.
DETECT_ATTEMPTS = 5

# Full readable register range of the board, used by WittyPi.dump().
DUMP_REGISTER_FIRST = 0
DUMP_REGISTER_LAST = 71

# HTTPS endpoint used to fetch network time (never plain HTTP [SEC-05]).
NETWORK_TIME_URL = "https://www.google.com"
NETWORK_TIME_TIMEOUT = 5.0

# systemd service name of the daemon (see daemon.sh / install.sh).
SERVICE_NAME = "wittypi"


class Register(IntEnum):
    """MCU register map, identical to the readonly variables of utilities.sh."""

    I2C_ID = 0
    I2C_VOLTAGE_IN_I = 1
    I2C_VOLTAGE_IN_D = 2
    I2C_VOLTAGE_OUT_I = 3
    I2C_VOLTAGE_OUT_D = 4
    I2C_CURRENT_OUT_I = 5
    I2C_CURRENT_OUT_D = 6
    I2C_POWER_MODE = 7
    I2C_LV_SHUTDOWN = 8
    I2C_ALARM1_TRIGGERED = 9
    I2C_ALARM2_TRIGGERED = 10
    I2C_ACTION_REASON = 11
    I2C_FW_REVISION = 12

    I2C_CONF_ADDRESS = 16
    I2C_CONF_DEFAULT_ON = 17
    I2C_CONF_PULSE_INTERVAL = 18
    I2C_CONF_LOW_VOLTAGE = 19
    I2C_CONF_BLINK_LED = 20
    I2C_CONF_POWER_CUT_DELAY = 21
    I2C_CONF_RECOVERY_VOLTAGE = 22
    I2C_CONF_DUMMY_LOAD = 23
    I2C_CONF_ADJ_VIN = 24
    I2C_CONF_ADJ_VOUT = 25
    I2C_CONF_ADJ_IOUT = 26

    I2C_CONF_SECOND_ALARM1 = 27
    I2C_CONF_MINUTE_ALARM1 = 28
    I2C_CONF_HOUR_ALARM1 = 29
    I2C_CONF_DAY_ALARM1 = 30
    I2C_CONF_WEEKDAY_ALARM1 = 31

    I2C_CONF_SECOND_ALARM2 = 32
    I2C_CONF_MINUTE_ALARM2 = 33
    I2C_CONF_HOUR_ALARM2 = 34
    I2C_CONF_DAY_ALARM2 = 35
    I2C_CONF_WEEKDAY_ALARM2 = 36

    I2C_CONF_RTC_OFFSET = 37
    I2C_CONF_RTC_ENABLE_TC = 38
    I2C_CONF_FLAG_ALARM1 = 39
    I2C_CONF_FLAG_ALARM2 = 40

    I2C_CONF_IGNORE_POWER_MODE = 41
    I2C_CONF_IGNORE_LV_SHUTDOWN = 42

    I2C_CONF_BELOW_TEMP_ACTION = 43
    I2C_CONF_BELOW_TEMP_POINT = 44
    I2C_CONF_OVER_TEMP_ACTION = 45
    I2C_CONF_OVER_TEMP_POINT = 46
    I2C_CONF_DEFAULT_ON_DELAY = 47

    I2C_LM75B_TEMPERATURE = 50
    I2C_LM75B_CONF = 51
    I2C_LM75B_THYST = 52
    I2C_LM75B_TOS = 53

    I2C_RTC_CTRL1 = 54
    I2C_RTC_CTRL2 = 55
    I2C_RTC_OFFSET = 56
    I2C_RTC_RAM_BYTE = 57
    I2C_RTC_SECONDS = 58
    I2C_RTC_MINUTES = 59
    I2C_RTC_HOURS = 60
    I2C_RTC_DAYS = 61
    I2C_RTC_WEEKDAYS = 62
    I2C_RTC_MONTHS = 63
    I2C_RTC_YEARS = 64
    I2C_RTC_SECOND_ALARM = 65
    I2C_RTC_MINUTE_ALARM = 66
    I2C_RTC_HOUR_ALARM = 67
    I2C_RTC_DAY_ALARM = 68
    I2C_RTC_WEEKDAY_ALARM = 69
    I2C_RTC_TIMER_VALUE = 70
    I2C_RTC_TIMER_MODE = 71


class ActionReason(IntEnum):
    """Startup/shutdown reason codes (register I2C_ACTION_REASON)."""

    ALARM1 = 0x01
    ALARM2 = 0x02
    CLICK = 0x03
    LOW_VOLTAGE = 0x04
    VOLTAGE_RESTORE = 0x05
    OVER_TEMPERATURE = 0x06
    BELOW_TEMPERATURE = 0x07
    ALARM1_DELAYED = 0x08
    USB_5V_CONNECTED = 0x09
    POWER_CONNECTED = 0x0A
    REBOOT = 0x0B
    GUARANTEED_WAKE = 0x0C


def register_name(register: int) -> str:
    """Return the utilities.sh-style name of a register number.

    :param register: register number (0-255).
    :return: enum member name, or ``REGISTER_<n>`` when unmapped.
    """
    try:
        return Register(register).name
    except ValueError:
        return "REGISTER_%d" % register
