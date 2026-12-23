"""Lists in several places: this device, the house, a service - which one, where, and what is away."""
import pytest
from ovos_bus_client.message import Message

from conftest import FakeBus
from ovos_phal_plugin_calendar.my import MySource
from ovos_phal_plugin_calendar.source import CalendarSource, SourceError
from test_house import FakePeers


class Service(CalendarSource):
    """A service with lists, one of them another's; it can be away."""
    name = "service"
    display_name = "Home Assistant"
    lists_too = True
    down = None

    def __init__(self, *lists):
        super().__init__()
        self.found = [dict(li) for li in lists]
        self.added = []

    def _up(self):
        if self.down:
            raise SourceError(self.down, "not now")

    def list_places(self):
        self._up()
        return [{"id": "", "title": "Home Assistant", "kind": "service"}]

    def lists(self):
        self._up()
        return self.found

    def items(self, list_id):
        self._up()
        return [{"id": t, "text": t, "done": False} for li, t in self.added if li == list_id]

    def add_item(self, list_id, text):
        self._up()
        self.added.append((list_id, text))
        return {"id": text, "text": text, "done": False}

    def add_list(self, title):
        self._up()
        self.found.append({"id": title.lower(), "title": title, "writable": True})
        return self.found[-1]


def li(title, **more):
    return dict({"id": title.lower(), "title": title, "writable": True}, **more)


@pytest.fixture
def house(plugin, bus):
    """A manager with its own lists and a service."""
    def make(*lists, **kw):
        p = plugin(**kw)
        service = Service(*lists)
        p.manager.sources["service"] = service
        return p, service
    return make


def test_where_a_list_can_be_made(house, bus):
    house()
    got = bus.ask("ovos.lists.get")
    assert [(p["id"], p["kind"]) for p in got["places"]] == [("my", "here"), ("service", "service")]
    assert got["places"][1]["title"] == "Home Assistant" and got["away"] == []
    made = bus.ask("ovos.lists.add", {"title": "Ønskeliste til Mathias", "source": "service"})["list"]
    assert (made["id"], made["where"], made["where_kind"]) == \
        ("service:ønskeliste til mathias", "Home Assistant", "service")
    # asked for there again: the same; on this device: one more, since a place was said
    assert bus.ask("ovos.lists.add", {"title": "ønskeliste til mathias", "source": "service"})["list"]["id"] == made["id"]
    mine = bus.ask("ovos.lists.add", {"title": "Ønskeliste til Mathias", "source": "my"})["list"]
    assert mine["source"] == "my" and mine["where_kind"] == "here"
    # with no place said, one that is there does, as before
    assert bus.ask("ovos.lists.add", {"title": "Ønskeliste til Mathias"})["ok"]
    assert len(bus.ask("ovos.lists.get")["lists"]) == 2


def test_the_house_calls_its_own_the_houses(plugin, bus):
    plugin().manager.is_house = True
    assert [p["kind"] for p in bus.ask("ovos.lists.get")["places"]] == ["house"]


def test_more_than_one_that_fits(house, bus):
    house(li("Ønskeliste til Mathias"), li("Ønskeliste til Sofie"), li("Gæster"))
    bus.ask("ovos.lists.add", {"title": "Gæster", "source": "my"})
    ask = lambda name: bus.ask("ovos.lists.items.get", {"list": name, "ask": True})
    error = ask("ønskelisten")["error"]
    assert error["code"] == "ambiguous"
    assert [x["title"] for x in error["lists"]] == ["Ønskeliste til Mathias", "Ønskeliste til Sofie"]
    assert ask("ønskelisten mathias")["list"]["title"] == "Ønskeliste til Mathias"
    assert ask("ønskeliste sofies")["list"]["title"] == "Ønskeliste til Sofie"
    assert {x["where_kind"] for x in ask("gæster")["error"]["lists"]} == {"here", "service"}
    # a skill that doesn't ask gets one, as before
    assert bus.ask("ovos.lists.items.get", {"list": "gæster"})["ok"]


def test_the_chosen_shopping_list(house, bus):
    p, service = house(li("Shopping List"))
    shop = {"list": "indkøb", "names": ["shopping"], "ask": True, "default": True}
    # the only one, by its other name
    assert bus.ask("ovos.lists.items.get", shop)["list"]["id"] == "service:shopping list"
    bus.ask("ovos.lists.add", {"title": "Indkøb", "source": "my"})
    service.found.append(li("Indkøbsliste"))
    # "Indkøb" and "Indkøbsliste" are both the shopping list
    assert len(bus.ask("ovos.lists.items.get", shop)["error"]["lists"]) == 2
    assert bus.ask("ovos.lists.default.set", {"list": "service:shopping list"})["default"] == "service:shopping list"
    assert bus.ask("ovos.lists.items.get", shop)["list"]["id"] == "service:shopping list"
    # away: said, never another list in its place
    service.down = "source_unavailable"
    error = bus.ask("ovos.lists.items.get", shop)["error"]
    assert error["code"] == "source_unavailable" and error["away"] == ["Home Assistant"]
    # removed: found by its name again
    service.down = None
    service.found = []
    assert bus.ask("ovos.lists.items.get", shop)["list"]["source"] == "my"
    assert bus.ask("ovos.lists.default.set", {"list": ""})["default"] == ""


