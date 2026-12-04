from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ovos_bus_client.message import Message

from conftest import FakeBus, FakeSync

CPH = ZoneInfo("Europe/Copenhagen")


def day(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=CPH).isoformat()


# ---- calendars and events ----------------------------------------------------------

def test_an_event_without_a_calendar_goes_to_your_own(plugin, bus):
    plugin()
    r = bus.ask("ovos.calendar.event.add", {"title": "Tandlæge", "start": day(2026, 12, 8, 10),
                                              "end": day(2026, 12, 8, 11)})
    assert r["ok"] and r["event"]["calendar"].startswith("my:")
    assert r["event"]["calendar_title"] == "Min kalender" and r["event"]["owner"] == "me"
    cals = bus.ask("ovos.calendar.calendars.get")
    assert [c["title"] for c in cals["calendars"]] == ["Min kalender"]
    assert cals["default"] == r["event"]["calendar"]
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 8), "end": day(2026, 12, 9)})
    assert [e["title"] for e in got["events"]] == ["Tandlæge"]
    assert got["events"][0]["recurring"] is False and got["events"][0]["all_day"] is False
    assert bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 9), "end": day(2026, 12, 10)})["events"] == []


def test_the_answer_keeps_the_context(plugin, bus):
    plugin()
    got = []
    bus.on("ovos.calendar.calendars.get.response", got.append)
    bus.emit(Message("ovos.calendar.calendars.get", {}, {"peers": {"from": "house"}, "session": {"session_id": "s"}}))
    assert got[0].context["session"]["session_id"] == "s"


def test_a_schedule_repeats_its_cycle_and_keeps_the_clock_over_summer_time(plugin, bus):
    plugin()
    cal = bus.ask("ovos.calendar.calendar.add", {"title": "Emils skema", "kind": "schedule", "cycle_weeks": 2,
                                                 "starts": "2027-03-01", "ends": "2027-06-26",
                                                 "person": "Emil"})["calendar"]
    assert cal["kind"] == "schedule" and cal["cycle_weeks"] == 2
    ev = bus.ask("ovos.calendar.event.add", {"calendar": "Emils skema", "title": "Svømning",
                                               "start": day(2027, 3, 1, 16), "end": day(2027, 3, 1, 17)})["event"]
    assert ev["repeat"] == "FREQ=WEEKLY;INTERVAL=2;UNTIL=20270626" and ev["person"] == "Emil"
    got = bus.ask("ovos.calendar.events.get", {"start": day(2027, 3, 1), "end": day(2027, 4, 12)})["events"]
    starts = [datetime.fromisoformat(e["start"]) for e in got]
    assert [s.date().isoformat() for s in starts] == ["2027-03-01", "2027-03-15", "2027-03-29"]
    assert all(s.astimezone(CPH).hour == 16 for s in starts)          # summer time from 28 March
    assert all(e["recurring"] and e["kind"] == "schedule" for e in got)
    # by person, and nothing after the schedule ends
    assert len(bus.ask("ovos.calendar.events.get", {"start": day(2027, 3, 1), "end": day(2027, 4, 12),
                                                     "person": "emil"})["events"]) == 3
    assert bus.ask("ovos.calendar.events.get", {"start": day(2027, 6, 27), "end": day(2027, 8, 1)})["events"] == []


def test_birthdays_are_a_calendar_of_yearly_all_day_events(plugin, bus):
    plugin()
    bus.ask("ovos.calendar.calendar.add", {"title": "Fødselsdage"})
    bus.ask("ovos.calendar.event.add", {"calendar": "fødselsdage", "title": "Sonia", "start": "2015-05-03",
                                         "repeat": "FREQ=YEARLY"})
    got = bus.ask("ovos.calendar.events.get", {"start": "2027-05-01", "end": "2027-05-31"})["events"]
    assert [(e["title"], e["start"], e["all_day"]) for e in got] == [("Sonia", "2027-05-03", True)]
    assert got[0]["calendar_title"] == "Fødselsdage"


def test_moving_and_removing_an_event(plugin, bus):
    plugin()
    ev = bus.ask("ovos.calendar.event.add", {"title": "Frisør", "start": day(2026, 12, 10, 9)})["event"]
    moved = bus.ask("ovos.calendar.event.update", {"id": ev["id"], "start": day(2026, 12, 11, 9)})
    assert moved["ok"] and moved["event"]["start"].startswith("2026-12-11")
    assert bus.ask("ovos.calendar.event.remove", {"id": ev["id"]})["ok"]
    assert bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 1), "end": day(2027, 1, 1)})["events"] == []
    assert bus.all("ovos.calendar.changed")


