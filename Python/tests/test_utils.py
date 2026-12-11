# @file test_utils.py
# @brief Tests of the BCD and signed-byte conversion helpers.
# @author Jerome Briot
# @date 11/12/2026

import pytest

from wittypi.utils import bcd_to_dec, decode_signed_byte, dec_to_bcd, encode_signed_byte


@pytest.mark.parametrize("bcd,dec", [(0x00, 0), (0x09, 9), (0x10, 10), (0x59, 59),
                                     (0x99, 99), (0x30, 30), (0x26, 26)])
def test_bcd_to_dec(bcd, dec):
    assert bcd_to_dec(bcd) == dec


@pytest.mark.parametrize("dec,bcd", [(0, 0x00), (9, 0x09), (10, 0x10), (59, 0x59),
                                     (99, 0x99), (26, 0x26)])
def test_dec_to_bcd(dec, bcd):
    assert dec_to_bcd(dec) == bcd


def test_bcd_round_trip():
    for value in range(100):
        assert bcd_to_dec(dec_to_bcd(value)) == value


def test_dec_to_bcd_out_of_range():
    with pytest.raises(ValueError):
        dec_to_bcd(100)
    with pytest.raises(ValueError):
        dec_to_bcd(-1)


def test_encode_signed_byte_negative():
    # set_over_temperature_action stores negatives as +256
    assert encode_signed_byte(-5, 256) == 251
    assert encode_signed_byte(-128, 256) == 128
    # set_vin_adjustment stores negatives as +255
    assert encode_signed_byte(-50, 255) == 205


def test_encode_signed_byte_positive():
    assert encode_signed_byte(0, 256) == 0
    assert encode_signed_byte(80, 256) == 80


def test_encode_signed_byte_out_of_range():
    with pytest.raises(ValueError):
        encode_signed_byte(300, 256)   # does not fit in a byte
    with pytest.raises(ValueError):
        encode_signed_byte(-300, 256)  # wraps below zero


def test_signed_byte_round_trip():
    for value in range(-128, 128):
        assert decode_signed_byte(encode_signed_byte(value, 256), 256) == value
    for value in range(-127, 128):
        assert decode_signed_byte(encode_signed_byte(value, 255), 255) == value
