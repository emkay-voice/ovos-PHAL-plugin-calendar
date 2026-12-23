"""ovos-PHAL-plugin-calendar: one calendar and one set of lists for OpenVoiceOS.

The manager. It loads the sources - ``my`` (yours, kept on this device) and
``alerts`` (what ovos-skill-alerts holds) built in, others through the entry
point group ``opm.calendar``, where a plugin may also take a built-in one's
place (ovos-calendar-plugin-sync makes ``my`` follow you to your other
devices) - merges them, and speaks the ``ovos.calendar.*`` / ``ovos.lists.*``
contract on the bus.
SPEC.md is the contract; this is the first implementation of it.

Configuration, in mycroft.conf:

    "PHAL": {
      "ovos-PHAL-plugin-calendar": {
        "sources": {                  # per source: its settings, plus "enabled"
          "alerts": {"enabled": true},
          "ics": {"calendars": [{"title": "Skolen", "url": "https://..."}]}
        },
        "default_calendar": "",       # a calendar id; else the first of yours
        "default_list": "",           # the shopping list's id; else found by its name
        "is_house": false,            # this is the house: what is kept here is everyone's
        "poll": 300                   # seconds between asking sources what changed
      }
    }

What the control panel sets (sources, the default calendar) is kept in the
plugin's own folder and goes over mycroft.conf's; secrets are kept there too
and never answered.
"""
from __future__ import annotations

import json
import threading
from importlib.metadata import entry_points
from pathlib import Path
from typing import Optional

from ovos_bus_client.message import Message
from ovos_plugin_manager.phal import PHALPlugin
from ovos_utils.log import LOG

from .alerts import AlertsSource
from .house import HouseSource
from .manager import Manager
from .my import MySource
from .panel import Panel
from .source import ENTRY_POINT_GROUP, CalendarSource, SourceError

PLUGIN = "ovos-PHAL-plugin-calendar"
BUILT_IN = {"my": MySource, "alerts": AlertsSource, "house": HouseSource}

__all__ = ["CalendarPlugin", "CalendarSource", "SourceError", "Manager", "ENTRY_POINT_GROUP"]


def find_sources() -> dict[str, type]:
    """Installed source classes by entry point name."""
    found = {}
    for ep in entry_points(group=ENTRY_POINT_GROUP):
        try:
            found[ep.name] = ep.load()
        except Exception as e:      # a broken source must not stop the others
            LOG.error(f"{PLUGIN}: could not load source {ep.name}: {e}")
    return found


def _phal_installed(name: str) -> bool:
    try:
        return any(ep.name == name for ep in entry_points(group="opm.phal"))
    except Exception:
        return False


def data_folder(config: dict) -> Path:
    if config.get("data_dir"):
        return Path(config["data_dir"]).expanduser()
    try:
        from ovos_utils.xdg_utils import xdg_data_home
        return Path(xdg_data_home()) / PLUGIN
    except Exception:
        return Path.home() / ".local" / "share" / PLUGIN


def _lang(config: dict) -> str:
    if config.get("lang"):
        return config["lang"]
    try:
        from ovos_config import Configuration
        return Configuration().get("lang", "en-us")
    except Exception:
        return "en-us"


