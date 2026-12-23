"""The ``my`` source: your own calendars, schedules and lists.

Built in, it keeps them in a file on this device. A plugin may give the same
source a way to follow you to your other devices - ovos-calendar-plugin-sync
does it with ovos-PHAL-plugin-sync - by making its records something else
(``make_records``); the records are the same either way, so nothing is lost
when one is installed.

One record per calendar, event, list and item, each with the time it changed
(``t``); a removed one stays as removed (``"deleted": true``), so a copy
elsewhere can tell it was removed and not just missing.
Keys: ``cal/<id>``, ``ev/<id>``, ``list/<id>``, ``item/<list id>/<id>``.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from .source import CalendarSource, SourceError

EVENT_FIELDS = ("title", "start", "end", "all_day", "where", "person", "repeat", "notes")
CALENDAR_FIELDS = ("title", "kind", "person", "cycle_weeks", "starts", "ends")

DEFAULT_TITLES = {"da": "Min kalender", "en": "My calendar", "de": "Mein Kalender",
                  "sv": "Min kalender", "nb": "Min kalender", "nl": "Mijn agenda",
                  "fr": "Mon agenda", "es": "Mi calendario", "it": "Il mio calendario",
                  "pt": "O meu calendário", "pl": "Mój kalendarz", "fi": "Oma kalenteri"}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Records:
    """The records, in a file in the source's folder (``my.json``)."""

    def __init__(self, folder: Optional[Path]):
        self.file = Path(folder) / "my.json" if folder else None
        self.lock = threading.RLock()
        self.data: dict = self._load()

    def _load(self) -> dict:
        try:
            return json.loads(self.file.read_text()) if self.file and self.file.exists() else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        if not self.file:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False))
        tmp.replace(self.file)

    # what a plugin's records do besides keeping the file
    def refresh(self) -> None:
        """Before reading: catch up with elsewhere, if there is an elsewhere."""

    def stored(self, key: str, value: dict) -> None:
        """After writing: tell elsewhere, if there is an elsewhere."""

    def replace(self, data: dict) -> set:
        """Take these records as they are now (from elsewhere); the keys that changed."""
        with self.lock:
            changed = {k for k in set(data) | set(self.data) if data.get(k) != self.data.get(k)}
            self.data = data
            self._save()
        return changed

    def all(self) -> dict:
        self.refresh()
        with self.lock:
            return dict(self.data)

    def get(self, key: str) -> Optional[dict]:
        rec = self.all().get(key)
        return None if rec is None or rec.get("deleted") else rec

    def put(self, key: str, value: dict) -> dict:
        value = dict(value, t=time.time())
        with self.lock:
            self.data[key] = value
            self._save()
        self.stored(key, value)
        return value

    def delete(self, key: str) -> None:
        self.put(key, {"deleted": True})


