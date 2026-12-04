"""Times and repeats: ISO 8601 in and out, recurring events as occurrences.

A time on the contract is ISO 8601 with its offset ("2026-12-05T16:00:00+01:00")
or, for an all-day event, a date ("2026-12-05"). A time without an offset is
taken in this device's own time zone.

A recurring event carries ``repeat``: an RFC 5545 RRULE ("FREQ=WEEKLY;BYDAY=MO",
"FREQ=YEARLY", "FREQ=WEEKLY;INTERVAL=2;UNTIL=20270626"), and is answered as
its occurrences in the asked range.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Iterator, Optional, Union

from dateutil.rrule import rrulestr

When = Union[date, datetime]


_ZONE = None


def local_tz():
    """The device's time zone, with its summer time: OVOS' location, else the system's."""
    global _ZONE
    if _ZONE is None:
        try:
            from zoneinfo import ZoneInfo
            from ovos_config import Configuration
            _ZONE = ZoneInfo(Configuration()["location"]["timezone"]["code"])
        except Exception:
            from dateutil.tz import tzlocal
            _ZONE = tzlocal()
    return _ZONE


def set_zone(zone) -> None:
    """Use this zone (tests, or a device that knows better)."""
    global _ZONE
    _ZONE = zone


def parse(value) -> Optional[When]:
    """An ISO string (or a date/datetime) as a date, or an aware datetime."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, date):
        return value
    else:
        text = str(value).strip()
        if len(text) == 10:
            return date.fromisoformat(text)
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=local_tz())
    return dt


def moment(value: When) -> datetime:
    """A date as the start of that day here, a datetime as it is."""
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time(0), tzinfo=local_tz())


def end_of(event: dict) -> datetime:
    """When an event ends: its end, a whole day for an all-day event, else its start."""
    start = parse(event["start"])
    end = parse(event.get("end"))
    if end is not None:
        return moment(end)
    if not isinstance(start, datetime):
        return moment(start + timedelta(days=1))
    return start


def _overlaps(s: datetime, e: datetime, start: datetime, end: datetime) -> bool:
    if s == e:                                   # a moment (a reminder): inside the range
        return start <= s < end
    return s < end and e > start


def occurrences(event: dict, start: datetime, end: datetime) -> Iterator[dict]:
    """The event's occurrences that overlap [start, end), each a copy with its own times."""
    first = parse(event["start"])
    length = end_of(event) - moment(first)
    rule = event.get("repeat")
    rr = None
    if rule:
        # in the device's zone, so 16:00 stays 16:00 across summer time
        dtstart = moment(first).astimezone(local_tz())
        try:
            rr = rrulestr(_utc_until(rule, local_tz()), dtstart=dtstart)
        except (ValueError, TypeError):
            rr = None
    if rr is None:
        if _overlaps(moment(first), end_of(event), start, end):
            yield dict(event)
        return
    all_day = not isinstance(first, datetime)
    for at in rr.between(start - length, end, inc=True):
        if not _overlaps(at, at + length, start, end):
            continue
        occ = dict(event, recurring=True, series_start=event["start"])
        if all_day:
            occ["start"] = at.date().isoformat()
            if event.get("end"):
                occ["end"] = (at + length).date().isoformat()
        else:
            occ["start"] = at.isoformat()
            if event.get("end"):
                occ["end"] = (at + length).isoformat()
        yield occ


def _utc_until(rule: str, tz) -> str:
    """dateutil wants UNTIL in UTC when DTSTART is aware: a bare date means to that day's end."""
    parts = []
    for part in rule.split(";"):
        key, sep, val = part.partition("=")
        if sep and key.upper() == "UNTIL" and "T" not in val.upper() and len(val) >= 8:
            d = date(int(val[:4]), int(val[4:6]), int(val[6:8]))
            val = datetime.combine(d, time(23, 59, 59), tzinfo=tz) \
                .astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            part = f"{key}={val}"
        parts.append(part)
    return ";".join(parts)


def weekly(cycle_weeks: int, ends: Optional[str] = None) -> str:
    """The repeat of an event in a schedule: every cycle, until the schedule ends."""
    rule = f"FREQ=WEEKLY;INTERVAL={max(1, int(cycle_weeks or 1))}"
    if ends:
        rule += ";UNTIL=" + str(ends).replace("-", "")[:8]
    return rule
