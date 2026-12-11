# @file test_hardware.py
# @brief Optional read-only tests against a real Witty Pi board on I2C bus 1.
# @author Jerome Briot
# @date 11/12/2026
"""Hardware tests (strictly read-only).

These tests run against the real board only when the environment variable
WITTYPI_RUN_HARDWARE_TESTS=1 is set, typically on the target Raspberry Pi:

    WITTYPI_RUN_HARDWARE_TESTS=1 python -m pytest tests/test_hardware.py

Without the variable, every test in this module is skipped, so the default
suite stays hardware-free (FakeTransport only).

Only read operations are exercised (detection, voltages, current, temperature,
RTC, dump): no register write is ever emitted, so these tests are safe to run
while the wittypi daemon service is active, per the scoping rule that reads do
not require the instance lock. Write operations (alarm arming, thresholds,
schedules) are deliberately not automated here: they must be performed under
.wittypi.lock with the service stopped and are validated manually
(see HARDWARE_TESTS.md).
"""

import os
from datetime import datetime

import pytest

from wittypi import WittyPi

RUN_HARDWARE = os.environ.get("WITTYPI_RUN_HARDWARE_TESTS") == "1"
requires_hardware = pytest.mark.skipif(
    not RUN_HARDWARE,
    reason="set WITTYPI_RUN_HARDWARE_TESTS=1 on the target Raspberry Pi to run hardware tests",
)


@pytest.fixture
def board():
    with WittyPi() as wp:  # real bus 1, address 0x08, via SMBus2Transport
        assert wp.init() is True, "Witty Pi board not detected on /dev/i2c-1"
        yield wp


@requires_hardware
def test_board_detected(board):
    assert board.is_connected
    assert board.firmware_id in (0x26, 55)  # observed IDs: Witty Pi 4, L3V7


@requires_hardware
def test_voltages_and_current_plausible(board):
    assert 0.0 <= board.input_voltage <= 30.0
    assert 0.0 <= board.output_voltage <= 30.0
    assert 0.0 <= board.output_current <= 10.0


@requires_hardware
def test_temperature_plausible(board):
    assert -40.0 <= board.temperature <= 125.0


@requires_hardware
def test_rtc_time(board):
    rtc = board.get_rtc_time()
    assert isinstance(rtc, datetime)
    if not board.rtc_has_bad_time:
        assert abs((rtc - datetime.now()).total_seconds()) < 86400


@requires_hardware
def test_dump_read_only(board):
    state = board.dump()
    assert len([key for key in state if key != "dump_errors"]) == 72
    assert state["I2C_ID"] == board.firmware_id
