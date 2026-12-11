# @file test_wittypi.py
# @brief Tests of the WittyPi facade on a FakeTransport (no hardware).
# @author Jerome Briot
# @date 11/12/2026

from datetime import datetime
from pathlib import Path

import pytest

from wittypi import Register, WittyPi, WittyPiError, WittyPiNotConnectedError
from fakes import FakeTransport


def make_wp(**kwargs) -> WittyPi:
    return WittyPi(transport=FakeTransport.connected_board(), **kwargs)


def test_constructor_emits_no_bus_transaction():
    fake = FakeTransport.connected_board()
    WittyPi(transport=fake)
    assert fake.reads == []
    assert fake.writes == []


def test_init_detects_board():
    wp = make_wp()
    assert wp.init() is True
    assert wp.is_connected
    assert wp.firmware_id == 0x26
    assert wp.firmware_revision == 0x06


def test_init_without_board_returns_false_without_exception():
    fake = FakeTransport()
    fake.failing.add(Register.I2C_ID)
    wp = WittyPi(transport=fake)
    assert wp.init() is False
    assert not wp.is_connected
    with pytest.raises(WittyPiNotConnectedError):
        _ = wp.input_voltage
    with pytest.raises(WittyPiNotConnectedError):
        wp.get_startup_time()


def test_voltages_and_current():
    wp = make_wp()
    wp.init()
    assert wp.input_voltage == pytest.approx(5.12)
    assert wp.output_voltage == pytest.approx(5.0)
    assert wp.output_current == pytest.approx(0.42)


def test_power_mode_and_lv_flag():
    wp = make_wp()
    wp.init()
    assert wp.power_mode == 1
    assert wp.low_voltage_shutdown_occurred is False


@pytest.mark.parametrize("word,expected", [
    (0x0019, 25.0),    # 0x1900 >> 5 = 200 -> 25.0 C
    (0x00F6, -10.0),   # 0xF600 >> 5 = 0x7B0 -> -80 -> -10.0 C
    (0x0000, 0.0),
    (0xE07F, 127.875),  # 0x7FE0 >> 5 = 0x3FF -> 1023 -> 127.875 C (max)
    (0x0080, -128.0),  # 0x8000 >> 5 = 0x400 -> -1024 -> -128.0 C (min)
])
def test_temperature_conversion(word, expected):
    fake = FakeTransport.connected_board()
    fake.words[Register.I2C_LM75B_TEMPERATURE] = word
    wp = WittyPi(transport=fake)
    wp.init()
    assert wp.temperature == pytest.approx(expected)


def test_reason_decoding():
    wp = make_wp()
    wp.init()
    assert wp.startup_reason == "CLICK"
    assert wp.shutdown_reason == "CLICK"
    wp._transport.registers[Register.I2C_ACTION_REASON] = 0x0C
    assert wp.startup_reason == "GUARANTEED_WAKE"
    wp._transport.registers[Register.I2C_ACTION_REASON] = 0x7F
    assert wp.startup_reason == "UNKNOWN_0x7F"


def test_alarm_write_order_day_last():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    wp.set_startup_time(15, 12, 25, 30)
    # second, minute, hour, then day last [BUG-MAJ-01]
    assert fake.writes == [
        (Register.I2C_CONF_SECOND_ALARM1, 0x30),
        (Register.I2C_CONF_MINUTE_ALARM1, 0x25),
        (Register.I2C_CONF_HOUR_ALARM1, 0x12),
        (Register.I2C_CONF_DAY_ALARM1, 0x15),
    ]


def test_alarm_round_trip():
    wp = make_wp()
    wp.init()
    wp.set_startup_time(15, 12, 25, 30)
    assert wp.get_startup_time() == (15, 12, 25, 30)
    wp.set_shutdown_time(20, 23, 59, 1)
    assert wp.get_shutdown_time() == (20, 23, 59, 1)


def test_alarm_clear():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    wp.clear_startup_time()
    assert fake.writes == [(27, 0), (28, 0), (29, 0), (30, 0)]
    assert wp.get_startup_time() == (0, 0, 0, 0)


@pytest.mark.parametrize("day,hour,minute,second", [
    (0, 12, 25, 30), (32, 12, 25, 30), (15, 24, 25, 30),
    (15, 12, 60, 30), (15, 12, 25, 60),
])
def test_alarm_validation(day, hour, minute, second):
    wp = make_wp()
    wp.init()
    with pytest.raises(ValueError):
        wp.set_startup_time(day, hour, minute, second)
    with pytest.raises(ValueError):
        wp.set_shutdown_time(day, hour, minute, second)


def test_alarm_flags():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_CONF_FLAG_ALARM1] = 1
    fake.registers[Register.I2C_CONF_FLAG_ALARM2] = 0
    fake.registers[Register.I2C_RTC_CTRL2] = 0x40
    wp = WittyPi(transport=fake)
    wp.init()
    assert wp.get_alarm_flags() == {"alarm1": True, "alarm2": False, "rtc_af": True}


