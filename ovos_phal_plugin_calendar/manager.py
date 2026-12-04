"""The manager: one calendar and one set of lists from all the sources.

No bus here - the plugin (``__init__.py``) speaks the contract and calls this.
Ids on the contract are ``<source>:<the source's own id>``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .my import MySource
from .source import CalendarSource, SourceError
from .times import moment, occurrences, parse, weekly


def _norm(text) -> str:
    return " ".join(str(text or "").casefold().split())


class Manager:
    def __init__(self, sources: dict[str, CalendarSource], default_calendar: str = "",
                 lang: str = "en"):
        self.sources = sources
        self.default_calendar = default_calendar
        self.lang = lang

    # ---- ids -------------------------------------------------------------------
    def split(self, full_id: str) -> tuple[CalendarSource, str]:
        name, sep, local = str(full_id or "").partition(":")
        if not sep or name not in self.sources:
            raise SourceError("not_found", str(full_id))
        return self.sources[name], local

    @staticmethod
    def owner(source: CalendarSource) -> str:
        return getattr(source, "owner", "me")

    def _each(self, method: str, *args):
        """(source name, source, its answer) for every source that answers; one away is skipped."""
        for name, src in list(self.sources.items()):
            try:
                yield name, src, getattr(src, method)(*args)
            except SourceError:
                continue

    # ---- calendars ---------------------------------------------------------------
    def calendars(self) -> list:
        out = []
        for name, src, cals in self._each("calendars"):
            for c in cals:
                out.append(dict(c, id=f"{name}:{c['id']}", source=name, owner=self.owner(src)))
        return out

    def _calendar(self, full_id: str) -> dict:
        for c in self.calendars():
            if c["id"] == full_id:
                return c
        raise SourceError("not_found", full_id)

    def find_calendar(self, ref: str) -> dict:
        """A calendar by id, or by its title as said."""
        cals = self.calendars()
        for c in cals:
            if c["id"] == ref:
                return c
        said = _norm(ref)
        same = [c for c in cals if _norm(c.get("title")) == said]
        if not same:
            same = [c for c in cals if said and (said in _norm(c.get("title")) or
                                                 _norm(c.get("title")) in said and c.get("title"))]
        if not same:
            raise SourceError("not_found", ref)
        same.sort(key=lambda c: c["owner"] != "house")
        return same[0]

    def default(self) -> str:
        if self.default_calendar:
            try:
                return self._calendar(self.default_calendar)["id"]
            except SourceError:
                pass
        my = self.sources.get("my")
        if isinstance(my, MySource):
            return "my:" + my.default_calendar(self.lang)
        writable = [c for c in self.calendars() if c.get("writable") and c.get("kind") == "events"]
        if not writable:
            raise SourceError("read_only", "no calendar to write to")
        return writable[0]["id"]

    def add_calendar(self, data: dict) -> dict:
        name = data.get("source") or "my"
        src = self.sources.get(name)
        if src is None:
            raise SourceError("not_found", name)
        cal = {k: v for k, v in data.items() if k != "source"}
        if cal.get("kind") == "schedule":
            cal["cycle_weeks"] = max(1, int(cal.get("cycle_weeks") or 1))
        made = src.add_calendar(cal)
        return dict(made, id=f"{name}:{made['id']}", source=name, owner=self.owner(src))

    def update_calendar(self, full_id: str, fields: dict) -> dict:
        src, local = self.split(full_id)
        if not hasattr(src, "update_calendar"):
            raise SourceError("read_only", full_id)
        made = src.update_calendar(local, {k: v for k, v in fields.items() if k != "id"})
        return dict(made, id=full_id, source=src.name, owner=self.owner(src))

    def remove_calendar(self, full_id: str) -> None:
        src, local = self.split(full_id)
        src.remove_calendar(local)

    # ---- events ------------------------------------------------------------------
    def events(self, start, end, calendars: Optional[list] = None, person: Optional[str] = None,
               owner: Optional[str] = None) -> list:
        start, end = moment(parse(start)), moment(parse(end))
        if end <= start:
            raise SourceError("invalid", "end must be after start")
        out = []
        for cal in self.calendars():
            if calendars and cal["id"] not in calendars:
                continue
            if owner and cal["owner"] != owner:
                continue
            src, local = self.split(cal["id"])
            try:
                found = src.events(local, start, end)
            except SourceError:
                continue
            for ev in found:
                ev_person = ev.get("person") or cal.get("person")
                if person and _norm(ev_person) != _norm(person):
                    continue
                for occ in occurrences(ev, start, end):
                    occ.update(id=f"{cal['source']}:{ev['id']}", calendar=cal["id"],
                               calendar_title=cal.get("title", ""), owner=cal["owner"],
                               kind=cal.get("kind", "events"), person=ev_person)
                    occ.setdefault("recurring", False)
                    occ.setdefault("all_day", not isinstance(parse(occ["start"]), datetime))
                    out.append(occ)
        out.sort(key=lambda e: (moment(parse(e["start"])), e.get("title", "")))
        return out

    def add_event(self, data: dict) -> dict:
        if not data.get("title") or not data.get("start"):
            raise SourceError("invalid", "an event needs a title and a start")
        _check_times(data)
        cal_ref = data.get("calendar") or self.default()
        cal = self.find_calendar(cal_ref)
        if not cal.get("writable"):
            raise SourceError("read_only", cal["id"])
        event = {k: v for k, v in data.items() if k != "calendar"}
        if cal.get("kind") == "schedule" and not event.get("repeat"):
            event["repeat"] = weekly(cal.get("cycle_weeks", 1), cal.get("ends"))
        event.setdefault("all_day", not isinstance(parse(event["start"]), datetime))
        src, local = self.split(cal["id"])
        made = src.add_event(local, event)
        return self._full_event(made, cal)

    def update_event(self, full_id: str, fields: dict) -> dict:
        src, local = self.split(full_id)
        fields = {k: v for k, v in fields.items() if k not in ("id", "calendar")}
        if "start" in fields or "end" in fields:
            _check_times(fields)
        made = src.update_event(local, fields)
        return self._full_event(made, self._calendar(f"{src.name}:{made['calendar']}"))

    def remove_event(self, full_id: str) -> None:
        src, local = self.split(full_id)
        src.remove_event(local)

    def _full_event(self, ev: dict, cal: dict) -> dict:
        return dict(ev, id=f"{cal['source']}:{ev['id']}", calendar=cal["id"],
                    calendar_title=cal.get("title", ""), owner=cal["owner"],
                    person=ev.get("person") or cal.get("person"))

    # ---- lists -------------------------------------------------------------------
    def lists(self) -> list:
        out = []
        for name, src, found in self._each("lists"):
            for li in found:
                out.append(dict(li, id=f"{name}:{li['id']}", source=name, owner=self.owner(src)))
        return out

    def find_list(self, ref: str) -> dict:
        """A list by id, or by its title as said; the house's (the shared one) first."""
        found = self.lists()
        for li in found:
            if li["id"] == ref:
                return li
        said = _norm(ref)
        same = [li for li in found if _norm(li["title"]) == said]
        if not same:
            same = [li for li in found if said and li["title"] and
                    (said in _norm(li["title"]) or _norm(li["title"]) in said)]
        if not same:
            raise SourceError("not_found", ref)
        same.sort(key=lambda li: (li["owner"] != "house", not li.get("writable")))
        return same[0]

    def items(self, ref: str) -> tuple[dict, list]:
        li = self.find_list(ref)
        src, local = self.split(li["id"])
        return li, src.items(local)

    def add_list(self, title: str, source: str = "my") -> dict:
        if not (title or "").strip():
            raise SourceError("invalid", "a list needs a title")
        try:
            existing = self.find_list(title)
            if _norm(existing["title"]) == _norm(title):
                return existing
        except SourceError:
            pass
        src = self.sources.get(source or "my")
        if src is None:
            raise SourceError("not_found", source)
        made = src.add_list(title)
        return dict(made, id=f"{src.name}:{made['id']}", source=src.name, owner=self.owner(src))

    def remove_list(self, ref: str) -> dict:
        li = self.find_list(ref)
        if not li.get("writable"):
            raise SourceError("read_only", li["id"])
        src, local = self.split(li["id"])
        src.remove_list(local)
        return li

    def _writable_list(self, ref: str):
        li = self.find_list(ref)
        if not li.get("writable"):
            raise SourceError("read_only", li["id"])
        src, local = self.split(li["id"])
        return li, src, local

    def add_item(self, ref: str, text: str) -> tuple[dict, dict]:
        li, src, local = self._writable_list(ref)
        return li, src.add_item(local, text)

    @staticmethod
    def _item(src, local: str, item_id: str = "", said: str = "") -> dict:
        """An item by its id, or by its text as said ("mælk")."""
        found = src.items(local)
        for it in found:
            if item_id and it["id"] == item_id:
                return it
        if said:
            s = _norm(said)
            for match in (lambda t: t == s, lambda t: s in t or t in s):
                hits = [it for it in found if match(_norm(it["text"]))]
                if hits:
                    hits.sort(key=lambda it: it["done"])      # the one not yet done
                    return hits[0]
        raise SourceError("not_found", item_id or said)

    def update_item(self, ref: str, item_id: str = "", said: str = "", **fields) -> tuple[dict, dict]:
        li, src, local = self._writable_list(ref)
        it = self._item(src, local, item_id, said)
        return li, src.update_item(local, it["id"], **fields)

    def remove_item(self, ref: str, item_id: str = "", said: str = "") -> tuple[dict, dict]:
        li, src, local = self._writable_list(ref)
        it = self._item(src, local, item_id, said)
        src.remove_item(local, it["id"])
        return li, it


def _check_times(data: dict) -> None:
    try:
        start = parse(data.get("start")) if data.get("start") else None
        end = parse(data.get("end")) if data.get("end") else None
    except (ValueError, TypeError):
        raise SourceError("invalid", "times are ISO 8601")
    if start is not None and end is not None and moment(end) < moment(start):
        raise SourceError("invalid", "end is before start")
