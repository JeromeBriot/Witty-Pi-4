# @file test_transport.py
# @brief Tests of the I2C transport retry and verification policy.
# @author Jerome Briot
# @date 11/12/2026

import pytest

from wittypi.constants import MAX_ATTEMPTS, Register
from wittypi.exceptions import WittyPiCommunicationError
from fakes import FakeTransport


def test_read_byte_success():
    fake = FakeTransport({Register.I2C_ID: 0x26})
    assert fake.read_byte(Register.I2C_ID) == 0x26


def test_read_byte_retries_then_succeeds():
    fake = FakeTransport({Register.I2C_ID: 0x26})
    fake.fail_times[Register.I2C_ID] = 2
    assert fake.read_byte(Register.I2C_ID) == 0x26


def test_read_byte_failure_raises_after_max_attempts():
    fake = FakeTransport()
    fake.failing.add(Register.I2C_ID)
    with pytest.raises(WittyPiCommunicationError):
        fake.read_byte(Register.I2C_ID)
    # exactly MAX_ATTEMPTS raw attempts, never a silent None [BUG-CRIT-02]
    assert fake.reads.count(Register.I2C_ID) == MAX_ATTEMPTS


def test_read_word_retries():
    fake = FakeTransport(words={Register.I2C_LM75B_TEMPERATURE: 0x0019})
    fake.fail_times[Register.I2C_LM75B_TEMPERATURE] = MAX_ATTEMPTS - 1
    assert fake.read_word(Register.I2C_LM75B_TEMPERATURE) == 0x0019


def test_read_word_failure_raises():
    fake = FakeTransport()
    fake.failing.add(Register.I2C_LM75B_TEMPERATURE)
    with pytest.raises(WittyPiCommunicationError):
        fake.read_word(Register.I2C_LM75B_TEMPERATURE)


def test_write_byte_verified_by_readback():
    fake = FakeTransport()
    fake.write_byte(Register.I2C_CONF_DEFAULT_ON, 1)
    assert fake.registers[Register.I2C_CONF_DEFAULT_ON] == 1
    # the write journal shows the write, and a read-back happened
    assert (Register.I2C_CONF_DEFAULT_ON, 1) in fake.writes
    assert fake.reads.count(Register.I2C_CONF_DEFAULT_ON) == 1


def test_write_byte_readback_mismatch_raises():
    fake = FakeTransport()
    fake.tamper_reads = True  # read-back never matches
    with pytest.raises(WittyPiCommunicationError):
        fake.write_byte(Register.I2C_CONF_DEFAULT_ON, 1)


def test_write_word_verified_by_readback():
    fake = FakeTransport()
    fake.write_word(Register.I2C_LM75B_TOS, 0x0050)  # [BUG-MAJ-07]
    assert fake.words[Register.I2C_LM75B_TOS] == 0x0050


def test_write_word_readback_mismatch_raises():
    fake = FakeTransport()
    fake.tamper_reads = True
    with pytest.raises(WittyPiCommunicationError):
        fake.write_word(Register.I2C_LM75B_TOS, 0x0050)


def test_write_byte_value_range():
    fake = FakeTransport()
    with pytest.raises(ValueError):
        fake.write_byte(Register.I2C_ID, 256)
    with pytest.raises(ValueError):
        fake.write_byte(Register.I2C_ID, -1)


def test_write_word_value_range():
    fake = FakeTransport()
    with pytest.raises(ValueError):
        fake.write_word(Register.I2C_LM75B_TOS, 65536)


def test_close_is_idempotent():
    fake = FakeTransport()
    fake.close()
    fake.close()
    assert fake.closed
