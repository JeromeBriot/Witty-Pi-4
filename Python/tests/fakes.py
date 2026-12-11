# @file fakes.py
# @brief In-memory fake I2C transport used by the unit tests.
# @author Jerome Briot
# @date 11/12/2026
"""FakeTransport: a simulated register map with a write journal.

No hardware and no smbus2 needed. Raw operations can be programmed to fail
(``failing`` for permanent failure, ``fail_times`` for a given number of
transient failures) and read-back tampering can be enabled to exercise the
write verification paths.
"""

from typing import Dict, Optional, Set

from wittypi.transport import I2CTransport


class FakeTransport(I2CTransport):
    """Simulated MCU register map.

    :ivar registers: byte registers, keyed by register number.
    :ivar words: 16-bit registers (as returned by little-endian word reads).
    :ivar writes: journal of (register, value) byte/word writes, in order.
    :ivar reads: journal of register numbers passed to raw reads.
    :ivar failing: registers whose raw operations always raise OSError.
    :ivar fail_times: register -> number of transient failures remaining.
    :ivar tamper_reads: when True, raw reads return a corrupted value so
        write read-back verification fails.
    """

    def __init__(self, registers: Optional[Dict[int, int]] = None,
                 words: Optional[Dict[int, int]] = None,
                 retry_delay: float = 0.0) -> None:
        super().__init__(retry_delay=retry_delay)
        self.registers: Dict[int, int] = dict(registers or {})
        self.words: Dict[int, int] = dict(words or {})
        self.writes = []
        self.reads = []
        self.failing: Set[int] = set()
        self.fail_times: Dict[int, int] = {}
        self.tamper_reads = False
        self.closed = False

    def _maybe_fail(self, register: int) -> None:
        if register in self.failing:
            raise OSError("simulated I2C error on register 0x%02x" % register)
        remaining = self.fail_times.get(register, 0)
        if remaining > 0:
            self.fail_times[register] = remaining - 1
            raise OSError("simulated transient I2C error on register 0x%02x" % register)

    def _read_byte_raw(self, register: int) -> int:
        self.reads.append(register)
        self._maybe_fail(register)
        value = self.registers.get(register, 0)
        if self.tamper_reads:
            value = (value + 1) & 0xFF
        return value

    def _read_word_raw(self, register: int) -> int:
        self.reads.append(register)
        self._maybe_fail(register)
        value = self.words.get(register, 0)
        if self.tamper_reads:
            value = (value + 1) & 0xFFFF
        return value

    def _write_byte_raw(self, register: int, value: int) -> None:
        self.writes.append((register, value))
        self._maybe_fail(register)
        self.registers[register] = value

    def _write_word_raw(self, register: int, value: int) -> None:
        self.writes.append((register, value))
        self._maybe_fail(register)
        self.words[register] = value

    def close(self) -> None:
        self.closed = True

    @classmethod
    def connected_board(cls) -> "FakeTransport":
        """A fake board that answers detection: firmware ID 0x26, revision 6."""
        from wittypi.constants import Register

        return cls(registers={
            Register.I2C_ID: 0x26,
            Register.I2C_FW_REVISION: 0x06,
            Register.I2C_VOLTAGE_IN_I: 5,
            Register.I2C_VOLTAGE_IN_D: 12,
            Register.I2C_VOLTAGE_OUT_I: 5,
            Register.I2C_VOLTAGE_OUT_D: 0,
            Register.I2C_CURRENT_OUT_I: 0,
            Register.I2C_CURRENT_OUT_D: 42,
            Register.I2C_POWER_MODE: 1,
            Register.I2C_LV_SHUTDOWN: 0,
            Register.I2C_ACTION_REASON: 0x03,
            # RTC: 2026-12-15 12:25:30 (BCD)
            Register.I2C_RTC_SECONDS: 0x30,
            Register.I2C_RTC_MINUTES: 0x25,
            Register.I2C_RTC_HOURS: 0x12,
            Register.I2C_RTC_DAYS: 0x15,
            Register.I2C_RTC_WEEKDAYS: 0x02,
            Register.I2C_RTC_MONTHS: 0x12,
            Register.I2C_RTC_YEARS: 0x26,
        }, words={
            # LM75B temperature word (little-endian read of 0x1900): 25.0 C
            Register.I2C_LM75B_TEMPERATURE: 0x0019,
        })
