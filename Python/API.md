# wittypi - API reference

Public API of the `wittypi` Python library (distribution name `wittypi4`).
Everything below is imported from the package root:

```python
from wittypi import WittyPi, WittyPiError, WittyPiLock, parse_schedule, ...
```

Qualified module imports (e.g. `from wittypi.wittypi import WittyPi`) are not
the reference interface. All names listed here are re-exported in
`wittypi.__all__`.

Conventions for any integrating project:

- The library never prints, never reads stdin, never exits the process, never
  configures logging. It logs through the standard logger named `wittypi`.
- Every error is raised as a subclass of `WittyPiError`.
- Out-of-range setting values raise `ValueError`; calling a method before a
  successful `init()` raises `WittyPiNotConnectedError`.
- `init()` returns `False` (no exception) when the board is absent.
- The constructor performs no bus transaction; hardware access starts at
  `init()`. Default bus: I2C bus 1, address `0x08`.

## Exceptions

| Class | Raised when |
|---|---|
| `WittyPiError` | Base class of all library errors. |
| `WittyPiNotConnectedError` | A method needs the board but `init()` did not detect it. |
| `WittyPiCommunicationError` | An I2C transaction failed after all retries (4 attempts). |
| `WittyPiLockError` | The `.wittypi.lock` cannot be acquired (live holder, non-reentrant double acquire, failed takeover). |
| `ScheduleError` | A schedule.wpi file is invalid (zero duration, unknown state, missing BEGIN/END, no ON or no OFF state). |

## Data types

| Type | Definition |
|---|---|
| `AlarmTime` | NamedTuple `(day, hour, minute, second)` - decoded alarm registers (BCD). |
| `Schedule` | Dataclass `(begin: datetime, end: datetime, states: list[ScheduleState])`. |
| `ScheduleState` | Dataclass `(state: "ON"\|"OFF", duration: int seconds, wait: bool, raw: str)`. |
| `NextEvents` | Dataclass `(next_startup: datetime\|None, next_shutdown: datetime\|None, ended: bool)`. |
| `Register` | IntEnum of the MCU register map (names identical to `utilities.sh`). |
| `ActionReason` | IntEnum of startup/shutdown reason codes `0x01`-`0x0C` (`ALARM1` ... `GUARANTEED_WAKE`). |

## Class `WittyPi` (facade)

```python
WittyPi(transport=None, i2c_bus=1, address=0x08, retry_delay=1.0, owns_transport=None)
```

- `transport`: optional `I2CTransport`. If None, an `SMBus2Transport` is created
  (bus opened in the constructor, but no transaction is emitted before `init()`).
- `owns_transport`: default True when the transport was created internally,
  False when injected; `close()` only closes an owned transport.

### Lifecycle

| Member | Signature | Notes |
|---|---|---|
| `init` | `init(detect_attempts=5) -> bool` | Reads `I2C_ID` with bounded retries (no bus scan). Returns False without raising if absent. Caches `firmware_id`/`firmware_revision`, logs an info line. |
| `is_connected` | property `-> bool` | Last known detection state. |
| `close` | `close() -> None` | Closes the transport if owned. |
| context manager | `with WittyPi(...) as wp:` | `__exit__` calls `close()`. |

### Identity and state (read-only properties)

| Property | Type | Register / formula |
|---|---|---|
| `firmware_id` | int | `I2C_ID` (55 = L3V7, 0x26 observed on Witty Pi 4) |
| `firmware_revision` | int | `I2C_FW_REVISION` |
| `power_mode` | int | `I2C_POWER_MODE` |
| `low_voltage_shutdown_occurred` | bool | `I2C_LV_SHUTDOWN` != 0 |
| `input_voltage` | float (V) | `I2C_VOLTAGE_IN_I + I2C_VOLTAGE_IN_D/100` |
| `output_voltage` | float (V) | `I2C_VOLTAGE_OUT_I + I2C_VOLTAGE_OUT_D/100` |
| `output_current` | float (A) | `I2C_CURRENT_OUT_I + I2C_CURRENT_OUT_D/100` |
| `startup_reason` | str | `I2C_ACTION_REASON` decoded; unknown -> `"UNKNOWN_0xXX"` |
| `shutdown_reason` | str | same register, decoded |
| `temperature` | float (deg C) | word read of `I2C_LM75B_TEMPERATURE`, byte swap, 11 bits, two's complement, x0.125 |
| `rtc_has_bad_time` | bool | `I2C_RTC_YEARS` == 0 |

