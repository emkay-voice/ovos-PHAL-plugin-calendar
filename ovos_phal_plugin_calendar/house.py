"""The ``house`` source: the family's calendars and lists, lent by the house.

A device with a manager of its own still wants the house's: this source asks
the contract with the mark ``context.peers_borrow: true``, which
ovos-PHAL-plugin-peers sends to the house that lends ``ovos.calendar`` and
``ovos.lists`` alongside (peers' SPEC.md 2.3) - and nothing here answers. The
answers are the house's manager's: its calendars, its events as occurrences,
its lists, on ``<request>.response.borrowed``. Nobody lending: peers says so
at once (``not_borrowed``), and the source is quiet for a minute.

Ids are the house's own ids (``my:3f2a``), so on this device ``house:my:3f2a``.
"""
from __future__ import annotations

import time

from .source import CalendarSource, SourceError

TIMEOUT = 6                     # the house may be waiting for a service of its own
AWAY_SECONDS = 60
CACHE_SECONDS = 3


class HouseSource(CalendarSource):
    name = "house"
    display_name = "The house"
    owner = "house"
    lists_too = True
    needs = "ovos-PHAL-plugin-peers"     # only started where peers is (else nobody could lend)

    def __init__(self, config=None, secrets=None, state_dir=None, bus=None):
        super().__init__(config, secrets, state_dir, bus)
        self.timeout = float(self.config.get("timeout", TIMEOUT))
        self._away_until = 0.0
        self._away_code = "not_connected"
        self._met = False                 # a house has answered: only then can it be away
        self._cache: dict = {}
        if bus is not None:
            # the house's changes, as peers puts them on this bus (context.peers.from)
            bus.on("ovos.calendar.changed", self._house_changed_cal)
            bus.on("ovos.lists.changed", self._house_changed_lists)

    # ---- asking the house ------------------------------------------------------------
    def _ask(self, msg_type: str, data: dict, cache: bool = False) -> dict:
        if self.bus is None or time.time() < self._away_until:
            raise SourceError(self._away_code, "the house")
        key = (msg_type, repr(sorted(data.items())))
        if cache and key in self._cache and time.time() - self._cache[key][0] < CACHE_SECONDS:
            return self._cache[key][1]
        from ovos_bus_client.message import Message
        # peers answers a marked request on <type>.response.borrowed, never where a skill waits
        reply = self.bus.wait_for_response(Message(msg_type, data, {"peers_borrow": True}),
                                           msg_type + ".response.borrowed", self.timeout)
        if reply is None:
            # silence: the house is away - or peers is installed but nobody runs it here
            self._away_code = "source_unavailable" if self._met else "not_connected"
            self._away_until = time.time() + AWAY_SECONDS
            raise SourceError(self._away_code, "the house didn't answer")
        got = reply.data or {}
        if got.get("ok") is False:
            code = (got.get("error") or {}).get("code", "")
            if code in ("not_borrowed", "peer_unavailable", "peer_timeout"):
                # nobody lends: there is no house here - else there is one, but it is away
                self._away_code = "not_connected" if code == "not_borrowed" else "source_unavailable"
                self._away_until = time.time() + AWAY_SECONDS
                raise SourceError(self._away_code, code)
            self._met = True
            if code == "not_allowed":
                raise SourceError("read_only", "the house doesn't allow it")
            raise SourceError(code if code in ("not_found", "invalid", "read_only") else "source_unavailable",
                              (got.get("error") or {}).get("message", ""),
                              **{k: v for k, v in (got.get("error") or {}).items() if k == "away"})
        self._met = True
        if cache:
            self._cache[key] = (time.time(), got)
        else:
            self._cache.clear()                      # it changed something: ask again next time
        return got

    def _house_changed_cal(self, message):
        if ((message.context or {}).get("peers") or {}).get("from"):
            self._cache.clear()
            self._away_until = 0.0
            self.changed([str(i) for i in message.data.get("ids") or []], ())

    def _house_changed_lists(self, message):
        if ((message.context or {}).get("peers") or {}).get("from"):
            self._cache.clear()
            self._away_until = 0.0
            self.changed((), [str(i) for i in message.data.get("ids") or []])

    # ---- calendars ---------------------------------------------------------------------
    def calendars(self) -> list:
        got = self._ask("ovos.calendar.calendars.get", {}, cache=True)
        keep = ("id", "title", "kind", "writable", "person", "cycle_weeks", "starts", "ends")
        return [{k: c.get(k) for k in keep if k in c} for c in got.get("calendars", [])]

    def events(self, calendar_id, start, end) -> list:
        got = self._ask("ovos.calendar.events.get", {"start": start.isoformat(), "end": end.isoformat()},
                        cache=True)
        out = []
        for ev in got.get("events", []):
            if ev.get("calendar") != calendar_id:
                continue
            ev = {k: v for k, v in ev.items()
                  if k not in ("repeat", "calendar_title", "owner", "kind")}   # occurrences already
            out.append(ev)
        return out

    def add_event(self, calendar_id: str, event: dict) -> dict:
        got = self._ask("ovos.calendar.event.add", dict(event, calendar=calendar_id))
        return got["event"]

    def update_event(self, event_id: str, fields: dict) -> dict:
        return self._ask("ovos.calendar.event.update", dict(fields, id=event_id))["event"]

    def remove_event(self, event_id: str) -> None:
        self._ask("ovos.calendar.event.remove", {"id": event_id})

    # ---- lists -------------------------------------------------------------------------
    def lists(self) -> list:
        got = self._ask("ovos.lists.get", {}, cache=True)
        return [{"id": li["id"], "title": li.get("title", ""), "writable": li.get("writable", True),
                 "where": li.get("where") or self.display_name, "where_kind": li.get("where_kind") or "house"}
                for li in got.get("lists", [])]

    def list_places(self) -> list:
        """The house's own places; a house from before it told them keeps lists itself."""
        got = self._ask("ovos.lists.get", {}, cache=True)
        return got.get("places") or [{"id": "my", "title": self.display_name, "kind": "house"}]

    def away(self) -> list:
        try:
            return list(self._ask("ovos.lists.get", {}, cache=True).get("away") or [])
        except SourceError:
            return []

    def items(self, list_id: str) -> list:
        got = self._ask("ovos.lists.items.get", {"list": list_id}, cache=True)
        return [{"id": i["id"], "text": i.get("text", ""), "done": bool(i.get("done"))}
                for i in got.get("items", [])]

    def add_list(self, title: str, place: str = "") -> dict:
        li = self._ask("ovos.lists.add", {"title": title, **({"source": place} if place else {})})["list"]
        return {"id": li["id"], "title": li.get("title", title), "writable": True,
                "where": li.get("where") or self.display_name, "where_kind": li.get("where_kind") or "house"}

    def remove_list(self, list_id: str) -> None:
        self._ask("ovos.lists.remove", {"list": list_id})

    def add_item(self, list_id: str, text: str) -> dict:
        return self._ask("ovos.lists.item.add", {"list": list_id, "text": text})["item"]

    def update_item(self, list_id: str, item_id: str, **fields) -> dict:
        return self._ask("ovos.lists.item.update", dict(fields, list=list_id, id=item_id))["item"]

    def remove_item(self, list_id: str, item_id: str) -> None:
        self._ask("ovos.lists.item.remove", {"list": list_id, "id": item_id})
