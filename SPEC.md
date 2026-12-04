# The calendar and lists contract – draft 0.1

> **Status: draft, nothing built yet.** Names, messages and fields can change until 0.1 is released. Part of what the house lends ([peers' docs/LENDING.md](https://github.com/emkay-voice/ovos-PHAL-plugin-peers/blob/dev/docs/LENDING.md), part 5).

A household's calendar, its shopping list and the children's school timetable – on one device, or shared by the house – through one contract on the bus, whatever keeps them: files on the device, Home Assistant, Nextcloud, Google, Microsoft.

```
 ovos-skill-alerts ─┐                                                    ┌─ local (built in: JSON files)
 control panel     ─┼── bus contract ── ovos-PHAL-plugin-calendar ── source API ─┼─ ovos-calendar-plugin-ics
 GUI               ─┘  (ovos.calendar.*,     (manager)                          ├─ ovos-calendar-plugin-caldav (Nextcloud, iCloud …)
                        ovos.lists.*)                                           ├─ ovos-calendar-plugin-homeassistant
                                                                                ├─ ovos-calendar-plugin-google
                                                                                ├─ ovos-calendar-plugin-msgraph (Outlook, To Do)
                                                                                └─ the house (peers, part 4)
```

The same shape as the home ([ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home)): the skills speak the contract and never know where the data is; a source is a plugin; the manager merges them.

## 1. What is already there – build on it

**[ovos-skill-alerts](https://github.com/OpenVoiceOS/ovos-skill-alerts)** (OpenVoiceOS, in `ovos-core[skills-essential]` and in Emkay) already sets alarms, timers, reminders, events and todo lists by voice, in many languages, and syncs reminders, events and todos with CalDAV. It keeps them in its own `alerts.json`, and has no contract others can ask – so nothing else can read or share them.

So this is **not a new calendar skill**. Alerts stays the voice. What is missing is the layer under it:

- this manager, with the contract and the sources;
- alerts asking the contract for events, reminders and todos when a manager answers, and its own `alerts.json` as today when none does – proposed upstream (part 7). Alarms and timers stay alerts' own: they ring on this device;
- alerts' CalDAV sync can then move behind the manager's CalDAV source: one place for the credentials.

Looked at and left: OVOSHatchery's ovos-skill-calendar (2020, unmaintained), ovos-skill-notes (deprecated), the Bring! and Todoist skills (one service each – sources here instead).

## 2. The model

### 2.1 Calendars

```json
{"id": "local:family", "title": "Familien", "source": "local", "kind": "events",
 "owner": "house", "writable": true, "person": null}
```

- **`id`**: `<source>:<its own id>`, stable.
- **`kind`**: `events` (appointments), `schedule` (a weekly timetable, 2.3) or `subscription` (read only, from an address: school, sport, the bin collection, holidays).
- **`owner`**: `me` (this device's, or its person's) or `house` (lent by the house, part 4) – so a skill can say "and in the family calendar".
- **`person`**: whose it is when it is one person's (Emil's school timetable), else null.

### 2.2 Events

```json
{"id": "local:family/3f2a", "calendar": "local:family", "title": "Emils fodbold",
 "start": "2026-12-05T16:00:00+01:00", "end": "2026-12-05T17:30:00+01:00",
 "all_day": false, "where": "Kvistgård stadion", "person": "Emil", "recurring": true}
```

Times are ISO 8601 with their offset; all-day events give dates. A recurring event is answered as its occurrences in the asked range.

### 2.3 The school timetable

A calendar of kind `schedule`: one week of lessons per person, repeating – kept by the local source and filled in on the control panel page (a week grid), or taken from a source that has it. Asked like any calendar: "what does Emil have tomorrow?" is the `schedule` calendar of Emil, tomorrow.

### 2.4 Lists

```json
{"id": "local:shopping", "title": "Indkøb", "source": "local", "owner": "house", "writable": true}
{"id": "local:shopping/a1", "text": "mælk", "done": false}
```

A list is items with a done mark – the shopping list, a to-do list. (In CalDAV these are tasks, VTODO; in Home Assistant, to-do entities.)

## 3. The bus contract

Every request is answered on `<request>.response` with `message.response()` (it keeps the context, so peers can lend it). Errors are the home contract's: `{"ok": false, "error": {"code", "message"}}` – `not_found`, `read_only`, `source_unavailable`, `invalid`. The groups are peers' (and the home's): `read`, `control`, `admin`.

### 3.1 Calendars (`ovos.calendar.*`)

| Request | Group | Data | Answer |
|---|---|---|---|
| `ovos.calendar.calendars.get` | read | `{}` | `{"calendars": [calendar…]}` |
| `ovos.calendar.events.get` | read | `{"start", "end", "calendars"?, "person"?, "owner"?}` | `{"events": [event…]}` |
| `ovos.calendar.event.add` | control | `{"calendar"?, "title", "start", "end"?, "all_day"?, "where"?, "person"?}` | `{"ok": true, "event"}` |
| `ovos.calendar.event.update` | control | `{"id", …fields}` | `{"ok": true, "event"}` |
| `ovos.calendar.event.remove` | control | `{"id"}` | `{"ok": true}` |

Without `calendar`, an event goes to the default calendar (set on the panel; else the first writable one of `me`).

### 3.2 Lists (`ovos.lists.*`)

| Request | Group | Data | Answer |
|---|---|---|---|
| `ovos.lists.get` | read | `{}` | `{"lists": [list…]}` |
| `ovos.lists.items.get` | read | `{"list"}` | `{"items": [item…]}` |
| `ovos.lists.item.add` | control | `{"list", "text"}` | `{"ok": true, "item"}` |
| `ovos.lists.item.update` | control | `{"list", "id", "done"?, "text"?}` | `{"ok": true, "item"}` |
| `ovos.lists.item.remove` | control | `{"list", "id"}` | `{"ok": true}` |
| `ovos.lists.add` / `ovos.lists.remove` | control | `{"title"}` / `{"list"}` | `{"ok": true, "list"?}` |

`list` may be an id or a title as said ("indkøb", "the shopping list") – the manager finds it, as `ovos.home.find` does for the home.

### 3.3 Changes

`ovos.calendar.changed` and `ovos.lists.changed` `{"ids": […]}` when something changed, here or at a source – events in peers' sense: they go to whoever borrows.

### 3.4 Administration (control panel)

`ovos.calendar.sources.get`, `ovos.calendar.source.add` / `.update` / `.remove` (admin): the sources, their settings, the default calendar. Never lent (peers' `admin` isn't offered by default). Secrets are kept by the manager and never answered.

## 4. Sharing: one device, My Emkay, the house

- **On its own** a device has the local source: JSON files in its state folder. Nothing to set up, and no network needed.
- **My Emkay** (sync) carries the local source's files between one person's devices, sealed – a person's own calendar and lists. *(Check: sync carries a plugin's state, or only skills' – may need a small addition there.)*
- **The house** lends `ovos.calendar` and `ovos.lists` with peers: the family calendar, the shopping list, the school timetables. The permits are the house's – a child's Emkay may read the family calendar and add to the shopping list without moving appointments, if the house says so.
- **The house as a source.** A device with a manager of its own still wants the house's: its manager has **the house** as one more source (`owner: "house"`), which asks the house's manager through peers and takes only the house's answers. That needs offers lent *alongside* a local namespace – peers' SPEC.md 2.3 (planned). Then "what are we doing today?" is answered once, from the device's own calendar and the family's.
- **A device without a manager** that only borrows simply gets the house's answers as the contract.

## 5. Sources

### 5.1 Packaging

- One repo and one pip package per source: `ovos-calendar-plugin-<source>`, Apache-2.0, found through the entry point group **`opm.calendar`** (shaped like OPM's own, as `opm.home`). The local source is built into the manager.
- A source says what it can: calendars and/or lists, read and/or write.

### 5.2 The class (sketch)

```python
class CalendarSource:
    name = "caldav"
    def __init__(self, config: dict, secrets: dict, state_dir): ...
    def calendars(self) -> list: ...
    def events(self, calendar_id, start, end) -> list: ...
    def add_event(self, calendar_id, event) -> dict: ...      # read only: NotImplementedError
    def lists(self) -> list: ...
    def items(self, list_id) -> list: ...
    def add_item(self, list_id, text) -> dict: ...
    def update_item(self, list_id, item_id, **fields) -> dict: ...
    def remove_item(self, list_id, item_id): ...
    def poll(self) -> list: ...      # ids changed since last time -> ovos.calendar.changed
```

Fetching and caching are the source's own; the manager asks and merges.

### 5.3 The first sources, in order

1. **local** (built in) – JSON files: events, timetables, lists.
2. **ics** – a calendar address, read only: school (if its system gives one), sport, the bin collection, holidays.
3. **caldav** – Nextcloud, iCloud, Fastmail …: calendars (VEVENT) and lists (VTODO). Alerts' own CalDAV code is the starting point.
4. **homeassistant** – Home Assistant's calendar and to-do entities, which already bring Google, CalDAV, Todoist, Bring! and more: little work, a lot gained, for a house with Home Assistant.
5. **google** and **msgraph** (Outlook calendar, Microsoft To Do) – last: both need OAuth, which for a house you run yourself means making your own app keys there, as Home Assistant asks.

## 6. Scope and decisions

- **In 0.1:** the contract, the local source, ics, the panel page (sources, the default calendar, the timetable's week grid, the lists), peers' presets for `ovos.calendar` and `ovos.lists`, and the proposal to ovos-skill-alerts.
- **Not this:** alarms and timers (alerts', on the device); waking devices to say a reminder (the house saying it on the devices – emkay-home#50).
- **Decided:** build on ovos-skill-alerts, not a new calendar skill; one manager for calendars and lists (the same data in CalDAV and Home Assistant); sources as plugins (`opm.calendar`); the school timetable is a calendar of kind `schedule`, not a contract of its own.

## 7. Open

1. **Alerts upstream:** alerts asking the contract when a manager answers (`ovos.calendar.calendars.get`), else its own file – asked of OpenVoiceOS before anything is built.
2. **The timetable by voice:** can alerts' event queries take a person ("what does Emil have tomorrow?"), or does that want a small skill of its own?
3. **My Emkay:** sync carrying the local source's files (4).
4. **One family calendar, or one per person** in the house: probably both – the local source holds several, each with an owner and person set on the panel.
