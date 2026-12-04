"""The ``my`` source: your own calendars, schedules and lists, on every device of yours.

Kept with My Emkay's messages for skills (ovos-PHAL-plugin-sync):
``ovos.sync.set`` / ``ovos.sync.get`` in the namespace ``ovos-PHAL-plugin-calendar``,
one value per calendar, event, list and item, the newest change winning. A
removed one stays as removed (``"deleted": true``), so it doesn't come back
from a device that was offline. Without My Emkay in a group, sync still
remembers on the one device; without the sync plugin at all, the records are
only in this source's own file (which is also its copy while sync is away).

Keys: ``cal/<id>``, ``ev/<id>``, ``list/<id>``, ``item/<list id>/<id>``.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from .source import CalendarSource, SourceError

NS = "ovos-PHAL-plugin-calendar"
PROBE_EVERY = 60                 # seconds between asks for sync when it didn't answer

EVENT_FIELDS = ("title", "start", "end", "all_day", "where", "person", "repeat", "notes")
CALENDAR_FIELDS = ("title", "kind", "person", "cycle_weeks", "starts", "ends")

DEFAULT_TITLES = {"da": "Min kalender", "en": "My calendar", "de": "Mein Kalender",
                  "sv": "Min kalender", "nb": "Min kalender", "nl": "Mijn agenda",
                  "fr": "Mon agenda", "es": "Mi calendario", "it": "Il mio calendario",
                  "pt": "O meu calendário", "pl": "Mój kalendarz", "fi": "Oma kalenteri"}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


class Records:
    """The records, in a file here and - when ovos-PHAL-plugin-sync answers - in My Emkay."""

    def __init__(self, folder: Optional[Path], bus=None, timeout: float = 2.0,
                 on_change: Optional[Callable[[set], None]] = None):
        self.file = Path(folder) / "my.json" if folder else None
        self.bus = bus
        self.timeout = timeout
        self.on_change = on_change
        self.lock = threading.RLock()
        self.data: dict = self._load()
        self.synced = False
        self.last_probe = 0.0
        if bus is not None:
            bus.on("ovos.sync.changed", self._sync_changed)
            self.probe()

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

    def _send(self, key: str, value: dict) -> None:
        from ovos_bus_client.message import Message
        self.bus.emit(Message("ovos.sync.set", {"ns": NS, "key": key, "value": value}))

    def probe(self) -> bool:
        """Ask My Emkay for the records; give it what is newer here. True when it answered."""
        if self.bus is None:
            return False
        from ovos_bus_client.message import Message
        self.last_probe = time.time()
        reply = self.bus.wait_for_response(Message("ovos.sync.get", {"ns": NS}),
                                           "ovos.sync.get.response", self.timeout)
        if reply is None or not isinstance(reply.data.get("values"), dict):
            return False
        with self.lock:
            theirs = {k: v for k, v in reply.data["values"].items() if isinstance(v, dict)}
            for key, mine in self.data.items():
                if mine.get("t", 0) > (theirs.get(key) or {}).get("t", 0):
                    self._send(key, mine)
                    theirs[key] = mine
            changed = {k for k in set(theirs) | set(self.data) if theirs.get(k) != self.data.get(k)}
            self.data = theirs
            self.synced = True
            self._save()
        if changed and self.on_change:
            self.on_change(changed)
        return True

    def _sync_changed(self, message) -> None:
        if NS in (message.data.get("ns") or []):
            self.probe()

    def _maybe_probe(self) -> None:
        if self.bus is not None and not self.synced and time.time() - self.last_probe > PROBE_EVERY:
            self.probe()

    def all(self) -> dict:
        self._maybe_probe()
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
        if self.synced:
            self._send(key, value)
        else:
            self._maybe_probe()
        return value

    def delete(self, key: str) -> None:
        self.put(key, {"deleted": True})


class MySource(CalendarSource):
    name = "my"
    display_name = "My Emkay"
    lists_too = True

    def __init__(self, config=None, secrets=None, state_dir=None, bus=None,
                 on_change: Optional[Callable[[set], None]] = None):
        super().__init__(config, secrets, state_dir, bus)
        self.records = Records(self.state_dir, bus, float(self.config.get("sync_timeout", 2)),
                               on_change)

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
