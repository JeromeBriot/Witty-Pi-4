# @file schedule.py
# @brief Parsing and planning of schedule.wpi files.
# @author Jerome Briot
# @date 11/12/2026
"""schedule.wpi parsing and next-event computation.

This module is a faithful port of the planning loop of ``runScript.sh``:
``parse_schedule`` reads a schedule file (``#`` comments, CRLF tolerated
[BUG-MIN-04], ``BEGIN``/``END`` lines with ``AAAA-MM-JJ HH:MM:SS``
timestamps, ``ON D#H#M#S#`` / ``OFF D#H#M#S#`` states, ``WAIT`` suffix
ignored for planning), and ``compute_next_events`` finds the next startup
and shutdown instants exactly like the shell loop (current ON state plus
incoming OFF state, full-cycle skipping, requirement of at least one ON
and one OFF state).

Out of scope, by decision: the "revise" variant of ``runScript.sh``
(replanning of an interrupted schedule, ``schedule_script_interrupted``
[BUG-MAJ-02]) is not reproduced here; users who need it should run
``runScript.sh`` itself.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union

from .exceptions import ScheduleError

_DATE_RE = re.compile(r"^(20[1-9][0-9])-([0-9][0-9])-([0-3][0-9])$")
_TIME_RE = re.compile(r"^([0-2][0-9]):([0-5][0-9]):([0-5][0-9])$")
_DAY_TOKEN_RE = re.compile(r"D([0-9]+)")
_HOUR_TOKEN_RE = re.compile(r"H([0-9]+)")
_MINUTE_TOKEN_RE = re.compile(r"M([0-9]+)")
_SECOND_TOKEN_RE = re.compile(r"S([0-9]+)")


@dataclass
class ScheduleState:
    """One state line of a schedule: ON or OFF, with a positive duration.

    :ivar state: "ON" or "OFF".
    :ivar duration: duration of the state in seconds (strictly positive).
    :ivar wait: True when the line carries the WAIT suffix (the state is
        kept for planning but no alarm is armed for it).
    :ivar raw: original line, kept for error messages and traceability.
    """

    state: str
    duration: int
    wait: bool
    raw: str


@dataclass
class Schedule:
    """A parsed schedule.wpi file.

    :ivar begin: cycle begin timestamp.
    :ivar end: cycle end timestamp.
    :ivar states: state lines in file order.
    """

    begin: datetime
    end: datetime
    states: List[ScheduleState] = field(default_factory=list)


@dataclass
class NextEvents:
    """Result of :func:`compute_next_events`.

    :ivar next_startup: next scheduled startup (alarm 1), or None when the
        schedule ended or the matching state is WAIT.
    :ivar next_shutdown: next scheduled shutdown (alarm 2), or None when the
        schedule ended or the matching state is WAIT.
    :ivar ended: True when ``now`` is past the END timestamp.
    """

    next_startup: Optional[datetime]
    next_shutdown: Optional[datetime]
    ended: bool


def _extract_duration(line: str) -> int:
    """Sum the D#H#M#S# tokens of a state line (extract_duration of runScript.sh)."""
    duration = 0
    for part in line.split():
        match = _DAY_TOKEN_RE.search(part)
        if match:
            duration += int(match.group(1)) * 86400
            continue
        match = _HOUR_TOKEN_RE.search(part)
        if match:
            duration += int(match.group(1)) * 3600
            continue
        match = _MINUTE_TOKEN_RE.search(part)
        if match:
            duration += int(match.group(1)) * 60
            continue
        match = _SECOND_TOKEN_RE.search(part)
        if match:
            duration += int(match.group(1))
    return duration


def _parse_timestamp(keyword: str, line: str) -> datetime:
    """Parse the timestamp of a BEGIN/END line (extract_timestamp of runScript.sh).

    :raises ScheduleError: when the timestamp is missing or malformed.
    """
    parts = line.split()
    if len(parts) < 3:
        raise ScheduleError("%s line has no timestamp: %r" % (keyword, line))
    date_match = _DATE_RE.match(parts[1])
    time_match = _TIME_RE.match(parts[2])
    if not date_match or not time_match:
        raise ScheduleError("%s line has a malformed timestamp: %r" % (keyword, line))
    year, month, day = (int(g) for g in date_match.groups())
    hour, minute, second = (int(g) for g in time_match.groups())
    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError as exc:
        raise ScheduleError("%s line has an invalid timestamp %r: %s"
                            % (keyword, line, exc))