def test_clear_alarm_flags():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_RTC_CTRL2] = 0xFF
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    wp.clear_alarm_flags()
    # AF bit cleared first (0xFF & 0xBF = 0xBF), then both flags
    assert fake.writes == [
        (Register.I2C_RTC_CTRL2, 0xBF),
        (Register.I2C_CONF_FLAG_ALARM1, 0),
        (Register.I2C_CONF_FLAG_ALARM2, 0),
    ]


def test_low_voltage_threshold():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    wp.set_low_voltage_threshold(4.5)
    assert fake.registers[Register.I2C_CONF_LOW_VOLTAGE] == 45
    assert wp.get_low_voltage_threshold() == pytest.approx(4.5)
    wp.clear_low_voltage_threshold()
    assert fake.registers[Register.I2C_CONF_LOW_VOLTAGE] == 0xFF
    assert wp.get_low_voltage_threshold() is None


def test_low_voltage_threshold_range_normal_firmware():
    wp = make_wp()  # firmware ID 0x26, not L3V7
    wp.init()
    wp.set_low_voltage_threshold(2.0)
    wp.set_low_voltage_threshold(25.0)
    with pytest.raises(ValueError):
        wp.set_low_voltage_threshold(1.9)
    with pytest.raises(ValueError):
        wp.set_low_voltage_threshold(25.1)


def test_low_voltage_threshold_range_l3v7():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_ID] = 55  # L3V7
    wp = WittyPi(transport=fake)
    wp.init()
    wp.set_low_voltage_threshold(3.0)
    wp.set_low_voltage_threshold(4.2)
    with pytest.raises(ValueError):
        wp.set_low_voltage_threshold(2.9)
    with pytest.raises(ValueError):
        wp.set_low_voltage_threshold(4.3)


def test_recovery_voltage_threshold_normal():
    wp = make_wp()
    wp.init()
    wp.set_recovery_voltage_threshold(4.0)
    assert wp.get_recovery_voltage_threshold() == pytest.approx(4.0)
    wp.clear_recovery_voltage_threshold()
    assert wp.get_recovery_voltage_threshold() is None


def test_recovery_voltage_threshold_l3v7_is_boolean():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_ID] = 55
    wp = WittyPi(transport=fake)
    wp.init()
    wp.set_recovery_voltage_threshold(True)
    assert fake.registers[Register.I2C_CONF_RECOVERY_VOLTAGE] == 1
    assert wp.get_recovery_voltage_threshold() is True
    wp.set_recovery_voltage_threshold(False)
    assert wp.get_recovery_voltage_threshold() is False
    with pytest.raises(ValueError):
        wp.set_recovery_voltage_threshold(5.0)


def test_temperature_actions_signed_encoding():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    wp.set_over_temperature_action(1, -5)
    # negative point stored as +256 in LM75B TOS proxy and config register
    assert fake.registers[Register.I2C_CONF_OVER_TEMP_ACTION] == 1
    assert fake.registers[Register.I2C_LM75B_TOS] == 251
    assert fake.registers[Register.I2C_CONF_OVER_TEMP_POINT] == 251
    assert wp.get_over_temperature_point() == -5
    wp.set_below_temperature_action(2, 80)
    assert fake.registers[Register.I2C_LM75B_THYST] == 80
    assert wp.get_below_temperature_point() == 80
    wp.clear_over_temperature_action()
    assert fake.registers[Register.I2C_CONF_OVER_TEMP_ACTION] == 0


@pytest.mark.parametrize("action,point", [(3, 20), (-1, 20), (1, 81), (1, -31), (1, 20.5)])
def test_temperature_action_validation(action, point):
    wp = make_wp()
    wp.init()
    with pytest.raises(ValueError):
        wp.set_over_temperature_action(action, point)
    with pytest.raises(ValueError):
        wp.set_below_temperature_action(action, point)


def test_other_settings():
    wp = make_wp()
    wp.init()
    wp.default_on = True
    assert wp.default_on is True
    wp.power_cut_delay = 25.0  # firmware ID 0x26 >= 38 allows 25.0 s
    assert wp.power_cut_delay == pytest.approx(25.0)
    wp.pulse_interval = 20
    assert wp.pulse_interval == 20
    wp.white_led_duration = 254
    assert wp.white_led_duration == 254
    wp.dummy_load_duration = 100
    assert wp.dummy_load_duration == 100
    wp.default_on_delay = 10  # firmware revision 6 >= 2
    assert wp.default_on_delay == 10


def test_power_cut_delay_bound_depends_on_firmware():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_ID] = 0x25  # 37 < 38: max 8.0 s
    wp = WittyPi(transport=fake)
    wp.init()
    wp.power_cut_delay = 8.0
    with pytest.raises(ValueError):
        wp.power_cut_delay = 8.1


