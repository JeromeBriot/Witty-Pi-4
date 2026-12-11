# @file test_schedule.py
# @brief Tests of schedule.wpi parsing and next-event computation.
# @author Jerome Briot
# @date 11/12/2026

from datetime import datetime

import pytest

from wittypi import WittyPi
from wittypi.constants import Register
from wittypi.exceptions import ScheduleError
from wittypi.schedule import apply_schedule, compute_next_events, parse_schedule
from fakes import FakeTransport

REFERENCE = """\
# reference schedule
BEGIN 2026-12-11 08:00:00
ON D0 H1 M30
OFF D0 H2
END 2026-12-13 08:00:00
"""

CRLF_REFERENCE = REFERENCE.replace("\n", "\r\n")


def write(tmp_path, content, name="schedule.wpi"):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8", newline="")
    return path


def test_parse_reference_schedule(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    assert schedule.begin == datetime(2026, 12, 11, 8, 0, 0)
    assert schedule.end == datetime(2026, 12, 13, 8, 0, 0)
    assert [(s.state, s.duration, s.wait) for s in schedule.states] == [
        ("ON", 5400, False),
        ("OFF", 7200, False),
    ]


def test_parse_crlf_tolerated(tmp_path):
    schedule = parse_schedule(write(tmp_path, CRLF_REFERENCE))
    assert len(schedule.states) == 2


def test_parse_wait_suffix(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE.replace("OFF D0 H2", "OFF D0 H2 WAIT")))
    assert schedule.states[1].wait is True
    assert schedule.states[1].duration == 7200  # WAIT ignored for planning


def test_parse_empty_file_raises(tmp_path):
    with pytest.raises(ScheduleError):
        parse_schedule(write(tmp_path, "# only a comment\n\n"))


def test_parse_missing_end_raises(tmp_path):
    with pytest.raises(ScheduleError):
        parse_schedule(write(tmp_path, "BEGIN 2026-12-11 08:00:00\nON D1H\n"))


def test_parse_missing_begin_raises(tmp_path):
    with pytest.raises(ScheduleError):
        parse_schedule(write(tmp_path, "OFF D1H\nEND 2026-12-13 08:00:00\n"))


def test_parse_zero_duration_raises(tmp_path):
    with pytest.raises(ScheduleError) as excinfo:
        parse_schedule(write(tmp_path, REFERENCE.replace("ON D0 H1 M30", "ON S0")))
    assert "zero duration" in str(excinfo.value)


def test_parse_unknown_state_raises(tmp_path):
    with pytest.raises(ScheduleError) as excinfo:
        parse_schedule(write(tmp_path, REFERENCE.replace("OFF D0 H2", "WAKE D0 H2")))
    assert "neither ON nor OFF" in str(excinfo.value)


def test_parse_bad_timestamp_raises(tmp_path):
    with pytest.raises(ScheduleError):
        parse_schedule(write(tmp_path, REFERENCE.replace("2026-12-11 08:00:00", "11/12/2026")))


def test_next_events_during_on_state(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    now = datetime(2026, 12, 11, 9, 0, 0)
    events = compute_next_events(schedule, now)
    assert events.ended is False
    assert events.next_shutdown == datetime(2026, 12, 11, 9, 30, 0)
    assert events.next_startup == datetime(2026, 12, 11, 11, 30, 0)


def test_next_events_during_off_state_skips_cycle(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    now = datetime(2026, 12, 11, 10, 0, 0)
    events = compute_next_events(schedule, now)
    assert events.next_shutdown == datetime(2026, 12, 11, 13, 0, 0)
    assert events.next_startup == datetime(2026, 12, 11, 15, 0, 0)


def test_next_events_before_begin_uses_begin(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    now = datetime(2026, 12, 10, 0, 0, 0)
    events = compute_next_events(schedule, now)
    assert events.next_shutdown == datetime(2026, 12, 11, 9, 30, 0)
    assert events.next_startup == datetime(2026, 12, 11, 11, 30, 0)


def test_next_events_after_end(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    events = compute_next_events(schedule, datetime(2026, 12, 14, 0, 0, 0))
    assert events.ended is True
    assert events.next_startup is None
    assert events.next_shutdown is None


def test_next_events_wait_state_arms_nothing(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE.replace("OFF D0 H2", "OFF D0 H2 WAIT")))
    events = compute_next_events(schedule, datetime(2026, 12, 11, 9, 0, 0))
    assert events.next_shutdown == datetime(2026, 12, 11, 9, 30, 0)
    assert events.next_startup is None  # WAIT: no alarm for this state


def test_next_events_requires_on_and_off(tmp_path):
    only_on = REFERENCE.replace("OFF D0 H2\n", "")
    schedule = parse_schedule(write(tmp_path, only_on, name="only_on.wpi"))
    with pytest.raises(ScheduleError):
        compute_next_events(schedule, datetime(2026, 12, 11, 9, 0, 0))


def test_apply_schedule_writes_alarms(tmp_path):
    schedule = parse_schedule(write(tmp_path, REFERENCE))
    fake = FakeTransport.connected_board()
    wp = WittyPi(transport=fake)
    wp.init()
    fake.writes.clear()
    events = apply_schedule(wp, schedule, datetime(2026, 12, 11, 9, 0, 0))
    assert events.next_startup == datetime(2026, 12, 11, 11, 30, 0)
    # startup alarm (alarm 1, regs 27-30): 11:30 on day 11, day written last
    assert fake.writes[0:4] == [
        (Register.I2C_CONF_SECOND_ALARM1, 0x00),
        (Register.I2C_CONF_MINUTE_ALARM1, 0x30),
        (Register.I2C_CONF_HOUR_ALARM1, 0x11),
        (Register.I2C_CONF_DAY_ALARM1, 0x11),
    ]
    # shutdown alarm (alarm 2, regs 32-35): 09:30 on day 11
    assert fake.writes[4:8] == [
        (Register.I2C_CONF_SECOND_ALARM2, 0x00),
        (Register.I2C_CONF_MINUTE_ALARM2, 0x30),
        (Register.I2C_CONF_HOUR_ALARM2, 0x09),
        (Register.I2C_CONF_DAY_ALARM2, 0x11),
    ]