### Real-time clock

| Method | Signature | Notes |
|---|---|---|
| `get_rtc_time` | `get_rtc_time() -> datetime` | Naive datetime from registers 58-64 (BCD); 2-digit year read as 20xx; seconds masked 0x7F. |
| `set_rtc_from_system` | `set_rtc_from_system() -> None` | Writes system time to RTC registers 58-64 in BCD. |
| `set_system_from_rtc` | `set_system_from_rtc() -> None` | Requires root; runs `timedatectl set-ntp 0` then `date -s @ts`. |
| `sync_with_network_time` | `sync_with_network_time() -> None` | Requires root; HTTPS HEAD `Date` header (never HTTP), bounded timeout; applies to system then RTC. |

### Alarms (startup = alarm 1, registers 27-30; shutdown = alarm 2, registers 32-35)

| Method | Signature | Notes |
|---|---|---|
| `get_startup_time` / `get_shutdown_time` | `-> AlarmTime` | BCD decoded. |
| `set_startup_time` / `set_shutdown_time` | `(day, hour, minute, second) -> None` | Raises ValueError outside day 1-31, hour 0-23, minute/second 0-59. Writes second, minute, hour, then day last (minimizes the non-atomic window). Logs a WARNING: writes should be done under `.wittypi.lock` with the daemon stopped. |
| `clear_startup_time` / `clear_shutdown_time` | `-> None` | Zeroes the four alarm registers. |
| `get_alarm_flags` | `-> dict` | `{"alarm1": bool, "alarm2": bool, "rtc_af": bool}` from registers 39, 40 and RTC_CTRL2 bit 6. |
| `clear_alarm_flags` | `-> None` | Clears CTRL2 AF bit (0xBF mask), then registers 39 and 40. |

### Voltage thresholds

| Method | Signature | Notes |
|---|---|---|
| `get_low_voltage_threshold` / property `low_voltage_threshold` | `-> float \| None` | Volts; None when 0xFF (disabled). Register 19, stored in tenths. |
| `set_low_voltage_threshold` | `(volts: float) -> None` | Range 3.0-4.2 on L3V7 (ID 55), else 2.0-25.0; 0 disables (0xFF). ValueError out of range. |
| `clear_low_voltage_threshold` | `-> None` | Writes 0xFF. |
| `get_recovery_voltage_threshold` / property `recovery_voltage_threshold` | `-> float \| None \| bool` | Register 22. On L3V7: bool (start on USB 5V). Else volts (None = disabled). |
| `set_recovery_voltage_threshold` | `(value: float \| bool) -> None` | Bool on L3V7, volts (2.0-25.0, 0 disables) otherwise. |
| `clear_recovery_voltage_threshold` | `-> None` | Writes 0xFF. |

### Temperature actions (action 0=none, 1=shutdown, 2=startup; point -30..80 deg C, signed byte)

| Method | Signature |
|---|---|
| `get_over_temperature_action` / `get_over_temperature_point` | `-> int` (action from register 45; point from LM75B TOS register 53, signed) |
| `set_over_temperature_action` | `(action: int, point: int) -> None` (also writes register 46; ValueError on bad action/point) |
| `clear_over_temperature_action` | `-> None` (register 45 = 0) |
| `get_below_temperature_action` / `get_below_temperature_point` | `-> int` (register 43; LM75B THYST register 52, signed) |
| `set_below_temperature_action` | `(action: int, point: int) -> None` (also writes register 44) |
| `clear_below_temperature_action` | `-> None` (register 43 = 0) |

### Other settings (read/write properties)

| Property | Type | Range / encoding | Register |
|---|---|---|---|
| `default_on` | bool | 0/1 | 17 |
| `power_cut_delay` | float (s) | 0.0-8.0, or 0.0-25.0 when firmware ID >= 38; stored in tenths | 21 |
| `pulse_interval` | int (s) | 1-20 | 18 |
| `white_led_duration` | int (ms) | 0-254 | 20 |
| `dummy_load_duration` | int (ms) | 0-254 | 23 |
| `vin_adjustment` / `vout_adjustment` / `iout_adjustment` | float | -1.27..1.27; hundredths, negatives stored as +255 | 24/25/26 |
| `default_on_delay` | int (s) | 0-10; requires firmware revision >= 2, else `WittyPiError` | 47 |

All setters raise `ValueError` on out-of-range values.

### Shutdown and full-state extraction

