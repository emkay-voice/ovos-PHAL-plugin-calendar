"""The house as one more source: the device's own calendar and the family's, as one answer."""
from datetime import datetime
from zoneinfo import ZoneInfo

from ovos_bus_client.message import Message

from conftest import FakeBus
from ovos_phal_plugin_calendar.house import HouseSource

CPH = ZoneInfo("Europe/Copenhagen")


def day(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=CPH).isoformat()


class FakePeers:
    """What ovos-PHAL-plugin-peers does for an alongside offer: a request marked
    context.peers_borrow goes to the house's bus without the mark, and its answer
    comes back with context.peers.from. Without a house: not_borrowed at once."""

    TYPES = ("ovos.calendar.calendars.get", "ovos.calendar.events.get", "ovos.calendar.event.add",
             "ovos.calendar.event.remove", "ovos.lists.get", "ovos.lists.items.get", "ovos.lists.item.add",
             "ovos.lists.item.remove", "ovos.lists.add")

    def __init__(self, bus, house_bus=None):
        self.bus, self.house_bus = bus, house_bus
        for t in self.TYPES:
            bus.on(t, self.forward)
        if house_bus is not None:
            for t in ("ovos.calendar.changed", "ovos.lists.changed"):
                house_bus.on(t, self.event)

    def forward(self, m):
        if not (m.context or {}).get("peers_borrow"):
            return
        if self.house_bus is None:
            r = m.reply(m.msg_type + ".response.borrowed",
                        {"ok": False, "error": {"code": "not_borrowed", "message": ""}})
            r.context["peers"] = {"from": None}
            return self.bus.emit(r)
        ctx = {k: v for k, v in m.context.items() if k != "peers_borrow"}
        ctx["peers"] = {"from": "tab", "request": "r1"}
        answer = self.house_bus.wait_for_response(Message(m.msg_type, m.data, ctx), m.msg_type + ".response", 2)
        r = m.reply(m.msg_type + ".response.borrowed", answer.data)
        r.context["peers"] = {"from": "house"}
        self.bus.emit(r)

    def event(self, m):
        if not (m.context or {}).get("peers"):
            self.bus.emit(Message(m.msg_type, m.data, {"peers": {"from": "house"}}))


def test_one_answer_from_yours_and_the_familys(plugin, tmp_path, monkeypatch):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)      # peers is there
    house_bus, tab_bus = FakeBus(), FakeBus()
    plugin(folder=tmp_path / "house", on_bus=house_bus)
    house_bus.ask("ovos.calendar.calendar.add", {"title": "Familien"})
    house_bus.ask("ovos.calendar.event.add", {"title": "Emils fodbold", "start": day(2026, 12, 5, 16),
                                              "repeat": "FREQ=WEEKLY"})
    house_bus.ask("ovos.lists.add", {"title": "Indkøb"})
    FakePeers(tab_bus, house_bus)
    tab = plugin(folder=tmp_path / "tab", on_bus=tab_bus)
    assert isinstance(tab.manager.sources["house"], HouseSource)
    tab_bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 5, 10)})
    tab_bus.ask("ovos.lists.add", {"title": "Ønsker"})

    got = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})["events"]
    assert [(e["title"], e["owner"]) for e in got] == [("Tandlæge", "me"), ("Emils fodbold", "house")]
    assert got[1]["calendar_title"] == "Familien" and got[1]["recurring"]
    two = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 13)})["events"]
    assert [e["title"] for e in two].count("Emils fodbold") == 2           # occurrences, not again
    # by owner
    fam = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6),
                                                   "owner": "house"})["events"]
    assert [e["title"] for e in fam] == ["Emils fodbold"]

    # the shopping list is the house's, shared by the family
    tab_bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"})
    assert [i["text"] for i in house_bus.ask("ovos.lists.items.get", {"list": "indkøb"})["items"]] == ["mælk"]
    titles = {li["title"]: li["owner"] for li in tab_bus.ask("ovos.lists.get")["lists"]}
    assert titles == {"Ønsker": "me", "Indkøb": "house"}
    # the house said something changed: so does the device, with its own ids
    assert any(i.startswith("house:") for m in tab_bus.all("ovos.lists.changed") for i in m.data["ids"])

    # put in the family calendar by name
    ev = tab_bus.ask("ovos.calendar.event.add", {"calendar": "familien", "title": "Juletræ",
                                                 "start": "2026-12-12"})["event"]
    assert ev["owner"] == "house" and ev["id"].startswith("house:")
    assert any(e["title"] == "Juletræ" for e in house_bus.ask(
        "ovos.calendar.events.get", {"start": "2026-12-12", "end": "2026-12-13"})["events"])


def test_without_a_house_nothing_waits(plugin, tmp_path, monkeypatch):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    bus = FakeBus()
    FakePeers(bus)                                                     # peers, but no house lends
    plugin(folder=tmp_path, on_bus=bus)
    bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 5, 10)})
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})["events"]
    assert [e["title"] for e in got] == ["Tandlæge"]


def test_no_house_source_without_peers(plugin, monkeypatch):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: False)
    p = plugin()
    assert "house" not in p.manager.sources


def test_a_marked_request_is_not_this_managers(plugin, bus):
    plugin()
    got = bus.wait_for_response(Message("ovos.lists.get", {}, {"peers_borrow": True}), "ovos.lists.get.response")
    assert got is None


def test_with_the_real_peers(plugin, tmp_path, monkeypatch):
    """The same, through ovos-PHAL-plugin-peers' own exchange over a loopback link."""
    import pytest
    peers = pytest.importorskip("ovos_phal_plugin_peers")
    from ovos_phal_plugin_peers import offers as O
    from ovos_phal_plugin_peers.exchange import Exchange
    from ovos_phal_plugin_peers.link import loopback
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    house_bus, tab_bus = FakeBus(), FakeBus()
    plugin(folder=tmp_path / "house", on_bus=house_bus)
    house_bus.ask("ovos.calendar.calendar.add", {"title": "Familien"})
    house_bus.ask("ovos.calendar.event.add", {"title": "Emils fodbold", "start": day(2026, 12, 5, 16)})
    pi = Exchange(house_bus, "pi", "Huset", offers={"ovos.calendar": O.clean("ovos.calendar"),
                                                     "ovos.lists": O.clean("ovos.lists")})
    tab = Exchange(tab_bus, "tab", "Emkay", kind="browser", timeout=2,
                   has_locally=lambda ns: ns in ("ovos.calendar", "ovos.lists"))
    plugin(folder=tmp_path / "tab", on_bus=tab_bus)
    a, b = loopback("tab", "pi")
    pi.add_link(b)
    tab.add_link(a)
    try:
        assert "ovos.calendar" in tab.alongside
        tab_bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 5, 10)})
        got = tab_bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 5), "end": day(2026, 12, 6)})
        assert [(e["title"], e["owner"]) for e in got["events"]] == [("Tandlæge", "me"), ("Emils fodbold", "house")]
        assert "peers" not in got.get("context", {})
    finally:
        pi.close()
        tab.close()