def test_settings_validation():
    wp = make_wp()
    wp.init()
    with pytest.raises(ValueError):
        wp.pulse_interval = 0
    with pytest.raises(ValueError):
        wp.pulse_interval = 21
    with pytest.raises(ValueError):
        wp.white_led_duration = 255
    with pytest.raises(ValueError):
        wp.dummy_load_duration = -1
    with pytest.raises(ValueError):
        wp.default_on_delay = 11
    with pytest.raises(ValueError):
        wp.default_on = 2


def test_adjustments_signed_encoding():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    wp.vin_adjustment = -0.50
    assert fake.registers[Register.I2C_CONF_ADJ_VIN] == 205  # 255 - 50
    assert wp.vin_adjustment == pytest.approx(-0.50)
    wp.vout_adjustment = 1.27
    assert fake.registers[Register.I2C_CONF_ADJ_VOUT] == 127
    assert wp.vout_adjustment == pytest.approx(1.27)
    wp.iout_adjustment = 0.25
    assert wp.iout_adjustment == pytest.approx(0.25)
    with pytest.raises(ValueError):
        wp.vin_adjustment = 1.28
    with pytest.raises(ValueError):
        wp.iout_adjustment = -1.27 - 0.01


def test_default_on_delay_requires_fw_revision_2():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_FW_REVISION] = 1
    wp = WittyPi(transport=fake)
    wp.init()
    with pytest.raises(WittyPiError):
        _ = wp.default_on_delay
    with pytest.raises(WittyPiError):
        wp.default_on_delay = 5


def test_rtc_time():
    wp = make_wp()
    wp.init()
    assert wp.get_rtc_time() == datetime(2026, 12, 15, 12, 25, 30)
    assert wp.rtc_has_bad_time is False


def test_rtc_bad_time():
    fake = FakeTransport.connected_board()
    fake.registers[Register.I2C_RTC_YEARS] = 0
    wp = WittyPi(transport=fake)
    wp.init()
    assert wp.rtc_has_bad_time is True


def test_set_rtc_from_system_writes_bcd_registers_58_to_64():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    wp.set_rtc_from_system()
    written_regs = [reg for reg, _ in fake.writes]
    assert written_regs == list(range(58, 65))
    # re-reading gives approximately the current time
    rtc = wp.get_rtc_time()
    delta = abs((rtc - datetime.now()).total_seconds())
    assert delta < 5


def test_dump_reads_all_registers_without_writing():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    result = wp.dump()
    assert fake.writes == []  # strictly read-only
    for register in range(0, 72):
        name = Register(register).name if register in set(Register) else "REGISTER_%d" % register
        assert name in result
    assert result["I2C_ID"] == 0x26
    assert result["dump_errors"] == {}


def test_dump_tolerates_failing_register():
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.failing.add(Register.I2C_POWER_MODE)
    result = wp.dump()
    assert result["I2C_POWER_MODE"] is None
    assert "I2C_POWER_MODE" in result["dump_errors"]
    assert result["I2C_ID"] == 0x26  # other registers still read


def test_dump_decoded():
    wp = make_wp()
    wp.init()
    decoded = wp.dump_decoded()
    assert decoded["input_voltage"] == pytest.approx(5.12)
    assert decoded["temperature"] == pytest.approx(25.0)
    assert decoded["rtc_time"] == datetime(2026, 12, 15, 12, 25, 30)
    assert decoded["firmware_id"] == 0x26


def test_context_manager_closes_owned_transport():
    fake = FakeTransport.connected_board()
    with WittyPi(transport=fake, owns_transport=True) as wp:
        assert wp.init()
    assert fake.closed


def test_injected_transport_is_not_closed_by_default():
    fake = FakeTransport.connected_board()
    with WittyPi(transport=fake) as wp:
        assert wp.init()
    assert not fake.closed


def test_public_api_reexported_from_package_root():
    # the reference interface is the package root: from wittypi import ...
    import wittypi

    for name in wittypi.__all__:
        assert hasattr(wittypi, name), name
    assert wittypi.WittyPi is WittyPi
    assert issubclass(wittypi.WittyPiError, Exception)
    assert issubclass(wittypi.WittyPiNotConnectedError, wittypi.WittyPiError)
    assert issubclass(wittypi.WittyPiCommunicationError, wittypi.WittyPiError)
    assert issubclass(wittypi.WittyPiLockError, wittypi.WittyPiError)
    assert issubclass(wittypi.ScheduleError, wittypi.WittyPiError)


def test_library_has_no_print_input_sys_exit_or_logging_config(tmp_path):
    package = Path(__file__).resolve().parent.parent / "wittypi"
    for source in package.glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "print(" not in text, source.name
        assert "input(" not in text, source.name
        assert "sys.exit" not in text, source.name
        assert "basicConfig" not in text, source.name
