"""The ``alerts`` source: what ovos-skill-alerts holds on this device, read only.

Its reminders and events are one calendar (``alerts:alerts``), its todo lists
are lists (a todo with children is a list, its children the items; todos on
their own are the list ``alerts:todo``). Read with ``ovos.alerts.get_alerts``.
Alarms and timers are not calendar entries and are left out. Alerts keeps
what rings: reminders are set in alerts by the skills themselves
(``ovos.alerts.create``), not through this source.
"""
from __future__ import annotations

import json
import time
from datetime import timezone

from .source import CalendarSource, SourceError
from .times import parse

REMINDER, EVENT, TODO = 2, 3, 4
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
CACHE_SECONDS = 5
AWAY_SECONDS = 60           # not answering: not asked again for a minute (no wait on every question)


class AlertsSource(CalendarSource):
    name = "alerts"
    display_name = "Alerts"
    lists_too = True

    def __init__(self, config=None, secrets=None, state_dir=None, bus=None):
        super().__init__(config, secrets, state_dir, bus)
        self.timeout = float(self.config.get("timeout", 2))
        self._cache = None
        self._cached_at = 0.0
        self._away_until = 0.0
        if bus is not None:
            for t in ("ovos.alerts.create.response", "ovos.alerts.cancel.response"):
                bus.on(t, lambda m: self._forget())

    def _forget(self):
        self._cache = None
        self._away_until = 0.0

    def _alerts(self) -> dict:
        """ident -> alert data, from the skill (a few seconds' cache: one question, one ask)."""
        if self._cache is not None and time.time() - self._cached_at < CACHE_SECONDS:
            return self._cache
        if self.bus is None:
            return {}
        if time.time() < self._away_until:
            raise SourceError("source_unavailable", "ovos-skill-alerts didn't answer")
        from ovos_bus_client.message import Message
        reply = self.bus.wait_for_response(
            Message("ovos.alerts.get_alerts", {"alert_type": "all", "disposition": "pending"}),
            "ovos.alerts.get_alerts.response", self.timeout)
        if reply is None:
            self._away_until = time.time() + AWAY_SECONDS
            raise SourceError("source_unavailable", "ovos-skill-alerts didn't answer")
        found = {}
        for ident, raw in (reply.data or {}).items():
            try:
                found[ident] = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (ValueError, TypeError):
                continue
        self._cache, self._cached_at = found, time.time()
        return found

    # ---- calendars -------------------------------------------------------------
    def calendars(self) -> list:
        if not any(a.get("alert_type") in (REMINDER, EVENT) for a in self._alerts_or_none().values()):
            return []
        return [{"id": "alerts", "title": self.config.get("title", "Alerts"), "kind": "events",
                 "writable": False, "person": None}]

    def _alerts_or_none(self) -> dict:
        try:
            return self._alerts()
        except SourceError:
            return {}

    def events(self, calendar_id, start, end) -> list:
        if calendar_id != "alerts":
            raise SourceError("not_found", calendar_id)
        out = []
        for ident, a in self._alerts().items():
            if a.get("alert_type") not in (REMINDER, EVENT) or not a.get("next_expiration_time"):
                continue
            first = parse(a["next_expiration_time"])
            ev = {"id": ident, "calendar": "alerts", "title": a.get("alert_name") or "",
                  "start": first.isoformat(), "all_day": False, "person": None}
            repeat = _repeat(a)
            if a.get("alert_type") == EVENT and a.get("until") and not repeat:
                ev["end"] = parse(a["until"]).isoformat()
            if repeat:
                ev["repeat"] = repeat
            out.append(ev)
        return out

    # ---- lists -----------------------------------------------------------------
    def _todos(self):
        alerts = self._alerts_or_none()
        todos = {i: a for i, a in alerts.items() if a.get("alert_type") == TODO}
        parents = {i: a for i, a in todos.items() if (a.get("context") or {}).get("parent_to")}
        loose = {i: a for i, a in todos.items()
                 if i not in parents and not (a.get("context") or {}).get("related_to")}
        return todos, parents, loose

    def lists(self) -> list:
        todos, parents, loose = self._todos()
        found = [{"id": i, "title": a.get("alert_name") or "", "writable": False}
                 for i, a in parents.items()]
        if loose:
            found.append({"id": "todo", "title": self.config.get("todo_title", "Todo"), "writable": False})
        return found

    def items(self, list_id: str) -> list:
        todos, parents, loose = self._todos()
        if list_id == "todo":
            members = loose
        elif list_id in parents:
            members = {i: a for i, a in todos.items()
                       if (a.get("context") or {}).get("related_to") == list_id}
        else:
            raise SourceError("not_found", list_id)
        return [{"id": i, "text": a.get("alert_name") or "", "done": False}
                for i, a in sorted(members.items(),
                                   key=lambda x: (x[1].get("context") or {}).get("created", 0))]


def _repeat(alert: dict) -> str:
    """Alerts' own repeat as an RRULE."""
    days = alert.get("repeat_days")
    freq = alert.get("repeat_frequency")
    rule = ""
    if days:
        rule = "FREQ=WEEKLY;BYDAY=" + ",".join(DAYS[int(d)] for d in sorted(days) if 0 <= int(d) < 7)
    elif freq:
        seconds = int(freq)
        if seconds % 86400 == 0:
            rule = f"FREQ=DAILY;INTERVAL={seconds // 86400}"
        elif seconds % 3600 == 0:
            rule = f"FREQ=HOURLY;INTERVAL={seconds // 3600}"
        else:
            rule = f"FREQ=MINUTELY;INTERVAL={max(1, seconds // 60)}"
    if rule and alert.get("until"):
        until = parse(alert["until"])
        rule += ";UNTIL=" + until.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return rule