| Method | Signature | Notes |
|---|---|---|
| `request_shutdown` | `request_shutdown() -> None` | Requires root. Clears alarm flags, then `shutdown -h now` (resolved path). GPIO stays with daemon.sh. |
| `dump` | `dump() -> dict` | Read-only scan of registers 0-71: `{register_name: value, ..., "dump_errors": {name: msg}}`. A failing register gets None and is listed in `dump_errors`. No write is ever emitted: usable without lock, service can stay active. |
| `dump_decoded` | `dump_decoded() -> dict` | High-level decoded view (voltages, current, temperature, RTC, alarms, thresholds, settings, reason), reusing only the public readers. |

## Transports

| Class | Signature | Notes |
|---|---|---|
| `I2CTransport` | abstract; `__init__(retry_delay=1.0, max_attempts=4)` | Public: `read_byte(reg)`, `read_word(reg)`, `write_byte(reg, value)`, `write_word(reg, value)`, `close()`. Retries up to 4 attempts, then `WittyPiCommunicationError`; writes are verified by read-back. |
| `SMBus2Transport` | `(bus: int \| smbus2.SMBus = 1, address=0x08, retry_delay=1.0, max_attempts=4)` | Encapsulates smbus2 (lazy import). An injected `SMBus` instance is reused as-is and never closed. Word accessors are little-endian (same as `i2cget ... w`). |

## Instance lock and service coordination

| Name | Signature | Notes |
|---|---|---|
| `WittyPiLock` | `WittyPiLock(path=None)` | `.wittypi.lock` compatible with daemon.sh: exclusive create + PID, live-holder detection, verified stale takeover, non-reentrant. Methods: `acquire()`, `release()`, property `held`; context manager. |
| `default_lock_path` | `default_lock_path() -> Path` | Resolution order: `WITTYPI_LOCK` env, `$WITTYPI_HOME/.wittypi.lock`, `~/App/Witty_Pi/.wittypi.lock`. Set `WITTYPI_LOCK` to the daemon install dir (see `systemctl cat wittypi`). |
| `ServiceCoordinator` | `(service_name="wittypi", lock_path=None)` | `is_active()`, `stop()` (systemctl stop + bounded wait for lock release), `restart()` (only if it was active). |
| `stop_service` / `restart_service` | module-level functions | Thin wrappers on a default coordinator, per the scoping document. |

## Schedule planning

| Name | Signature | Notes |
|---|---|---|
| `parse_schedule` | `parse_schedule(path) -> Schedule` | `#` comments, CRLF tolerated, `BEGIN`/`END AAAA-MM-JJ HH:MM:SS`, states `ON`/`OFF D# H# M# S#`; `WAIT` suffix recorded but not planned. `ScheduleError` on zero duration, unknown state, empty file, missing BEGIN/END. |
| `compute_next_events` | `compute_next_events(schedule, now: datetime) -> NextEvents` | Faithful port of the runScript.sh loop (cycle skipping, needs at least one ON and one OFF). |
| `apply_schedule` | `apply_schedule(wittypi, schedule, now, lock=None) -> NextEvents` | Arms alarm 1/2 from the computed events; pass a `WittyPiLock` to hold it during the writes. |

## Conversion helpers

| Function | Signature |
|---|---|
| `bcd_to_dec` / `dec_to_bcd` | `(int) -> int` BCD conversions (dec_to_bcd raises ValueError outside 0-99). |
| `encode_signed_byte` / `decode_signed_byte` | `(value, modulo) -> int` two's-complement byte encoding (modulo 256 for temperature points, 255 for adjustments). |
| `register_name` | `(register: int) -> str` utilities.sh-style name, `REGISTER_<n>` fallback. |

## Register map (constants.Register)

Registers 13-15, 48 and 49 are not mapped (`register_name` returns
`REGISTER_<n>` for them).