def parse_schedule(path: Union[str, Path]) -> Schedule:
    """Parse a schedule.wpi file.

    Comments start with ``#``; CRLF line endings are tolerated [BUG-MIN-04];
    the ``WAIT`` suffix of a state is recorded but ignored for planning.

    :param path: path of the schedule file.
    :return: the parsed :class:`Schedule`.
    :raises ScheduleError: on empty file, missing/invalid BEGIN or END, zero
        duration state [BUG-CRIT-01], or a state that is neither ON nor OFF
        [EVO-06].
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScheduleError("cannot read schedule file %s: %s" % (path, exc))

    begin: Optional[datetime] = None
    end: Optional[datetime] = None
    states: List[ScheduleState] = []
    for raw_line in text.split("\n"):
        line = raw_line.split("#", 1)[0].strip()
        line = line.rstrip("\r")  # tolerate CRLF files [BUG-MIN-04]
        if not line:
            continue
        if line.startswith("BEGIN"):
            begin = _parse_timestamp("BEGIN", line)
        elif line.startswith("END"):
            end = _parse_timestamp("END", line)
        else:
            duration = _extract_duration(line)
            if duration <= 0:
                raise ScheduleError("State %r has zero duration, aborting." % line)
            if not (line.startswith("ON") or line.startswith("OFF")):
                raise ScheduleError("State %r is neither ON nor OFF, aborting." % line)
            states.append(ScheduleState(
                state="ON" if line.startswith("ON") else "OFF",
                duration=duration,
                wait=line.endswith("WAIT"),
                raw=line))

    if begin is None:
        raise ScheduleError("I can not find the begin time in the script...")
    if end is None:
        raise ScheduleError("I can not find the end time in the script...")
    if not states:
        raise ScheduleError("I can not find any state defined in the script.")
    return Schedule(begin=begin, end=end, states=states)


def compute_next_events(schedule: Schedule, now: datetime) -> NextEvents:
    """Compute the next startup and shutdown instants of a schedule.

    Faithful port of the planning loop of ``runScript.sh``: find the current
    ON state and the incoming OFF state, skip whole useless cycles, and
    require at least one ON and one OFF state.

    :param schedule: parsed schedule.
    :param now: reference time (system or RTC time).
    :return: the next events; both are None when the schedule has ended.
    :raises ScheduleError: when the schedule has no ON or no OFF state.
    """
    begin_ts = int(schedule.begin.timestamp())
    end_ts = int(schedule.end.timestamp())
    cur_ts = max(int(now.timestamp()), begin_ts)
    if cur_ts >= end_ts:
        return NextEvents(next_startup=None, next_shutdown=None, ended=True)

    states = schedule.states
    count = len(states)
    index = 0
    found_states = 0
    check_time = begin_ts
    script_duration = 0
    found_off = False
    found_on = False
    next_startup: Optional[datetime] = None
    next_shutdown: Optional[datetime] = None

    while found_states != 2 and check_time < end_ts:
        state = states[index]
        duration = state.duration
        if duration <= 0:  # defensive, parse_schedule already rejects these
            raise ScheduleError("State %r has zero duration, aborting." % state.raw)
        check_time += duration
        if not found_off and state.state == "OFF":
            found_off = True
        if not found_on and state.state == "ON":
            found_on = True
        # Find the current ON state and the incoming OFF state.
        if check_time >= cur_ts and (found_states == 1 or state.state == "ON"):
            found_states += 1
            if state.state == "ON":
                if not state.wait:  # WAIT suffix: no alarm armed for it
                    next_shutdown = datetime.fromtimestamp(check_time)
            else:
                if not state.wait:
                    next_startup = datetime.fromtimestamp(check_time)
        index += 1
        if index == count:
            index = 0
            if script_duration == 0:
                if not found_off:
                    raise ScheduleError("I need at least one OFF state in the script.")
                if not found_on:
                    raise ScheduleError("I need at least one ON state in the script.")
                script_duration = check_time - begin_ts
                skip = cur_ts - check_time
                skip -= skip % script_duration
                check_time += skip  # skip some useless cycles

    return NextEvents(next_startup=next_startup, next_shutdown=next_shutdown,
                      ended=False)


def apply_schedule(wittypi, schedule: Schedule, now: datetime,
                   lock=None) -> NextEvents:
    """Arm alarm 1 (startup) and alarm 2 (shutdown) from a schedule.

    Write operations on alarm registers should be performed under the
    shared .wittypi.lock with the daemon stopped; pass a
    :class:`wittypi.lock.WittyPiLock` as ``lock`` to have it acquired for
    the duration of the writes.

    :param wittypi: an initialized :class:`wittypi.wittypi.WittyPi` instance.
    :param schedule: parsed schedule.
    :param now: reference time.
    :param lock: optional lock held during the alarm writes.
    :return: the computed :class:`NextEvents`.
    """

    def _apply() -> NextEvents:
        events = compute_next_events(schedule, now)
        if events.next_startup is not None:
            wittypi.set_startup_time(events.next_startup.day, events.next_startup.hour,
                                     events.next_startup.minute, events.next_startup.second)
        else:
            wittypi.clear_startup_time()
        if events.next_shutdown is not None:
            wittypi.set_shutdown_time(events.next_shutdown.day, events.next_shutdown.hour,
                                      events.next_shutdown.minute, events.next_shutdown.second)
        else:
            wittypi.clear_shutdown_time()
        return events

    if lock is not None:
        with lock:
            return _apply()
    return _apply()
