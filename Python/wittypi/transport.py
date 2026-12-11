# @file transport.py
# @brief I2C transport abstraction and smbus2 implementation.
# @author Jerome Briot
# @date 11/12/2026
"""I2C transport layer of the wittypi library.

:class:`I2CTransport` is the abstract base every transport derives from. It
implements the retry policy and the read-back verification of
``utilities.sh`` (``i2c_read``/``i2c_write``/``i2c_write_word``) on top of
four raw primitives, so the policy is shared by every implementation and is
fully testable with an in-memory fake.

:class:`SMBus2Transport` encapsulates ``smbus2`` (imported lazily, so the
package can be imported and tested on machines without the smbus2 module or
without I2C hardware). Word transactions use smbus2 word accessors, whose
little-endian byte order matches ``i2cget -y 1 0x08 <reg> w``.

The bus is shared with other devices and other processes: no global bus
lock is taken, no exclusive mode is used, and no scan tool (i2cdetect) is
ever invoked.
"""

import abc
import logging
import time
from typing import Optional, Union

from .constants import DEFAULT_I2C_ADDRESS, DEFAULT_RETRY_DELAY, MAX_ATTEMPTS
from .exceptions import WittyPiCommunicationError

logger = logging.getLogger("wittypi")


class I2CTransport(abc.ABC):
    """Abstract I2C transport with utilities.sh retry semantics.

    Public methods perform up to ``max_attempts`` (4, like utilities.sh)
    attempts separated by ``retry_delay`` seconds, then raise
    :class:`WittyPiCommunicationError`. A failure is never silenced and
    ``None`` is never returned for a failed transaction [BUG-CRIT-02].
    """

    def __init__(self, retry_delay: float = DEFAULT_RETRY_DELAY,
                 max_attempts: int = MAX_ATTEMPTS) -> None:
        self.retry_delay = retry_delay
        self.max_attempts = max_attempts

    def read_byte(self, register: int) -> int:
        """Read one byte from a register, with bounded retry.

        :param register: register number.
        :return: byte value (0-255).
        :raises WittyPiCommunicationError: after the last attempt failed.
        """
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return self._read_byte_raw(register)
            except Exception as exc:  # transient NACK/busy on a shared bus
                last_error = exc
                logger.debug("I2C read 0x%02x failed (attempt %d/%d): %s",
                             register, attempt, self.max_attempts, exc)
                if attempt < self.max_attempts:
                    time.sleep(self.retry_delay)
        raise WittyPiCommunicationError(
            "I2C read of register 0x%02x failed after %d attempts: %s"
            % (register, self.max_attempts, last_error))

    def read_word(self, register: int) -> int:
        """Read a 16-bit word from a register (little-endian, like i2cget w).

        :param register: register number.
        :return: word value (0-65535).
        :raises WittyPiCommunicationError: after the last attempt failed.
        """
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return self._read_word_raw(register)
            except Exception as exc:
                last_error = exc
                logger.debug("I2C word read 0x%02x failed (attempt %d/%d): %s",
                             register, attempt, self.max_attempts, exc)
                if attempt < self.max_attempts:
                    time.sleep(self.retry_delay)
        raise WittyPiCommunicationError(
            "I2C word read of register 0x%02x failed after %d attempts: %s"
            % (register, self.max_attempts, last_error))

    def write_byte(self, register: int, value: int) -> None:
        """Write one byte, verified by read-back (semantics of i2c_write).

        :param register: register number.
        :param value: byte to write (0-255).
        :raises WittyPiCommunicationError: if the read-back mismatch persists
            after all attempts.
        """
        if not 0 <= value <= 255:
            raise ValueError("value %r does not fit in a byte" % value)
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                self._write_byte_raw(register, value)
                readback = self._read_byte_raw(register)
                if readback == value:
                    return
                last_error = WittyPiCommunicationError(
                    "read-back mismatch: wrote 0x%02x, read 0x%02x"
                    % (value, readback))
            except Exception as exc:
                last_error = exc
            logger.debug("I2C write 0x%02x <- 0x%02x failed (attempt %d/%d): %s",
                         register, value, attempt, self.max_attempts, last_error)
            if attempt < self.max_attempts:
                time.sleep(self.retry_delay)
        raise WittyPiCommunicationError(
            "I2C write of register 0x%02x failed after %d attempts: %s"
            % (register, self.max_attempts, last_error))

    def write_word(self, register: int, value: int) -> None:
        """Write a 16-bit word, verified by word read-back [BUG-MAJ-07].

        :param register: register number.
        :param value: word to write (0-65535).
        :raises WittyPiCommunicationError: if the read-back mismatch persists
            after all attempts.
        """
        if not 0 <= value <= 65535:
            raise ValueError("value %r does not fit in a word" % value)
        last_error: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                self._write_word_raw(register, value)
                readback = self._read_word_raw(register)
                if readback == value:
                    return
                last_error = WittyPiCommunicationError(
                    "read-back mismatch: wrote 0x%04x, read 0x%04x"
                    % (value, readback))
            except Exception as exc:
                last_error = exc
            logger.debug("I2C word write 0x%02x <- 0x%04x failed (attempt %d/%d): %s",
                         register, value, attempt, self.max_attempts, last_error)
            if attempt < self.max_attempts:
                time.sleep(self.retry_delay)
        raise WittyPiCommunicationError(
            "I2C word write of register 0x%02x failed after %d attempts: %s"
            % (register, self.max_attempts, last_error))

    @abc.abstractmethod
    def _read_byte_raw(self, register: int) -> int:
        """Single byte read attempt; raise on failure."""

    @abc.abstractmethod
    def _read_word_raw(self, register: int) -> int:
        """Single word read attempt; raise on failure."""

    @abc.abstractmethod
    def _write_byte_raw(self, register: int, value: int) -> None:
        """Single byte write attempt; raise on failure."""

    @abc.abstractmethod
    def _write_word_raw(self, register: int, value: int) -> None:
        """Single word write attempt; raise on failure."""

    @abc.abstractmethod
    def close(self) -> None:
        """Release the underlying bus handle (idempotent)."""


