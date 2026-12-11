# wittypi - Python library for Witty Pi 4

`wittypi` is a Python 3 library providing a `WittyPi` class to interface with
the Witty Pi 4 (and Witty Pi 4 Mini) board from a Raspberry Pi, with
functional coverage equivalent to the interactive `wittyPi.sh` tool. It runs
locally on the Raspberry Pi, on I2C bus 1, at address `0x08`.

All hardware semantics (register map, BCD encoding, alarm arming order,
LM75B proxy registers, retry policy) are faithful to the shell reference
scripts (`utilities.sh`, `wittyPi.sh`, `daemon.sh`, `runScript.sh`). Where
this library and the shell scripts ever diverge, the shell scripts prevail.

The library is an embeddable component, not a standalone application: it
never prints, never reads stdin, never terminates the hosting process, and
never configures logging. Notifications go through the standard `wittypi`
logger; logging configuration is left to the calling code. All errors are
raised as subclasses of `WittyPiError`.

## Architecture

Layered design (HAL, domain services, facade):

```mermaid
flowchart TB
    caller[Calling application] --> facade[wittypi.WittyPi facade]
    facade --> transport[I2CTransport abstraction]
    transport --> smbus[SMBus2Transport - smbus2]
    transport --> fake[FakeTransport - tests only]
    facade --> schedule[schedule.py - schedule.wpi planning]
    facade --> lock[lock.py - .wittypi.lock instance lock]
    facade --> service[service.py - systemd coordination]
    smbus --> bus[/dev/i2c-1 shared bus/]
```

```
wittypi/
    __init__.py       # public API
    constants.py      # register map, addresses, reason codes, limits
    exceptions.py     # WittyPiError hierarchy
    utils.py          # BCD and signed-byte conversions
    transport.py      # I2CTransport abstraction + SMBus2Transport
    lock.py           # instance lock compatible with the shell .wittypi.lock
    service.py        # optional systemd service coordination
    schedule.py       # schedule.wpi parsing and next-event computation
    wittypi.py        # WittyPi facade class
tests/                # unit tests, no hardware needed (FakeTransport)
requirements.txt
requirements-dev.txt
```

## Dependencies

- Python 3.13 (developed and tested on 3.13; any 3.10+ should work)
- `smbus2>=0.4.3` (runtime, Raspberry Pi only; imported lazily so the package
  can be imported and tested off-hardware)
- `pytest` for the test suite (see `requirements-dev.txt`)

```bash
pip install -r requirements.txt        # on the Raspberry Pi
pip install -r requirements-dev.txt    # for development / running tests
python -m pytest tests/                # 103 tests, no hardware required
```

### Hardware tests (optional, read-only)

`tests/test_hardware.py` runs the same API against the real board (no
transport injected, so the default `SMBus2Transport` opens `/dev/i2c-1`).
It is skipped unless explicitly enabled on the target:

```bash
WITTYPI_RUN_HARDWARE_TESTS=1 python -m pytest tests/test_hardware.py
```

It performs read-only checks only (detection, voltages, current,
temperature, RTC, `dump()`), so it is safe to run while the `wittypi` service
is active. Write operations (alarms, thresholds, schedules) are validated
manually, see [HARDWARE_TESTS.md](HARDWARE_TESTS.md).

## Usage

### Connect and read

```python
import logging
from wittypi import WittyPi

logging.basicConfig(level=logging.INFO)  # done by the calling code, not the library

with WittyPi() as wp:                     # bus 1, address 0x08 by default
    if wp.init():                         # detection via I2C_ID, no bus scan
        logging.getLogger("wittypi").info("Vin=%.2f V", wp.input_voltage)
        t = wp.temperature                # degrees Celsius, float
        rtc = wp.get_rtc_time()           # naive datetime
        reason = wp.startup_reason        # e.g. "ALARM1", "CLICK", ...
```

`init()` returns `False` (without raising) when the board is absent; any
other public method then raises `WittyPiNotConnectedError`. The constructor
performs no bus transaction, so you can build the object and attempt
`init()` at a controlled moment (e.g. in a reconnection loop).

### Write an alarm under the shared lock

Reads (voltages, temperature, reasons, configuration registers) are safe
without the lock. Any write to alarm or schedule registers must be done
under the `.wittypi.lock` instance lock with the daemon stopped, to avoid
mixed states with `runScript.sh` (the firmware re-evaluates alarms on every
register write):