def test_errors_are_the_contracts(plugin, bus):
    plugin()
    assert bus.ask("ovos.calendar.event.add", {"title": "x"})["error"]["code"] == "invalid"
    assert bus.ask("ovos.calendar.event.add", {"title": "x", "start": day(2026, 12, 2, 10),
                                                 "end": day(2026, 12, 2, 9)})["error"]["code"] == "invalid"
    assert bus.ask("ovos.calendar.event.remove", {"id": "my:nope"})["error"]["code"] == "not_found"
    assert bus.ask("ovos.calendar.event.remove", {"id": "nope"})["error"]["code"] == "not_found"
    assert bus.ask("ovos.lists.items.get", {"list": "ingen"})["error"]["code"] == "not_found"


# ---- lists ---------------------------------------------------------------------------

def test_the_shopping_list_by_its_name_as_said(plugin, bus):
    plugin()
    li = bus.ask("ovos.lists.add", {"title": "Indkøb"})["list"]
    assert bus.ask("ovos.lists.add", {"title": "indkøb"})["list"]["id"] == li["id"]   # not twice
    bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"})
    bus.ask("ovos.lists.item.add", {"list": "Indkøb", "text": "rugbrød"})
    r = bus.ask("ovos.lists.item.update", {"list": li["id"], "said": "Mælk", "done": True})
    assert r["item"] == {"id": r["item"]["id"], "text": "mælk", "done": True}
    got = bus.ask("ovos.lists.items.get", {"list": "indkøb"})
    assert [(i["text"], i["done"]) for i in got["items"]] == [("mælk", True), ("rugbrød", False)]
    assert bus.ask("ovos.lists.item.remove", {"list": "indkøb", "text": "rugbrød"})["item"]["text"] == "rugbrød"
    assert [i["text"] for i in bus.ask("ovos.lists.items.get", {"list": "indkøb"})["items"]] == ["mælk"]
    assert bus.all("ovos.lists.changed")
    assert bus.ask("ovos.lists.remove", {"list": "indkøb"})["ok"]
    assert bus.ask("ovos.lists.get")["lists"] == []


# ---- alerts --------------------------------------------------------------------------

ALERTS = {
    "r1": {"alert_type": 2, "alert_name": "ring til mor", "next_expiration_time": day(2026, 12, 8, 9),
           "context": {"ident": "r1"}},
    "e1": {"alert_type": 3, "alert_name": "fodbold", "next_expiration_time": day(2026, 12, 7, 16),
           "until": day(2026, 12, 7, 17), "repeat_days": None, "context": {"ident": "e1"}},
    "a1": {"alert_type": 0, "alert_name": "vækning", "next_expiration_time": day(2026, 12, 8, 6),
           "context": {"ident": "a1"}},
    "t0": {"alert_type": 4, "alert_name": "ferie", "context": {"ident": "t0", "parent_to": ["t1", "t2"]}},
    "t1": {"alert_type": 4, "alert_name": "pas", "context": {"ident": "t1", "related_to": "t0", "created": 1}},
    "t2": {"alert_type": 4, "alert_name": "solcreme", "context": {"ident": "t2", "related_to": "t0", "created": 2}},
    "t3": {"alert_type": 4, "alert_name": "skift pære", "context": {"ident": "t3"}},
}


def test_what_alerts_holds_is_seen_and_read_only(plugin, bus):
    plugin(alerts=ALERTS)
    got = bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 7), "end": day(2026, 12, 9)})["events"]
    assert [(e["title"], e["calendar"]) for e in got] == [("fodbold", "alerts:alerts"),
                                                          ("ring til mor", "alerts:alerts")]
    assert "end" in got[0] and "end" not in got[1]               # an event ends, a reminder doesn't
    lists = {li["title"]: li for li in bus.ask("ovos.lists.get")["lists"]}
    assert set(lists) == {"ferie", "Todo"} and not lists["ferie"]["writable"]
    assert [i["text"] for i in bus.ask("ovos.lists.items.get", {"list": "ferie"})["items"]] == ["pas", "solcreme"]
    assert bus.ask("ovos.lists.item.add", {"list": "ferie", "text": "hat"})["error"]["code"] == "read_only"


def test_without_alerts_the_rest_still_answers(plugin, bus):
    plugin()                                                     # nobody answers get_alerts
    bus.ask("ovos.calendar.event.add", {"title": "x", "start": day(2026, 12, 8, 10)})
    assert len(bus.ask("ovos.calendar.events.get", {"start": day(2026, 12, 8), "end": day(2026, 12, 9)})["events"]) == 1


