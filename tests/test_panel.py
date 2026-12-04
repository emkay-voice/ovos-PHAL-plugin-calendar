"""The control panel's page: calendars, schedules filled in entry by entry, addresses, sources."""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PKG = Path(__file__).parent.parent / "ovos_phal_plugin_calendar"
CPH = ZoneInfo("Europe/Copenhagen")


def test_every_language_has_every_string():
    keys = set(json.loads((PKG / "locale" / "en-US" / "controlpanel.json").read_text()))
    page = (PKG / "controlpanel.json").read_text()
    used = set(re.findall(r'"(calendar\.[a-z0-9_.]+)"', page))
    assert used <= keys, used - keys
    langs = sorted(p.name for p in (PKG / "locale").iterdir())
    assert len(langs) == 12
    for lang in langs:
        assert set(json.loads((PKG / "locale" / lang / "controlpanel.json").read_text())) == keys, lang


def test_a_schedule_filled_in_on_the_panel(plugin, bus):
    plugin()
    assert bus.ask("ovos.calendar.panel.status")["empty"]
    assert bus.ask("ovos.calendar.panel.calendar.add", {"title": "Emils skoleuge", "kind": "schedule",
                                                        "person": "Emil", "cycle_weeks": "2",
                                                        "starts": "2027-08-11", "ends": "2028-06-25"}) == {"ok": True}
    sched = bus.ask("ovos.calendar.panel.options.schedules")["items"][0]
    assert sched["label"] == "Emils skoleuge"
    # week 2, Tuesday, 08:00-09:30: from the Monday of the week the schedule starts
    assert bus.ask("ovos.calendar.panel.entry.add", {"schedule": sched["value"], "week": "2", "weekday": "1",
                                                     "from": "8", "to": "9.30", "title": "Matematik"})["ok"]
    rows = bus.ask("ovos.calendar.panel.entries")["items"]
    assert [(r["title"], r["week"], r["weekday"], r["from"], r["to"], r["weekname"]) for r in rows] == \
        [("Matematik", 2, 1, "08:00", "09:30", "w2")]
    got = bus.ask("ovos.calendar.events.get", {"start": "2027-08-16", "end": "2027-09-01", "person": "emil"})["events"]
    days = [datetime.fromisoformat(e["start"]).astimezone(CPH) for e in got]
    assert [d.date().isoformat() for d in days] == ["2027-08-17", "2027-08-31"] and days[0].hour == 8
    assert bus.ask("ovos.calendar.panel.entry.add", {"schedule": sched["value"], "from": "10", "to": "9",
                                                     "title": "x"}) == {"error": "calendar.err.to_before_from"}
    assert bus.ask("ovos.calendar.panel.entry.add", {"schedule": sched["value"], "from": "kl otte",
                                                     "title": "x"}) == {"error": "calendar.err.time"}
    assert bus.ask("ovos.calendar.panel.entry.remove", {"id": rows[0]["id"]})["ok"]
    assert bus.ask("ovos.calendar.panel.entries")["items"] == []


def test_calendars_on_the_panel(plugin, bus):
    plugin()
    bus.ask("ovos.calendar.panel.calendar.add", {"title": "Familien", "kind": "events"})
    bus.ask("ovos.calendar.panel.calendar.add", {"title": "Fødselsdage"})
    rows = {r["title"]: r for r in bus.ask("ovos.calendar.panel.calendars")["items"]}
    assert rows["Familien"]["is_default"] and rows["Familien"]["badge"] == "default"
    assert rows["Fødselsdage"]["can_default"] and rows["Fødselsdage"]["can_remove"]
    bus.ask("ovos.calendar.panel.calendar.default", {"id": rows["Fødselsdage"]["id"]})
    bus.ask("ovos.calendar.panel.calendar.rename", {"id": rows["Fødselsdage"]["id"], "title": "Fødsler"})
    rows = {r["title"]: r for r in bus.ask("ovos.calendar.panel.calendars")["items"]}
    assert rows["Fødsler"]["is_default"]
    assert bus.ask("ovos.calendar.panel.calendar.remove", {"id": rows["Familien"]["id"]})["ok"]
    assert bus.ask("ovos.calendar.panel.status")["default"] == "Fødsler"


def test_addresses_and_sources(plugin, bus):
    plugin()
    assert bus.ask("ovos.calendar.panel.ics") == {"installed": False}
    assert bus.ask("ovos.calendar.panel.address.add", {"title": "Skolen", "url": "ftp://x"}) == \
        {"error": "calendar.err.url"}
    srcs = {s["name"]: s for s in bus.ask("ovos.calendar.panel.sources")["items"]}
    assert not srcs["my"]["can_disable"] and srcs["alerts"]["can_disable"]
    bus.ask("ovos.calendar.panel.source.disable", {"name": "alerts"})
    srcs = {s["name"]: s for s in bus.ask("ovos.calendar.panel.sources")["items"]}
    assert srcs["alerts"]["can_enable"] and srcs["alerts"]["status"] == "off"