```python
from wittypi import WittyPi, WittyPiLock, ServiceCoordinator

coordinator = ServiceCoordinator()
with WittyPi() as wp:
    wp.init()
    coordinator.stop()                    # systemctl stop wittypi, waits for lock release
    try:
        with WittyPiLock():               # same .wittypi.lock as daemon.sh
            wp.set_startup_time(15, 6, 30, 0)   # day, hour, minute, second
            wp.set_shutdown_time(15, 18, 0, 0)
    finally:
        coordinator.restart()             # restarts only if it was active
```

Lock path resolution order: explicit `WittyPiLock(path=...)`, then the
`WITTYPI_LOCK` environment variable (recommended for the calling code),
then `$WITTYPI_HOME/.wittypi.lock`, then `~/App/Witty_Pi/.wittypi.lock`
(home of the effective user, never a hard-coded `/home/pi`). Because the
daemon runs as root, the effective path must match the daemon install
directory (visible in `systemctl cat wittypi`) for the coordination to work;
set `WITTYPI_LOCK` accordingly.

### Apply a schedule

```python
from datetime import datetime
from wittypi import WittyPi, WittyPiLock, parse_schedule, apply_schedule

schedule = parse_schedule("schedule.wpi")
with WittyPi() as wp:
    wp.init()
    with WittyPiLock():
        events = apply_schedule(wp, schedule, datetime.now())
        # events.next_startup / events.next_shutdown: datetimes or None
```

`schedule.py` is a faithful port of the `runScript.sh` planning loop
(`#` comments, CRLF tolerated, `BEGIN`/`END` with `AAAA-MM-JJ HH:MM:SS`,
`ON`/`OFF D#H#M#S#` states, `WAIT` suffix ignored for planning). The
"revise" variant of `runScript.sh` (replanning an interrupted schedule,
`schedule_script_interrupted`) is intentionally out of scope: users who
need it should run `runScript.sh` itself.

### Share the bus with other devices

The I2C bus 1 is shared: the library takes no global bus lock and never
runs `i2cdetect`. You can inject an already-open `smbus2.SMBus` (reused
as-is, never closed by the library):

```python
import smbus2
from wittypi import WittyPi
from wittypi.transport import SMBus2Transport

bus = smbus2.SMBus(1)                     # opened and owned by the caller
transport = SMBus2Transport(bus, address=0x08)
wp = WittyPi(transport=transport)         # owns_transport=False by default
wp.init()
# ... wp.close() does not close the caller's bus ...
bus.close()
```

### Dump the full board state

`dump()` reads all registers 0-71 strictly read-only (no write is ever
emitted, so it is usable without the lock and while the service runs):

```python
state = wp.dump()          # {register_name: value, ..., "dump_errors": {...}}
decoded = wp.dump_decoded()  # high-level interpreted values
```

A register that fails to read gets `None` and is listed under
`dump_errors`. Typical use: diagnostics, periodic state logging by the
calling code, feeding a datalogger. It costs 72 byte reads, so pace it
reasonably on a shared bus.

### Time synchronization

- `wp.set_rtc_from_system()`: write system time to the RTC (registers 58-64, BCD).
- `wp.set_system_from_rtc()`: apply RTC time to the system (requires root;
  runs `timedatectl set-ntp 0` then `date -s`).
- `wp.sync_with_network_time()`: fetch the date from the `Date` header of an
  HTTPS HEAD request (never plain HTTP), apply to system then RTC (requires root).

### Shutdown

`wp.request_shutdown()` clears the alarm flags and runs `shutdown -h now`
(requires root). GPIO handling (SYS_UP pulse on GPIO-17, HALT pin) is out
of scope for the library and stays with `daemon.sh`.

## Thread safety

Each `WittyPi` instance guards its multi-register sequences (RTC read,
alarm writes, LM75B threshold writes, `dump`) with an instance
`threading.Lock`, so one instance is safe to share between threads of the
same process. Two distinct instances in the same process do not coordinate
through that lock; multi-instance coordination is the role of the
`.wittypi.lock` file lock, which is not reentrant (a double acquisition in
the same process raises `WittyPiLockError` instead of blocking).

## Non-goals

- No GPIO operations (SYS_UP pulse, HALT pin configuration, event waiting
  stay with `daemon.sh`).
- No daemon replacement: the library coexists with the `wittypi` service.
- No user interface: this is an API; an interactive menu is a possible
  later deliverable.
- Witty Pi series 4 only: firmware ID 55 is the L3V7 (recovery register is
  boolean there), 0x26 was observed on Witty Pi 4 hardware; any other ID is
  handled in a documented degraded mode (no L3V7 behavior).

See [HARDWARE_TESTS.md](HARDWARE_TESTS.md) for the points that must be
validated on real hardware.