class SMBus2Transport(I2CTransport):
    """I2C transport backed by smbus2.

    The constructor accepts either a bus number (the transport then opens
    and owns an ``smbus2.SMBus``) or an already-open ``smbus2.SMBus``
    instance supplied by the calling code on a shared bus. An injected
    instance is reused as-is and is never closed by this transport.
    """

    def __init__(self, bus: Union[int, "smbus2.SMBus"] = 1,
                 address: int = DEFAULT_I2C_ADDRESS,
                 retry_delay: float = DEFAULT_RETRY_DELAY,
                 max_attempts: int = MAX_ATTEMPTS) -> None:
        super().__init__(retry_delay=retry_delay, max_attempts=max_attempts)
        self.address = address
        self._owns_bus = isinstance(bus, int)
        if self._owns_bus:
            import smbus2  # lazy import: not needed for tests/off-hardware use
            self._bus = smbus2.SMBus(bus)
        else:
            self._bus = bus
        self._closed = False

    def _check_open(self) -> None:
        if self._closed:
            raise WittyPiCommunicationError("transport is closed")

    def _read_byte_raw(self, register: int) -> int:
        self._check_open()
        return self._bus.read_byte_data(self.address, register)

    def _read_word_raw(self, register: int) -> int:
        self._check_open()
        return self._bus.read_word_data(self.address, register)

    def _write_byte_raw(self, register: int, value: int) -> None:
        self._check_open()
        self._bus.write_byte_data(self.address, register, value)

    def _write_word_raw(self, register: int, value: int) -> None:
        self._check_open()
        self._bus.write_word_data(self.address, register, value)

    def close(self) -> None:
        """Close the bus only when this transport opened it itself."""
        if not self._closed:
            self._closed = True
            if self._owns_bus:
                self._bus.close()