| Register | Name | Register | Name |
|---|---|---|---|
| 0 | `I2C_ID` | 36 | `I2C_CONF_WEEKDAY_ALARM2` |
| 1 | `I2C_VOLTAGE_IN_I` | 37 | `I2C_CONF_RTC_OFFSET` |
| 2 | `I2C_VOLTAGE_IN_D` | 38 | `I2C_CONF_RTC_ENABLE_TC` |
| 3 | `I2C_VOLTAGE_OUT_I` | 39 | `I2C_CONF_FLAG_ALARM1` |
| 4 | `I2C_VOLTAGE_OUT_D` | 40 | `I2C_CONF_FLAG_ALARM2` |
| 5 | `I2C_CURRENT_OUT_I` | 41 | `I2C_CONF_IGNORE_POWER_MODE` |
| 6 | `I2C_CURRENT_OUT_D` | 42 | `I2C_CONF_IGNORE_LV_SHUTDOWN` |
| 7 | `I2C_POWER_MODE` | 43 | `I2C_CONF_BELOW_TEMP_ACTION` |
| 8 | `I2C_LV_SHUTDOWN` | 44 | `I2C_CONF_BELOW_TEMP_POINT` |
| 9 | `I2C_ALARM1_TRIGGERED` | 45 | `I2C_CONF_OVER_TEMP_ACTION` |
| 10 | `I2C_ALARM2_TRIGGERED` | 46 | `I2C_CONF_OVER_TEMP_POINT` |
| 11 | `I2C_ACTION_REASON` | 47 | `I2C_CONF_DEFAULT_ON_DELAY` |
| 12 | `I2C_FW_REVISION` | 50 | `I2C_LM75B_TEMPERATURE` |
| 16 | `I2C_CONF_ADDRESS` | 51 | `I2C_LM75B_CONF` |
| 17 | `I2C_CONF_DEFAULT_ON` | 52 | `I2C_LM75B_THYST` |
| 18 | `I2C_CONF_PULSE_INTERVAL` | 53 | `I2C_LM75B_TOS` |
| 19 | `I2C_CONF_LOW_VOLTAGE` | 54 | `I2C_RTC_CTRL1` |
| 20 | `I2C_CONF_BLINK_LED` | 55 | `I2C_RTC_CTRL2` |
| 21 | `I2C_CONF_POWER_CUT_DELAY` | 56 | `I2C_RTC_OFFSET` |
| 22 | `I2C_CONF_RECOVERY_VOLTAGE` | 57 | `I2C_RTC_RAM_BYTE` |
| 23 | `I2C_CONF_DUMMY_LOAD` | 58 | `I2C_RTC_SECONDS` |
| 24 | `I2C_CONF_ADJ_VIN` | 59 | `I2C_RTC_MINUTES` |
| 25 | `I2C_CONF_ADJ_VOUT` | 60 | `I2C_RTC_HOURS` |
| 26 | `I2C_CONF_ADJ_IOUT` | 61 | `I2C_RTC_DAYS` |
| 27 | `I2C_CONF_SECOND_ALARM1` | 62 | `I2C_RTC_WEEKDAYS` |
| 28 | `I2C_CONF_MINUTE_ALARM1` | 63 | `I2C_RTC_MONTHS` |
| 29 | `I2C_CONF_HOUR_ALARM1` | 64 | `I2C_RTC_YEARS` |
| 30 | `I2C_CONF_DAY_ALARM1` | 65 | `I2C_RTC_SECOND_ALARM` |
| 31 | `I2C_CONF_WEEKDAY_ALARM1` | 66 | `I2C_RTC_MINUTE_ALARM` |
| 32 | `I2C_CONF_SECOND_ALARM2` | 67 | `I2C_RTC_HOUR_ALARM` |
| 33 | `I2C_CONF_MINUTE_ALARM2` | 68 | `I2C_RTC_DAY_ALARM` |
| 34 | `I2C_CONF_HOUR_ALARM2` | 69 | `I2C_RTC_WEEKDAY_ALARM` |
| 35 | `I2C_CONF_DAY_ALARM2` | 70 | `I2C_RTC_TIMER_VALUE` |
| | | 71 | `I2C_RTC_TIMER_MODE` |

## Integration rules for a calling project

1. Import from the root only: `from wittypi import ...`.
2. Always call `init()` first and check its boolean; then `is_connected`.
3. Reads are safe anytime (even with the daemon running, no lock needed).
4. Writes to alarm/schedule registers: stop the service, acquire
   `WittyPiLock`, write, release, restart the service.
5. Catch `WittyPiError` (covers all library failures); `ValueError` for
   invalid arguments.
6. Configure the `wittypi` logger yourself if you want logs; the library
   never configures logging.
7. System-clock and shutdown operations require root and raise `WittyPiError`
   otherwise.
8. Thread safety: one `WittyPi` instance is safe to share between threads;
   separate instances coordinate only through the file lock.
9. Tests: `python -m pytest tests/` from `Python/` (see README); optional
   read-only hardware tests with `WITTYPI_RUN_HARDWARE_TESTS=1`.
