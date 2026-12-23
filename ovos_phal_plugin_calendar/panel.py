"""The control panel's page (controlpanel.json): calendars, schedules, calendar addresses, sources.

Only the panel asks these (``ovos.calendar.panel.*``); they are never lent.
A schedule is filled in one entry at a time: which week of the cycle, which
weekday, from, to and what - the manager makes it an event repeating every
cycle.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta

from .source import SourceError
from .times import local_tz, parse


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _hhmm(text: str) -> time:
    text = (text or "").strip().replace(".", ":")
    try:
        if ":" in text:
            h, m = text.split(":", 1)
            return time(int(h), int(m))
        return time(int(text), 0)
    except ValueError:
        raise SourceError("invalid", "calendar.err.time")


def _date(text: str) -> date:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        raise SourceError("invalid", "calendar.err.date")


def _http_url(text, required: bool = False) -> str:
    url = (text or "").strip()
    if (url or required) and not url.lower().startswith(("http://", "https://")):
        raise SourceError("invalid", "calendar.err.http")
    return url


class Panel:
    def __init__(self, plugin):
        self.plugin = plugin

    @property
    def manager(self):
        return self.plugin.manager

    # ---- reading -------------------------------------------------------------------
    def status(self) -> dict:
        cals = self.manager.calendars()
        lists = self.manager.lists()
        problems = [n for n, s in self.plugin.status.items() if s == "error"]
        default = self.plugin._default_or_none() if cals else None
        title = next((c["title"] for c in cals if c["id"] == default), "")
        return {"calendars": len([c for c in cals if c.get("kind") != "schedule"]),
                "schedules": len([c for c in cals if c.get("kind") == "schedule"]),
                "lists": len(lists), "default": title, "problems": ", ".join(problems),
                "empty": not cals and not lists}

    def calendars(self) -> dict:
        default = self.plugin._default_or_none()
        items = []
        for c in self.manager.calendars():
            mine = c.get("writable") and c["source"] == "my"
            items.append({"id": c["id"], "title": c.get("title", ""), "kind": c.get("kind", "events"),
                          "source": c["source"], "person": c.get("person") or "",
                          "cycle_weeks": c.get("cycle_weeks") or "", "is_default": c["id"] == default,
                          "badge": "default" if c["id"] == default else "",
                          "can_remove": bool(mine), "can_rename": bool(mine),
                          "can_default": bool(c.get("writable")) and c["id"] != default
                          and c.get("kind") == "events"})
        return {"items": items}

    def list_options(self) -> dict:
        found = [li for li in self.manager.lists() if li.get("writable")]
        titles = [li["title"] for li in found]
        return {"items": [{"value": li["id"], "label": li["title"] if titles.count(li["title"]) == 1
                           else f"{li['title']} ({li['where']})"} for li in found]}

    def shopping(self) -> dict:
        """Which list is the shopping list - shown when there is one to choose."""
        options = [o["value"] for o in self.list_options()["items"]]
        chosen = self.manager.default_list
        return {"some": bool(options), "list": chosen if chosen in options else "auto"}

    def shopping_save(self, d: dict) -> dict:
        chosen = d.get("list") or "auto"
        self.plugin.set_default_list("" if chosen == "auto" else chosen)
        return {"ok": True}

    def schedule_options(self) -> dict:
        return {"items": [{"value": c["id"], "label": c.get("title", "")}
                          for c in self.manager.calendars()
                          if c.get("kind") == "schedule" and c.get("writable")]}

    def _start_of(self, cal: dict) -> date:
        starts = cal.get("starts")
        return _date(starts) if starts else _monday(datetime.now(local_tz()).date())

    def entries(self) -> dict:
        """The schedules' entries: one row per repeating entry, with its week of the cycle."""
        items = []
        for cal in self.manager.calendars():
            if cal.get("kind") != "schedule":
                continue
            src, local = self.manager.split(cal["id"])
            cycle = max(1, int(cal.get("cycle_weeks") or 1))
            first = _monday(self._start_of(cal))
            try:
                found = src.events(local, datetime.combine(first, time(0), tzinfo=local_tz()),
                                   datetime.combine(first + timedelta(weeks=cycle), time(0), tzinfo=local_tz()))
            except SourceError:
                continue
            for ev in found:
                start = parse(ev["start"])
                end = parse(ev.get("end"))
                d = start.date() if isinstance(start, datetime) else start
                week = ((d - first).days // 7) % cycle + 1
                items.append({"id": f"{cal['source']}:{ev['id']}", "title": ev.get("title", ""),
                              "schedule": cal.get("title", ""), "week": week, "weekday": d.weekday(),
                              "from": start.astimezone(local_tz()).strftime("%H:%M") if isinstance(start, datetime) else "",
                              "to": end.astimezone(local_tz()).strftime("%H:%M") if isinstance(end, datetime) else "",
                              "cycle": cycle, "writable": bool(cal.get("writable")),
                              "weekname": f"w{week}" if cycle > 1 else "",
                              "_order": (cal.get("title", ""), week, d.weekday(),
                                         start.time() if isinstance(start, datetime) else time(0))})
        items.sort(key=lambda i: i.pop("_order"))
        return {"items": items}

    def addresses(self) -> dict:
        conf = self.plugin._source_config("ics")
        return {"items": [{"id": hashlib.sha1(e["url"].encode()).hexdigest()[:10], "title": e.get("title") or e["url"],
                           "url": e["url"], "person": e.get("person") or ""}
                          for e in conf.get("calendars") or [] if isinstance(e, dict) and e.get("url")]}

    def ics(self) -> dict:
        return {"installed": "ics" in self.plugin._installed()}

    def sources(self) -> dict:
        out = self.plugin.sources_list()
        return {"items": [dict(s, can_enable=not s["enabled"] and s["name"] != "my",
                               can_disable=s["enabled"] and s["name"] != "my") for s in out]}

    # ---- changing --------------------------------------------------------------------
    def calendar_add(self, d: dict) -> dict:
        kind = "schedule" if d.get("kind") == "schedule" else "events"
        cal = {"title": (d.get("title") or "").strip(), "kind": kind, "person": (d.get("person") or "").strip() or None}
        if kind == "schedule":
            cal["cycle_weeks"] = max(1, min(8, int(d.get("cycle_weeks") or 1)))
            cal["starts"] = _monday(_date(d["starts"])).isoformat() if d.get("starts") \
                else _monday(datetime.now(local_tz()).date()).isoformat()
            if d.get("ends"):
                cal["ends"] = _date(d["ends"]).isoformat()
        made = self.manager.add_calendar(cal)
        self.plugin._changed({made["id"]})
        return {"ok": True}

    def calendar_rename(self, d: dict) -> dict:
        self.manager.update_calendar(d.get("id", ""), {"title": (d.get("title") or "").strip()})
        self.plugin._changed({d.get("id", "")})
        return {"ok": True}

    def calendar_remove(self, d: dict) -> dict:
        self.manager.remove_calendar(d.get("id", ""))
        self.plugin._changed({d.get("id", "")})
        return {"ok": True}

    def calendar_default(self, d: dict) -> dict:
        self.plugin.set_default(d.get("id", ""))
        return {"ok": True}

    def entry_add(self, d: dict) -> dict:
        cal = self.manager.find_calendar(d.get("schedule", ""))
        if cal.get("kind") != "schedule":
            raise SourceError("invalid", "calendar.err.not_schedule")
        cycle = max(1, int(cal.get("cycle_weeks") or 1))
        week = max(1, min(cycle, int(d.get("week") or 1)))
        weekday = max(0, min(6, int(d.get("weekday") or 0)))
        day = _monday(self._start_of(cal)) + timedelta(weeks=week - 1, days=weekday)
        start, end = _hhmm(d.get("from")), _hhmm(d.get("to")) if d.get("to") else None
        if end is not None and end <= start:
            raise SourceError("invalid", "calendar.err.to_before_from")
        event = {"calendar": cal["id"], "title": (d.get("title") or "").strip(),
                 "start": datetime.combine(day, start, tzinfo=local_tz()).isoformat()}
        if end is not None:
            event["end"] = datetime.combine(day, end, tzinfo=local_tz()).isoformat()
        made = self.manager.add_event(event)
        self.plugin._changed({made["calendar"]})
        return {"ok": True}

    def entry_remove(self, d: dict) -> dict:
        self.manager.remove_event(d.get("id", ""))
        self.plugin._changed({d.get("id", "")})
        return {"ok": True}

    def _ics_calendars(self) -> list:
        return [e for e in self.plugin._source_config("ics").get("calendars") or [] if isinstance(e, dict)]

    def _set_ics(self, calendars: list) -> None:
        self.plugin.update_source({"name": "ics", "config": {"calendars": calendars}})

    def address_add(self, d: dict) -> dict:
        url = (d.get("url") or "").strip()
        if not url.lower().startswith(("http://", "https://", "webcal://")):
            raise SourceError("invalid", "calendar.err.url")
        cals = [e for e in self._ics_calendars() if e.get("url") != url]
        entry = {"title": (d.get("title") or "").strip() or url, "url": url}
        if (d.get("person") or "").strip():
            entry["person"] = d["person"].strip()
        self._set_ics(cals + [entry])
        return {"ok": True}

    def address_remove(self, d: dict) -> dict:
        cid = d.get("id", "")
        self._set_ics([e for e in self._ics_calendars()
                       if hashlib.sha1(e.get("url", "").encode()).hexdigest()[:10] != cid])
        return {"ok": True}

    # ---- connecting a source: CalDAV, Home Assistant ------------------------------------
    # The password or token is a secret: kept by the manager, never answered; an
    # empty one keeps what was given before.
    def caldav(self) -> dict:
        conf = self.plugin._source_config("caldav")
        return {"installed": "caldav" in self.plugin._installed(),
                "url": conf.get("url", ""), "username": conf.get("username", "")}

    def caldav_save(self, d: dict) -> dict:
        url = _http_url(d.get("url"), required=True)
        change = {"name": "caldav", "enabled": True,
                  "config": {"url": url, "username": (d.get("username") or "").strip()}}
        if d.get("password"):
            change["secrets"] = {"password": d["password"]}
        self.plugin.update_source(change)
        return {"ok": True}

    def homeassistant(self) -> dict:
        return {"installed": "homeassistant" in self.plugin._installed(),
                "url": self.plugin._source_config("homeassistant").get("url", ""),
                "calendars": self.plugin._source_config("homeassistant").get("calendars", True) is not False}

    def homeassistant_save(self, d: dict) -> dict:
        url = _http_url(d.get("url"))
        change = {"name": "homeassistant", "enabled": True, "config": {"url": url}}
        if "calendars" in d:
            change["config"]["calendars"] = bool(d["calendars"])
        if not url:
            change["secrets"] = {}                    # the device's own connection again
        elif d.get("token"):
            change["secrets"] = {"token": d["token"]}
        self.plugin.update_source(change)
        return {"ok": True}

    def source_enabled(self, name: str, on: bool) -> dict:
        self.plugin.update_source({"name": name, "enabled": on})
        return {"ok": True}
