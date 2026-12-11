# @file utils.py
# @brief Small conversion helpers (BCD, signed byte encoding).
# @author Jerome Briot
# @date 11/12/2026
"""Pure conversion helpers shared by the wittypi modules.

The formulas mirror ``bcd2dec``/``dec2bcd`` of ``utilities.sh`` and the
two's-complement byte encodings used for temperature points and adjustments.
"""


def bcd_to_dec(value: int) -> int:
    """Convert a BCD-encoded byte to its decimal value (bcd2dec).

    :param value: BCD byte (0x00-0x99).
    :return: decimal value.
    """
    return (value // 16) * 10 + (value & 0x0F)


def dec_to_bcd(value: int) -> int:
    """Convert a decimal value (0-99) to a BCD-encoded byte (dec2bcd).

    :param value: decimal value, must be in 0-99.
    :return: BCD byte.
    :raises ValueError: if value is outside 0-99.
    """
    if not 0 <= value <= 99:
        raise ValueError("value %r out of BCD range 0-99" % value)
    return (value // 10) * 16 + (value % 10)


def encode_signed_byte(value: int, modulo: int) -> int:
    """Encode a signed integer as an unsigned byte (two's complement style).

    Negative values are stored as ``modulo + value`` (e.g. -5 with
    modulo 256 is stored as 251), exactly like ``set_over_temperature_action``
    (negative + 256) and ``set_vin_adjustment`` (negative + 255) do.

    :param value: signed integer to encode.
    :param modulo: wrap-around base (256 for temperature points, 255 for
        centihundred adjustments).
    :return: unsigned byte in 0-255.
    :raises ValueError: if the encoded byte does not fit in 0-255.
    """
    encoded = value + modulo if value < 0 else value
    if not 0 <= encoded <= 255:
        raise ValueError("value %r does not fit in a byte" % value)
    return encoded


def decode_signed_byte(value: int, modulo: int) -> int:
    """Decode an unsigned byte back to a signed integer.

    Inverse of :func:`encode_signed_byte`.

    :param value: unsigned byte (0-255).
    :param modulo: wrap-around base used at encoding time.
    :return: signed integer.
    """
    return value - modulo if value > 127 else value