def test_what_is_away_is_said(house, bus):
    p, service = house(li("Indkøb"))
    service.down = "source_unavailable"
    assert bus.ask("ovos.lists.get")["away"] == ["Home Assistant"]
    assert bus.ask("ovos.lists.items.get", {"list": "indkøb"})["error"]["away"] == ["Home Assistant"]
    # one never set up is no trouble
    service.down = "not_connected"
    assert bus.ask("ovos.lists.get")["away"] == []


def test_the_houses_places_on_a_device(plugin, tmp_path, monkeypatch):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    house_bus, tab_bus = FakeBus(), FakeBus()
    h = plugin(folder=tmp_path / "house", on_bus=house_bus)
    h.manager.is_house = True
    h.manager.sources.pop("house")              # as on Emkay Home: it borrows none
    service = h.manager.sources["service"] = Service(li("Bøger", where="Todoist"))
    FakePeers(tab_bus, house_bus)
    tab = plugin(folder=tmp_path / "tab", on_bus=tab_bus)
    got = tab_bus.ask("ovos.lists.get")
    assert [(p["id"], p["kind"]) for p in got["places"]] == \
        [("my", "here"), ("house:my", "house"), ("house:service", "service")]
    assert [(x["where"], x["where_kind"]) for x in got["lists"]] == [("Todoist", "service")]
    made = tab_bus.ask("ovos.lists.add", {"title": "Gaver", "source": "house:service"})["list"]
    assert made["id"] == "house:service:gaver" and made["where"] == "Home Assistant"
    assert service.found[-1]["title"] == "Gaver"
    # the house can't reach its Home Assistant: the device says so too
    service.down = "source_unavailable"
    tab.manager.sources["house"]._cache.clear()
    assert tab_bus.ask("ovos.lists.get")["away"] == ["Home Assistant"]
    assert tab_bus.ask("ovos.lists.items.get", {"list": made["id"]})["error"]["away"] == ["Home Assistant"]


def test_no_house_is_no_trouble(plugin, tmp_path, monkeypatch, bus):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    FakePeers(bus)
    plugin()
    for _ in range(2):                              # also while it is quiet about it
        got = bus.ask("ovos.lists.get")
        assert got["away"] == [] and [p["id"] for p in got["places"]] == ["my"]


def test_choosing_on_the_panel(house, bus):
    house(li("Indkøb"))
    bus.ask("ovos.lists.add", {"title": "Indkøb", "source": "my"})
    assert bus.ask("ovos.calendar.panel.shopping") == {"some": True, "list": "auto"}
    options = bus.ask("ovos.calendar.panel.options.lists")["items"]
    assert options[1] == {"value": "service:indkøb", "label": "Indkøb (Home Assistant)"}
    assert bus.ask("ovos.calendar.panel.shopping.save", {"list": "service:indkøb"})["ok"]
    assert bus.ask("ovos.calendar.panel.shopping")["list"] == "service:indkøb"
    assert bus.ask("ovos.calendar.panel.shopping.save", {"list": "auto"})["ok"]
    assert bus.ask("ovos.lists.get")["default"] == ""


def test_a_house_that_stops_answering_is_away_one_never_met_is_not(plugin, tmp_path, monkeypatch):
    import ovos_phal_plugin_calendar as cal
    monkeypatch.setattr(cal, "_phal_installed", lambda name: True)
    alone = FakeBus()
    plugin(folder=tmp_path / "alone", on_bus=alone)             # peers installed, but not running
    assert alone.ask("ovos.lists.get")["away"] == []
    house_bus, tab_bus = FakeBus(), FakeBus()
    h = plugin(folder=tmp_path / "house", on_bus=house_bus)
    h.manager.sources.pop("house")
    peers = FakePeers(tab_bus, house_bus)
    tab = plugin(folder=tmp_path / "tab", on_bus=tab_bus)
    assert tab_bus.ask("ovos.lists.get")["away"] == []
    for t in peers.TYPES:
        tab_bus.remove(t, peers.forward)
    tab.manager.sources["house"]._cache.clear()
    assert tab_bus.ask("ovos.lists.get")["away"] == ["The house"]
