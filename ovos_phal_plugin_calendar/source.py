"""What a source is: a plugin that keeps calendars and/or lists.

A source is found through the entry point group ``opm.calendar`` (one pip
package per source, ``ovos-calendar-plugin-<source>``), or is built into the
manager (``my``, ``alerts``). The manager asks it and merges; fetching and
caching are the source's own. Ids inside a source are its own - the manager
puts ``<source>:`` in front on the bus.

A source that can't do something raises ``SourceError("read_only")``; one
that can't be reached raises ``SourceError("source_unavailable")``.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

ENTRY_POINT_GROUP = "opm.calendar"


class SourceError(Exception):
    """An error with a contract code: not_found, read_only, source_unavailable, invalid."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class CalendarSource:
    name = ""
    display_name = ""
    calendars_too = True       # this source keeps calendars
    lists_too = False          # this source keeps lists

    def __init__(self, config: Optional[dict] = None, secrets: Optional[dict] = None,
                 state_dir: Optional[Path] = None, bus=None):
        self.config = config or {}
        self.secrets = secrets or {}
        self.state_dir = Path(state_dir) if state_dir else None
        self.bus = bus
        self.on_changed = None       # set by the manager: (source name, calendar ids, list ids)

    # ---- calendars -----------------------------------------------------------
    def calendars(self) -> list:
        """[{"id", "title", "kind", "writable", "person"?, "cycle_weeks"?, "starts"?, "ends"?}]"""
        return []

    def events(self, calendar_id: str, start: datetime, end: datetime) -> list:
        """Events that may fall in [start, end): plain or with ``repeat`` (the manager expands)."""
        return []

    def add_event(self, calendar_id: str, event: dict) -> dict:
        raise SourceError("read_only")

    def update_event(self, event_id: str, fields: dict) -> dict:
        raise SourceError("read_only")

    def remove_event(self, event_id: str) -> None:
        raise SourceError("read_only")

    def add_calendar(self, calendar: dict) -> dict:
        raise SourceError("read_only")

    def remove_calendar(self, calendar_id: str) -> None:
        raise SourceError("read_only")

    # ---- lists ---------------------------------------------------------------
    def lists(self) -> list:
        """[{"id", "title", "writable"}]"""
        return []

    def items(self, list_id: str) -> list:
        """[{"id", "text", "done"}]"""
        return []

    def add_list(self, title: str) -> dict:
        raise SourceError("read_only")

    def remove_list(self, list_id: str) -> None:
        raise SourceError("read_only")

    def add_item(self, list_id: str, text: str) -> dict:
        raise SourceError("read_only")

    def update_item(self, list_id: str, item_id: str, **fields) -> dict:
        raise SourceError("read_only")

    def remove_item(self, list_id: str, item_id: str) -> None:
        raise SourceError("read_only")

    # ---- changes and life ------------------------------------------------------
    def changed(self, calendars=(), lists=()) -> None:
        """Tell the manager now that something changed (its own ids) - else it learns at poll()."""
        if self.on_changed and (calendars or lists):
            self.on_changed(self.name, set(calendars), set(lists))

    def poll(self) -> list:
        """Ids changed since last time (its own), for ovos.calendar.changed / ovos.lists.changed."""
        return []

    def shutdown(self) -> None:
        pass