class MySource(CalendarSource):
    name = "my"
    display_name = "Yours, on this device"
    lists_too = True

    def __init__(self, config=None, secrets=None, state_dir=None, bus=None):
        super().__init__(config, secrets, state_dir, bus)
        self.records = self.make_records()

    def make_records(self) -> Records:
        return Records(self.state_dir)

    def keys_changed(self, keys: set) -> None:
        """Records changed elsewhere: tell the manager which calendars and lists."""
        cals, lists = set(), set()
        for key in keys:
            kind, _, rest = key.partition("/")
            if kind == "cal":
                cals.add(rest)
            elif kind == "ev":
                ev = self.records.data.get(key) or {}
                cals.add(ev.get("calendar") or rest)
            elif kind == "list":
                lists.add(rest)
            elif kind == "item":
                lists.add(rest.split("/", 1)[0])
        self.changed(cals, lists)

    def _live(self, prefix: str) -> dict:
        return {k[len(prefix):]: v for k, v in self.records.all().items()
                if k.startswith(prefix) and not v.get("deleted")}

    # ---- calendars -------------------------------------------------------------
    def calendars(self) -> list:
        found = []
        for k, v in self._live("cal/").items():
            c = dict(_pick(v, CALENDAR_FIELDS), id=k, writable=True)
            c.setdefault("kind", "events")
            c.setdefault("person", None)
            found.append((v.get("created", 0), c))
        return [c for _, c in sorted(found, key=lambda x: x[0])]

    def default_calendar(self, lang: str = "en") -> str:
        """The first calendar of kind events; made when there is none."""
        found = [c for c in self.calendars() if c["kind"] == "events"]
        if found:
            return found[0]["id"]
        title = self.config.get("calendar_title") or \
            DEFAULT_TITLES.get((lang or "en").split("-")[0].lower(), DEFAULT_TITLES["en"])
        return self.add_calendar({"title": title})["id"]

    def add_calendar(self, calendar: dict) -> dict:
        if not calendar.get("title"):
            raise SourceError("invalid", "a calendar needs a title")
        cid = new_id()
        rec = _pick(calendar, CALENDAR_FIELDS)
        rec.setdefault("kind", "events")
        rec.setdefault("person", None)
        self.records.put("cal/" + cid, dict(rec, created=time.time()))
        return dict(rec, id=cid, writable=True)

    def update_calendar(self, calendar_id: str, fields: dict) -> dict:
        rec = self.records.get("cal/" + calendar_id)
        if rec is None:
            raise SourceError("not_found", calendar_id)
        created = rec.get("created", 0)
        rec = {**_pick(rec, CALENDAR_FIELDS), **_pick(fields, CALENDAR_FIELDS)}
        self.records.put("cal/" + calendar_id, dict(rec, created=created))
        return dict(rec, id=calendar_id, writable=True)

    def remove_calendar(self, calendar_id: str) -> None:
        if self.records.get("cal/" + calendar_id) is None:
            raise SourceError("not_found", calendar_id)
        for eid, ev in self._live("ev/").items():
            if ev.get("calendar") == calendar_id:
                self.records.delete("ev/" + eid)
        self.records.delete("cal/" + calendar_id)

    def events(self, calendar_id, start, end) -> list:
        return [dict(_pick(v, EVENT_FIELDS), id=k, calendar=calendar_id)
                for k, v in self._live("ev/").items() if v.get("calendar") == calendar_id]

    def add_event(self, calendar_id: str, event: dict) -> dict:
        if self.records.get("cal/" + calendar_id) is None:
            raise SourceError("not_found", calendar_id)
        eid = new_id()
        rec = dict(_pick(event, EVENT_FIELDS), calendar=calendar_id)
        self.records.put("ev/" + eid, rec)
        return dict(_pick(rec, EVENT_FIELDS), id=eid, calendar=calendar_id)

    def update_event(self, event_id: str, fields: dict) -> dict:
        rec = self.records.get("ev/" + event_id)
        if rec is None:
            raise SourceError("not_found", event_id)
        rec = {**rec, **_pick(fields, EVENT_FIELDS)}
        rec.pop("t", None)
        self.records.put("ev/" + event_id, rec)
        return dict(_pick(rec, EVENT_FIELDS), id=event_id, calendar=rec["calendar"])

    def remove_event(self, event_id: str) -> None:
        if self.records.get("ev/" + event_id) is None:
            raise SourceError("not_found", event_id)
        self.records.delete("ev/" + event_id)

    # ---- lists -----------------------------------------------------------------
    def list_places(self) -> list:
        return [{"id": "", "title": self.display_name, "kind": "here"}]

    def lists(self) -> list:
        found = [(v.get("created", 0), {"id": k, "title": v.get("title", ""), "writable": True})
                 for k, v in self._live("list/").items()]
        return [x for _, x in sorted(found, key=lambda x: x[0])]

    def items(self, list_id: str) -> list:
        if self.records.get("list/" + list_id) is None:
            raise SourceError("not_found", list_id)
        found = [(v.get("created", 0), {"id": k, "text": v.get("text", ""), "done": bool(v.get("done"))})
                 for k, v in self._live(f"item/{list_id}/").items()]
        return [item for _, item in sorted(found, key=lambda x: x[0])]

    def add_list(self, title: str) -> dict:
        if not (title or "").strip():
            raise SourceError("invalid", "a list needs a title")
        lid = new_id()
        self.records.put("list/" + lid, {"title": title.strip(), "created": time.time()})
        return {"id": lid, "title": title.strip(), "writable": True}

    def remove_list(self, list_id: str) -> None:
        if self.records.get("list/" + list_id) is None:
            raise SourceError("not_found", list_id)
        for iid in self._live(f"item/{list_id}/"):
            self.records.delete(f"item/{list_id}/{iid}")
        self.records.delete("list/" + list_id)

    def add_item(self, list_id: str, text: str) -> dict:
        if self.records.get("list/" + list_id) is None:
            raise SourceError("not_found", list_id)
        if not (text or "").strip():
            raise SourceError("invalid", "an item needs a text")
        iid = new_id()
        self.records.put(f"item/{list_id}/{iid}",
                         {"text": text.strip(), "done": False, "created": time.time()})
        return {"id": iid, "text": text.strip(), "done": False}

    def update_item(self, list_id: str, item_id: str, **fields) -> dict:
        key = f"item/{list_id}/{item_id}"
        rec = self.records.get(key)
        if rec is None:
            raise SourceError("not_found", item_id)
        rec = dict(rec)
        rec.pop("t", None)
        if "done" in fields and fields["done"] is not None:
            rec["done"] = bool(fields["done"])
        if fields.get("text"):
            rec["text"] = str(fields["text"]).strip()
        self.records.put(key, rec)
        return {"id": item_id, "text": rec["text"], "done": rec["done"]}

    def remove_item(self, list_id: str, item_id: str) -> None:
        key = f"item/{list_id}/{item_id}"
        if self.records.get(key) is None:
            raise SourceError("not_found", item_id)
        self.records.delete(key)


def _pick(data: dict, fields) -> dict:
    return {k: data[k] for k in fields if k in data and data[k] is not None}