class CalendarPlugin(PHALPlugin):
    def __init__(self, bus=None, config=None, sources: Optional[dict[str, CalendarSource]] = None):
        super().__init__(bus=bus, name=PLUGIN, config=config)
        self.folder = data_folder(self.config)
        self.lock = threading.RLock()
        self.status: dict[str, str] = {}
        self.local = self._read_json("settings.json")
        self.secrets = self._read_json("secrets.json")
        self.manager = Manager({}, self._setting("default_calendar", ""), _lang(self.config),
                               self._setting("default_list", ""), bool(self.config.get("is_house")))
        self.manager.sources = sources if sources is not None else self._make_sources()
        self.stopping = threading.Event()

        handlers = {
            "ovos.calendar.calendars.get": self.handle_calendars,
            "ovos.calendar.calendar.add": self.handle_calendar_add,
            "ovos.calendar.calendar.update": self.handle_calendar_update,
            "ovos.calendar.calendar.remove": self.handle_calendar_remove,
            "ovos.calendar.events.get": self.handle_events,
            "ovos.calendar.event.add": self.handle_event_add,
            "ovos.calendar.event.update": self.handle_event_update,
            "ovos.calendar.event.remove": self.handle_event_remove,
            "ovos.lists.get": self.handle_lists,
            "ovos.lists.items.get": self.handle_items,
            "ovos.lists.item.add": self.handle_item_add,
            "ovos.lists.item.update": self.handle_item_update,
            "ovos.lists.item.remove": self.handle_item_remove,
            "ovos.lists.add": self.handle_list_add,
            "ovos.lists.remove": self.handle_list_remove,
            "ovos.lists.default.set": self.handle_list_default_set,
            "ovos.calendar.sources.get": self.handle_sources,
            "ovos.calendar.source.update": self.handle_source_update,
            "ovos.calendar.default.set": self.handle_default_set,
        }
        for msg_type, handler in handlers.items():
            self.bus.on(msg_type, self._safe(msg_type, handler))

        # the control panel's page (controlpanel.json); never lent
        self.panel = Panel(self)
        page = {
            "status": lambda d: self.panel.status(),
            "calendars": lambda d: self.panel.calendars(),
            "options.schedules": lambda d: self.panel.schedule_options(),
            "entries": lambda d: self.panel.entries(),
            "addresses": lambda d: self.panel.addresses(),
            "ics": lambda d: self.panel.ics(),
            "caldav": lambda d: self.panel.caldav(),
            "homeassistant": lambda d: self.panel.homeassistant(),
            "sources": lambda d: self.panel.sources(),
            "shopping": lambda d: self.panel.shopping(),
            "options.lists": lambda d: self.panel.list_options(),
            "shopping.save": self.panel.shopping_save,
            "blank": lambda d: {},
            "calendar.add": self.panel.calendar_add,
            "calendar.rename": self.panel.calendar_rename,
            "calendar.remove": self.panel.calendar_remove,
            "calendar.default": self.panel.calendar_default,
            "entry.add": self.panel.entry_add,
            "entry.remove": self.panel.entry_remove,
            "address.add": self.panel.address_add,
            "address.remove": self.panel.address_remove,
            "caldav.save": self.panel.caldav_save,
            "homeassistant.save": self.panel.homeassistant_save,
            "source.enable": lambda d: self.panel.source_enabled(d.get("name", ""), True),
            "source.disable": lambda d: self.panel.source_enabled(d.get("name", ""), False),
        }
        for name, handler in page.items():
            self.bus.on("ovos.calendar.panel." + name, self._safe_panel(handler))

        self.poller = None
        self._start_polling()

    # ---- settings and sources ------------------------------------------------------
    def _read_json(self, name: str) -> dict:
        try:
            return json.loads((self.folder / name).read_text())
        except (OSError, ValueError):
            return {}

    def _write_json(self, name: str, data: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        tmp.replace(path)
        if name == "secrets.json":
            path.chmod(0o600)

    def _setting(self, key: str, default=None):
        return self.local.get(key, self.config.get(key, default))

    def _source_config(self, name: str) -> dict:
        conf = dict(self.config.get("sources", {}).get(name, {}))
        conf.update(self.local.get("sources", {}).get(name, {}))
        return conf

    def _make_sources(self) -> dict[str, CalendarSource]:
        classes = self._installed()
        made = {}
        for ep_name, cls in classes.items():
            name = getattr(cls, "name", "") or ep_name
            if self._source_config(name).get("enabled", True) is False and name != "my":
                self.status[name] = "off"
                continue
            needs = getattr(cls, "needs", "")
            if needs and "enabled" not in self._source_config(name) and not _phal_installed(needs):
                continue
            src = self._start(name, cls)
            if src is not None:
                made[name] = src
        return made

    @staticmethod
    def _installed() -> dict[str, type]:
        """Built in, then the installed plugins - one may take a built-in one's place."""
        found = dict(BUILT_IN)
        for ep_name, cls in find_sources().items():
            found[getattr(cls, "name", "") or ep_name] = cls
        return found

    def _start(self, name: str, cls) -> Optional[CalendarSource]:
        conf = self._source_config(name)
        try:
            src = cls(conf, self.secrets.get(name, {}), self.folder / name, self.bus)
            src.on_changed = self._source_changed
            self.status[name] = "ok"
            return src
        except Exception as e:
            self.status[name] = "error"
            LOG.error(f"{PLUGIN}: source {name} failed to start: {e}")
            return None

    # ---- changes -----------------------------------------------------------------
    def _source_changed(self, name: str, cals: set, lists: set) -> None:
        """A source says something changed (at a service, or on another device of yours)."""
        self._changed({f"{name}:{i}" for i in cals}, {f"{name}:{i}" for i in lists})

    def _changed(self, cal_ids=(), list_ids=()) -> None:
        if cal_ids:
            self.bus.emit(Message("ovos.calendar.changed", {"ids": sorted(cal_ids)}))
        if list_ids:
            self.bus.emit(Message("ovos.lists.changed", {"ids": sorted(list_ids)}))

    def _start_polling(self) -> None:
        """Ask the plugin sources what changed, every so often - only when there
        are any (my, alerts and house say so themselves), and only where threads
        are (an OVOS in a browser, Pyodide, has none: there they say it when asked)."""
        if self.poller is not None or not any(n not in BUILT_IN for n in self.manager.sources):
            return
        try:
            self.poller = threading.Thread(target=self._poll_loop, name=PLUGIN, daemon=True)
            self.poller.start()
        except RuntimeError as e:
            self.poller = None
            LOG.info(f"{PLUGIN}: no polling here ({e})")

    def _poll_loop(self) -> None:
        every = float(self._setting("poll", 300))
        while not self.stopping.wait(every):
            for name, src in list(self.manager.sources.items()):
                if name in BUILT_IN:
                    continue
                try:
                    ids = [f"{name}:{i}" for i in src.poll()]
                except Exception as e:
                    LOG.debug(f"{PLUGIN}: {name} poll failed: {e}")
                    continue
                if ids:
                    self._changed(ids, ids if src.lists_too else ())

    # ---- bus ---------------------------------------------------------------------
    def _safe(self, msg_type, handler):
        def run(message: Message):
            if (message.context or {}).get("peers_borrow"):
                return              # for the house that lends it (peers), not for this manager
            try:
                with self.lock:
                    data = handler(message)
            except SourceError as e:
                data = {"ok": False, "error": {"code": e.code, "message": str(e), **e.data}}
            except Exception as e:
                LOG.exception(f"{PLUGIN}: {msg_type} failed")
                data = {"ok": False, "error": {"code": "error", "message": str(e)}}
            if data is not None:
                data.setdefault("ok", True)
                self.bus.emit(message.response(data))
        return run

    def _safe_panel(self, handler):
        """The panel shows an error as a page label (calendar.err.*) or the text as it is."""
        def run(message: Message):
            try:
                with self.lock:
                    data = handler(dict(message.data or {}))
            except SourceError as e:
                text = str(e)
                data = {"error": text if text.startswith("calendar.") else f"calendar.err.{e.code}"}
            except Exception as e:
                LOG.exception(f"{PLUGIN}: {message.msg_type} failed")
                data = {"error": str(e)}
            self.bus.emit(message.response(data))
        return run

    # calendars
    def handle_calendars(self, message):
        return {"calendars": self.manager.calendars(), "default": self._default_or_none()}

    def _default_or_none(self) -> Optional[str]:
        try:
            return self.manager.default()
        except SourceError:
            return None

    def handle_calendar_add(self, message):
        cal = self.manager.add_calendar(dict(message.data))
        self._changed({cal["id"]})
        return {"calendar": cal}

    def handle_calendar_update(self, message):
        cal = self.manager.update_calendar(message.data.get("id", ""), dict(message.data))
        self._changed({cal["id"]})
        return {"calendar": cal}

    def handle_calendar_remove(self, message):
        cid = message.data.get("id", "")
        self.manager.remove_calendar(cid)
        self._changed({cid})
        return {}

    # events
    def handle_events(self, message):
        d = message.data
        if not d.get("start") or not d.get("end"):
            raise SourceError("invalid", "start and end are needed")
        cals = d.get("calendars")
        if isinstance(cals, str):
            cals = [cals]
        return {"events": self.manager.events(d["start"], d["end"], cals, d.get("person"), d.get("owner"))}

    def handle_event_add(self, message):
        ev = self.manager.add_event(dict(message.data))
        self._changed({ev["calendar"]})
        return {"event": ev}

    def handle_event_update(self, message):
        ev = self.manager.update_event(message.data.get("id", ""), dict(message.data))
        self._changed({ev["calendar"]})
        return {"event": ev}

    def handle_event_remove(self, message):
        eid = message.data.get("id", "")
        self.manager.remove_event(eid)
        self._changed({eid})
        return {}

    # lists
    def handle_lists(self, message):
        found, away, _ = self.manager._ask_lists()
        return {"lists": found, "places": self.manager.list_places(), "away": away,
                "default": self.manager.default_list}

    def handle_items(self, message):
        d = message.data
        li, items = self.manager.items(d.get("list", ""), ask=bool(d.get("ask")), default=bool(d.get("default")),
                                       names=d.get("names") or ())
        return {"list": li, "items": items}

    def handle_item_add(self, message):
        li, item = self.manager.add_item(message.data.get("list", ""), message.data.get("text", ""))
        self._changed(list_ids={li["id"]})
        return {"list": li, "item": item}

    def handle_item_update(self, message):
        d = message.data
        fields = {k: d[k] for k in ("done", "text") if k in d}
        if "text" in fields and not d.get("id"):        # found by its text: not a new text
            fields.pop("text")
        li, item = self.manager.update_item(d.get("list", ""), d.get("id", ""), d.get("said") or d.get("text", ""),
                                            **fields)
        self._changed(list_ids={li["id"]})
        return {"list": li, "item": item}

    def handle_item_remove(self, message):
        d = message.data
        li, item = self.manager.remove_item(d.get("list", ""), d.get("id", ""), d.get("said") or d.get("text", ""))
        self._changed(list_ids={li["id"]})
        return {"list": li, "item": item}

    def handle_list_add(self, message):
        li = self.manager.add_list(message.data.get("title", ""), message.data.get("source") or "")
        self._changed(list_ids={li["id"]})
        return {"list": li}

    def handle_list_default_set(self, message):
        return {"default": self.set_default_list(message.data.get("list", ""))}

    def set_default_list(self, ref: str) -> str:
        """The shopping list; "" forgets it, so it is found by its name (or asked about) again."""
        lid = self.manager.find_list(ref)["id"] if ref else ""
        self.local["default_list"] = lid
        self.manager.default_list = lid
        self._write_json("settings.json", self.local)
        return lid

    def handle_list_remove(self, message):
        li = self.manager.remove_list(message.data.get("list", ""))
        self._changed(list_ids={li["id"]})
        return {"list": li}

    # administration (the control panel; never lent)
    def handle_sources(self, message):
        return {"sources": self.sources_list(), "default_calendar": self._default_or_none()}

    def sources_list(self) -> list:
        out = []
        for name, cls in sorted(self._installed().items()):
            out.append({"name": name, "display_name": getattr(cls, "display_name", "") or name,
                        "enabled": name in self.manager.sources, "status": self.status.get(name, "off"),
                        "built_in": BUILT_IN.get(name) is cls, "config": self._source_config(name),
                        "has_secrets": bool(self.secrets.get(name))})
        return out

    def handle_source_update(self, message):
        self.update_source(dict(message.data))
        return self.handle_sources(message)

    def update_source(self, d: dict) -> None:
        """Turn a source on or off, or give it settings or secrets; it is started again with them."""
        name = d.get("name", "")
        cls = self._installed().get(name)
        if cls is None:
            raise SourceError("not_found", name)
        conf = self.local.setdefault("sources", {}).setdefault(name, {})
        if isinstance(d.get("config"), dict):
            conf.update(d["config"])
        if "enabled" in d and name != "my":
            conf["enabled"] = bool(d["enabled"])
        self._write_json("settings.json", self.local)
        if isinstance(d.get("secrets"), dict):
            self.secrets[name] = d["secrets"]
            self._write_json("secrets.json", self.secrets)
        old = self.manager.sources.pop(name, None)
        if old is not None:
            try:
                old.shutdown()
            except Exception:
                pass
        if self._source_config(name).get("enabled", True) is not False or name == "my":
            src = self._start(name, cls)
            if src is not None:
                self.manager.sources[name] = src
                self._start_polling()
        else:
            self.status[name] = "off"
        self._changed({f"{name}:*"}, {f"{name}:*"})

    def handle_default_set(self, message):
        self.set_default(message.data.get("calendar", ""))
        return {"default_calendar": self._default_or_none()}

    def set_default(self, cid: str) -> None:
        if cid:
            cal = self.manager.find_calendar(cid)
            if not cal.get("writable"):
                raise SourceError("read_only", cal["id"])
            cid = cal["id"]
        self.local["default_calendar"] = cid
        self.manager.default_calendar = cid
        self._write_json("settings.json", self.local)

    def shutdown(self):
        self.stopping.set()
        for src in self.manager.sources.values():
            try:
                src.shutdown()
            except Exception:
                pass
        super().shutdown()
