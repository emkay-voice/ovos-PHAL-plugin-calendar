"""The package is installed (pip install -e .)."""
import json
import threading
from zoneinfo import ZoneInfo

import pytest
from ovos_bus_client.message import Message

from ovos_phal_plugin_calendar import times

times.set_zone(ZoneInfo("Europe/Copenhagen"))


class FakeBus:
    """Enough of a MessageBusClient: on/emit/wait_for_response, and a record of what was emitted."""

    def __init__(self):
        self.handlers = {}
        self.emitted = []
        self.lock = threading.Lock()

    def on(self, msg_type, handler):
        self.handlers.setdefault(msg_type, []).append(handler)

    def remove(self, msg_type, handler):
        if handler in self.handlers.get(msg_type, []):
            self.handlers[msg_type].remove(handler)

    def once(self, msg_type, handler):
        self.on(msg_type, handler)

    def emit(self, message):
        json.dumps(message.data)                 # what goes on the bus must be JSON
        with self.lock:
            self.emitted.append(message)
        for h in list(self.handlers.get(message.msg_type, [])):
            h(message)

    def wait_for_response(self, message, reply_type=None, timeout=3.0):
        reply_type = reply_type or message.msg_type + ".response"
        got = []
        handler = got.append
        self.on(reply_type, handler)
        self.emit(message)
        self.remove(reply_type, handler)
        return got[0] if got else None

    def ask(self, msg_type, data=None):
        return self.wait_for_response(Message(msg_type, data or {}), msg_type + ".response").data

    def all(self, msg_type):
        with self.lock:
            return [m for m in self.emitted if m.msg_type == msg_type]


class FakeSync:
    """ovos-PHAL-plugin-sync's values for skills: newest wins, per ns and key."""

    def __init__(self, bus):
        self.bus = bus
        self.values = {}
        self.on = True
        bus.on("ovos.sync.set", self.set)
        bus.on("ovos.sync.get", self.get)

    def set(self, m):
        if self.on:
            self.values.setdefault(m.data["ns"], {})[m.data["key"]] = m.data["value"]
            self.bus.emit(m.response({}))

    def get(self, m):
        if self.on:
            self.bus.emit(m.response({"values": dict(self.values.get(m.data["ns"], {}))}))


class FakeAlerts:
    """ovos-skill-alerts' get_alerts: ident -> the alert's data as a JSON string."""

    def __init__(self, bus, alerts=None):
        self.bus = bus
        self.alerts = alerts or {}
        bus.on("ovos.alerts.get_alerts", self.get)

    def get(self, m):
        self.bus.emit(m.response({i: json.dumps(a) for i, a in self.alerts.items()}))


@pytest.fixture
def bus():
    return FakeBus()


@pytest.fixture
def plugin(bus, tmp_path):
    from ovos_phal_plugin_calendar import CalendarPlugin

    def make(alerts=None, folder=None, on_bus=None):
        on_bus = on_bus or bus
        if alerts is not None:
            FakeAlerts(on_bus, alerts)
        conf = {"data_dir": str(folder or tmp_path), "lang": "da-dk", "poll": 3600}
        return CalendarPlugin(bus=on_bus, config=conf)
    return make