# ---- My Emkay -----------------------------------------------------------------------

def _two_devices(plugin, tmp_path):
    values = {}
    devices = []
    for name in ("bedroom", "work"):
        b = FakeBus()
        s = FakeSync(b)
        s.values = values                                        # one storage, as My Emkay is
        devices.append((b, s, plugin(folder=tmp_path / name, on_bus=b)))
    return devices


def test_your_own_follow_you_to_your_other_devices(plugin, tmp_path):
    (bed, _, _), (work, _, _) = _two_devices(plugin, tmp_path)
    bed.ask("ovos.lists.add", {"title": "Indkøb"})
    bed.ask("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"})
    bed.ask("ovos.calendar.event.add", {"title": "Hent Sonia", "start": day(2026, 12, 4, 17)})
    # My Emkay tells the work PC something changed
    work.emit(Message("ovos.sync.changed", {"ns": ["ovos-PHAL-plugin-calendar"]}))
    assert work.all("ovos.lists.changed") and work.all("ovos.calendar.changed")
    assert [i["text"] for i in work.ask("ovos.lists.items.get", {"list": "indkøb"})["items"]] == ["mælk"]
    got = work.ask("ovos.calendar.events.get", {"start": day(2026, 12, 4), "end": day(2026, 12, 5)})["events"]
    assert [e["title"] for e in got] == ["Hent Sonia"]


def test_a_removed_one_does_not_come_back_from_a_device_that_was_away(plugin, tmp_path):
    (bed, _, _), (work, work_sync, _) = _two_devices(plugin, tmp_path)
    bed.ask("ovos.lists.add", {"title": "Indkøb"})
    bed.ask("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"})
    work.emit(Message("ovos.sync.changed", {"ns": ["ovos-PHAL-plugin-calendar"]}))
    bed.ask("ovos.lists.item.remove", {"list": "indkøb", "text": "mælk"})
    work.emit(Message("ovos.sync.changed", {"ns": ["ovos-PHAL-plugin-calendar"]}))
    assert work.ask("ovos.lists.items.get", {"list": "indkøb"})["items"] == []


def test_without_my_emkay_it_remembers_here_and_shares_when_sync_comes(plugin, bus, tmp_path):
    from ovos_phal_plugin_calendar import my
    p = plugin()                                                 # no sync plugin answering
    bus.ask("ovos.lists.add", {"title": "Indkøb"})
    bus.ask("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"})
    assert (tmp_path / "my" / "my.json").exists()
    sync = FakeSync(bus)                                         # sync starts later
    p.manager.sources["my"].records.last_probe -= my.PROBE_EVERY + 1
    assert [i["text"] for i in bus.ask("ovos.lists.items.get", {"list": "indkøb"})["items"]] == ["mælk"]
    stored = sync.values["ovos-PHAL-plugin-calendar"]
    assert any(k.startswith("item/") and v["text"] == "mælk" for k, v in stored.items())


def test_kept_over_a_restart(plugin, bus, tmp_path):
    plugin()
    bus.ask("ovos.lists.add", {"title": "Indkøb"})
    again = FakeBus()
    plugin(on_bus=again)
    assert [li["title"] for li in again.ask("ovos.lists.get")["lists"]] == ["Indkøb"]


# ---- the control panel ---------------------------------------------------------------

def test_sources_and_the_default_calendar(plugin, bus):
    plugin()
    srcs = {s["name"]: s for s in bus.ask("ovos.calendar.sources.get")["sources"]}
    assert srcs["my"]["built_in"] and srcs["alerts"]["enabled"]
    fam = bus.ask("ovos.calendar.calendar.add", {"title": "Familien"})["calendar"]
    bus.ask("ovos.calendar.calendar.add", {"title": "Arbejde"})
    assert bus.ask("ovos.calendar.default.set", {"calendar": "arbejde"})["default_calendar"] != fam["id"]
    ev = bus.ask("ovos.calendar.event.add", {"title": "Møde", "start": day(2026, 12, 9, 9)})["event"]
    assert ev["calendar_title"] == "Arbejde"
    off = bus.ask("ovos.calendar.source.update", {"name": "alerts", "enabled": False})
    assert not {s["name"]: s for s in off["sources"]}["alerts"]["enabled"]
    assert bus.ask("ovos.calendar.source.update", {"name": "nope"})["error"]["code"] == "not_found"
