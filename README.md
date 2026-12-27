# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-PHAL-plugin-calendar/main/icon.png' card_color='#5C6BC0' width='50' height='50' style='vertical-align:bottom'/> ovos-PHAL-plugin-calendar

A household's calendars, its shopping list and its schedules (school, work
shifts, training) for OpenVoiceOS: one contract on the bus
(`ovos.calendar.*`, `ovos.lists.*`), a manager, and sources as plugins. A house
can lend it to its devices with
[peers](https://github.com/emkay-voice/ovos-PHAL-plugin-peers).

```
pip install ovos-PHAL-plugin-calendar
```

**Alpha.** The contract is [SPEC.md](https://github.com/emkay-voice/ovos-PHAL-plugin-calendar/blob/main/SPEC.md) (draft 0.1).

## What it does

- **Yours.** Your own calendars, schedules and lists are the built-in `my`
  source, kept on the device. With
  [ovos-calendar-plugin-sync](https://github.com/emkay-voice/ovos-calendar-plugin-sync)
  they follow you to all your devices through ovos-PHAL-plugin-sync, with no
  server – a plugin may take a built-in source's place.
- **What [ovos-skill-alerts](https://github.com/OpenVoiceOS/ovos-skill-alerts) holds**
  is seen too, read only: its reminders and events in the calendar, its todo
  lists as lists. Alerts keeps what rings.
- **Many calendars.** The family's, "Fødselsdage" with yearly events, and
  schedules: a cycle of whole weeks (the school week, week A/B, a shift roster)
  that repeats until the school year ends. Repeats are RRULEs, answered as
  occurrences, in the device's own time zone (16:00 stays 16:00 over summer
  time).
- **Lists by name, as said.** "indkøb" finds "Indkøb"; "mælk" finds the item.
- **The family's from the house.** Where
  [peers](https://github.com/emkay-voice/ovos-PHAL-plugin-peers) is, the built-in
  `house` source asks the house that lends its calendar and lists alongside –
  one answer from yours and the family's; the shopping list is the house's,
  shared by everyone.
- **More sources as plugins** (`opm.calendar`), each its own package:

  | Source | Brings | |
  |---|---|---|
  | [ovos-calendar-plugin-ics](https://github.com/emkay-voice/ovos-calendar-plugin-ics) | calendar addresses: the school's, the club's, the bins, the holidays | read only |
  | [ovos-calendar-plugin-homeassistant](https://github.com/emkay-voice/ovos-calendar-plugin-homeassistant) | Home Assistant's calendars and to-do lists – and with them Google, CalDAV, Microsoft 365, Todoist, Bring! … – with the login the device already has | read and write, as far as each allows |
  | [ovos-calendar-plugin-caldav](https://github.com/emkay-voice/ovos-calendar-plugin-caldav) | Nextcloud, iCloud, Fastmail … straight from the server | read and write |
  | [ovos-calendar-plugin-sync](https://github.com/emkay-voice/ovos-calendar-plugin-sync) | `my` on all your devices | – |

  Google and Microsoft directly come later (SPEC.md 5.3).

## On the control panel

A page *Kalender* in [ovos-control-panel](https://github.com/OpenVoiceOS/ovos-control-panel):
your calendars (make one the default), new calendars and schedules, the
schedules filled in entry by entry (week of the cycle, day, from, to, what),
calendar addresses, connecting a CalDAV server or another Home Assistant
(shown when their plugin is installed; the password or token is kept by the
manager, readable only by OVOS, and never shown again) and the sources. In
Emkay's fourteen languages.

## On the bus

```python
bus.emit(Message("ovos.calendar.event.add", {"title": "Tandlæge", "start": "2026-12-08T10:00:00+01:00"}))
bus.emit(Message("ovos.calendar.events.get", {"start": "2026-12-08", "end": "2026-12-09"}))
bus.emit(Message("ovos.lists.item.add", {"list": "indkøb", "text": "mælk"}))
bus.emit(Message("ovos.lists.item.update", {"list": "indkøb", "said": "mælk", "done": True}))
```

Every request is answered on `<request>.response` – SPEC.md 3.

Made for [Emkay](https://github.com/emkay-voice/emkay) and
[Emkay Home](https://github.com/emkay-voice/emkay-home), meant for any
OpenVoiceOS.

## Without the control panel

The settings are in `~/.config/mycroft/mycroft.conf`, under `PHAL` → `ovos-PHAL-plugin-calendar`:

| Setting | Default | What it does |
|---|---|---|
| `default_calendar` | `""` | The calendar a thing goes in when none is said. `""`: the first |
| `default_list` | `""` | The list a thing goes on when none is said. `""`: it asks when there is more than one |
| `poll` | `300` | Seconds between asking the sources what has changed |
| `sources` | `{}` | The settings of each source, by its name: see below |
| `lang` | not set | The language. Not set: the device's |
| `is_house` | `false` | `true` on the OpenVoiceOS that keeps the house's calendar |
| `data_dir` | `"~/.local/share/ovos-PHAL-plugin-calendar"` | Where calendars and lists are kept |
| `enabled` | `true` | The plugin itself. `false` turns it off |

For example, without the alarms and reminders, and asking the sources every ten minutes:

```json
{
  "PHAL": {
    "ovos-PHAL-plugin-calendar": {
      "poll": 600,
      "sources": {
        "alerts": {
          "enabled": false
        }
      }
    }
  }
}
```

If `mycroft.conf` already has a `PHAL` part, put the plugin's part inside it. Restart OpenVoiceOS
afterwards.

What the control panel sets is kept by the plugin itself, and goes over what is in the file.

Each source has its own settings, in its README: [CalDAV](https://github.com/emkay-voice/ovos-calendar-plugin-caldav#without-the-control-panel),
[Home Assistant](https://github.com/emkay-voice/ovos-calendar-plugin-homeassistant#without-the-control-panel),
[calendar addresses](https://github.com/emkay-voice/ovos-calendar-plugin-ics#without-the-control-panel) and
[My Emkay](https://github.com/emkay-voice/ovos-calendar-plugin-sync#without-the-control-panel). `"enabled": false` in a source's part turns it off.

The two that come with the plugin: `my`, your own calendar, takes `calendar_title` (*My calendar*, in the device's
language), and `alerts`, alarms and reminders, takes `title` (`"Alerts"`), `todo_title` (`"Todo"`, the list for reminders
without a list) and `timeout` (`2` seconds to wait for an answer).

## Questions and ideas

Ask, share an idea or show what you made in [Smart home](https://github.com/orgs/emkay-voice/discussions/categories/smart-home) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-PHAL-plugin-calendar/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained
by Andreas Lorensen.
