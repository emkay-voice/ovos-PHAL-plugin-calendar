# The calendar and lists contract – draft 0.1

> **Status: draft, nothing built yet.** Names, messages and fields can change until 0.1 is released. Part of what the house lends ([peers' docs/LENDING.md](https://github.com/emkay-voice/ovos-PHAL-plugin-peers/blob/dev/docs/LENDING.md), part 5).

A household's calendar, its shopping list and its schedules – the children's school week, work shifts, training – on one device, or shared by the house – through one contract on the bus, whatever keeps them: alerts on the device, Home Assistant, Nextcloud, Google, Microsoft.

```
 ovos-skill-calendar        ─┐                                                     ┌─ alerts (this device's own: ovos-skill-alerts)
 ovos-skill-lists           ─┼── bus contract ── ovos-PHAL-plugin-calendar ── source API ─┼─ ovos-calendar-plugin-ics
 ovos-skill-schedule        ─┤  (ovos.calendar.*,     (manager)                          ├─ ovos-calendar-plugin-homeassistant
 control panel, GUI         ─┘   ovos.lists.*)                                           ├─ ovos-calendar-plugin-caldav (Nextcloud, iCloud …)
                                                                                         ├─ ovos-calendar-plugin-google / -msgraph
                                                                                         └─ the house (peers, part 4)
```

The same shape as the home ([ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home)): skills speak the contract and never know where the data is; a source is a plugin; the manager merges them.

## 1. Working with what OVOS has

**[ovos-skill-alerts](https://github.com/OpenVoiceOS/ovos-skill-alerts)** (OpenVoiceOS, in `ovos-core[skills-essential]` and in Emkay) sets alarms, timers, reminders, events and todo lists by voice, in many languages, and syncs reminders, events and todos with CalDAV. It keeps them itself, and others could only read them (`ovos.alerts.get_alerts`). **OpenVoiceOS/ovos-skill-alerts#508** adds `ovos.alerts.create` and `ovos.alerts.cancel`, so other skills can make and cancel alerts and list items too – quietly, the asker speaks.

So alerts and the new pieces **work together**, the way the exercise coach uses the jam band:

- **Alerts keeps what rings and what it already holds:** alarms, timers, reminders, and this device's own events and lists – with its intents, its CalDAV sync, its GUI.
- **Alerts is the device's own source** for the manager (`ovos-calendar-plugin-alerts`, 5.3): the device's events, reminders and lists stay where they are, and "put milk on the list" said to alerts and to the lists skill ends in the same place.
- **Our skills** speak the contract and do what alerts doesn't: one answer from the device's calendar and the family's, lists shared by the house and ticked off on the screen, schedules. A reminder they set ("an hour before Emil's football") is set *in alerts* (`ovos.alerts.create`), so alerts rings it.
- **No sentence twice:** alerts keeps its intents for setting alarms, reminders and lists. The new skills take what alerts can't – the family's calendar, a list in the house, schedules.

Looked at and left: OVOSHatchery's ovos-skill-calendar (2020, unmaintained), ovos-skill-notes (deprecated), the Bring! and Todoist skills (one service each – they become sources).

## 2. The model

### 2.1 Calendars

```json
{"id": "alerts:events", "title": "Mine", "source": "alerts", "kind": "events",
 "owner": "me", "writable": true, "person": null}
```

- **`id`**: `<source>:<its own id>`, stable.
- **`kind`**: `events` (appointments, and what repeats yearly: birthdays), `schedule` (a cycle of weeks that repeats, 2.3) or `subscription` (read only, from an address: school, sport, the bin collection, holidays).
- **Many of them.** A household has as many calendars and schedules as it wants – most will have one family calendar, and maybe "Fødselsdage", a schedule per child and one for the bins.
- **`owner`**: `me` (this device's, or its person's) or `house` (lent by the house, part 4) – so a skill can say "and in the family calendar".
- **`person`**: whose it is when it is one person's (Emil's school week, Mum's shifts), else null.

### 2.2 Events

```json
{"id": "house:family/3f2a", "calendar": "house:family", "title": "Emils fodbold",
 "start": "2026-12-05T16:00:00+01:00", "end": "2026-12-05T17:30:00+01:00",
 "all_day": false, "where": "Kvistgård stadion", "person": "Emil", "recurring": true}
```

Times are ISO 8601 with their offset; all-day events give dates. A recurring event is answered as its occurrences in the asked range. Alerts' reminders are events with no end.

### 2.3 Schedules

A schedule is events that repeat in a fixed cycle of whole weeks – 1 week (the school week), 2 weeks (week A/B, the bins), 4 weeks (a shift roster), or any other number – for one person or the household. What makes it a schedule is only how it is filled in and shown: **one cycle in a grid** on the control panel page (days × times, a cycle of N weeks), which then repeats from a start date until an end date (the school year) or for ever.

Underneath it is ordinary recurring events (weekly, every N weeks), so:

- the contract answers them as events too – "what are we doing today?" includes Emil's school day, and the calendar skill sees them like anything else;
- a source that keeps recurring events (CalDAV, Google) can keep a schedule as well; the manager's own small store keeps them when nothing else does;
- a calendar of kind `schedule` carries its cycle: `{"kind": "schedule", "cycle_weeks": 2, "starts": "2026-08-10", "ends": "2027-06-26"}`.

What repeats every year – birthdays, anniversaries – belongs in a **calendar** ("Fødselsdage"), as yearly recurring events, not in a schedule: a twelve-month grid is nothing to fill in, a yearly event is. Holidays come from a calendar address (ICS). The bins: the municipality's calendar address if it gives one, else a schedule with a two-week cycle.

### 2.4 Lists

```json
{"id": "alerts:3c1e", "title": "Indkøb", "source": "alerts", "owner": "me", "writable": true}
{"id": "alerts:3c1e/a1", "text": "mælk", "done": false}
```

A list is items with a done mark – the shopping list, a to-do list. (Alerts' todo lists; CalDAV tasks, VTODO; Home Assistant's to-do entities.)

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

Without `calendar`, an event goes to the default calendar (set on the panel; else alerts, this device's own).

### 3.2 Lists (`ovos.lists.*`)

| Request | Group | Data | Answer |
|---|---|---|---|
| `ovos.lists.get` | read | `{}` | `{"lists": [list…]}` |
| `ovos.lists.items.get` | read | `{"list"}` | `{"items": [item…]}` |
| `ovos.lists.item.add` | control | `{"list", "text"}` | `{"ok": true, "item"}` |
| `ovos.lists.item.update` | control | `{"list", "id", "done"?, "text"?}` | `{"ok": true, "item"}` |
| `ovos.lists.item.remove` | control | `{"list", "id"}` | `{"ok": true}` |
| `ovos.lists.add` / `ovos.lists.remove` | control | `{"title"}` / `{"list"}` | `{"ok": true, "list"?}` |

`list` may be an id or a title as said ("indkøb", "the shopping list") – the manager finds it, as `ovos.home.find` does for the home. When the house and the device both have a list of that name, the house's (the shared one) is meant, and the answer says so (`owner`).

### 3.3 Changes

`ovos.calendar.changed` and `ovos.lists.changed` `{"ids": […]}` when something changed, here or at a source – events in peers' sense: they go to whoever borrows.

### 3.4 Administration (control panel)

`ovos.calendar.sources.get`, `ovos.calendar.source.add` / `.update` / `.remove` (admin): the sources, their settings, the default calendar. Never lent (peers' `admin` isn't offered by default). Secrets are kept by the manager and never answered.

## 4. Sharing: one device, My Emkay, the house

- **On its own** a device's calendar and lists are alerts' – nothing to set up, no network needed, and alerts' own CalDAV sync if wanted. The schedules are the manager's own small store.
- **My Emkay** (sync) carries a person's own between their devices, sealed – alerts' store and the manager's schedules, so the work PC knows what the bedroom Emkay was told. *(Check: sync carries both.)*
- **The house's stays in the house.** A device outside the house (the work PC) doesn't see the family's calendar or lists: peers lends on the LAN only, and copying the house's data into a person's My Emkay would be one more sync with its own problems (how fresh, what was added away from home). Decided: not for now. A family that keeps its calendar in a service reachable from anywhere (Google, Microsoft, Nextcloud, Home Assistant with remote access) can give the work PC that same source directly.
- **The house** lends `ovos.calendar` and `ovos.lists` with peers: the family calendar, the shopping list, the household's schedules – from the house's sources (alerts in the house, Home Assistant, Nextcloud …). The permits are the house's – a child's Emkay may read the family calendar and add to the shopping list without moving appointments, if the house says so.
- **The house as a source.** A device with a manager of its own still wants the house's: its manager has **the house** as one more source (`owner: "house"`), which asks the house's manager through peers and takes only the house's answers – offers lent *alongside* a local namespace (peers' SPEC.md 2.3, planned). Then "what are we doing today?" is answered once, from the device's own calendar and the family's.
- **A device without a manager** that only borrows simply gets the house's answers as the contract.

## 5. Sources

### 5.1 Packaging

- One repo and one pip package per source: `ovos-calendar-plugin-<source>`, Apache-2.0, found through the entry point group **`opm.calendar`** (shaped like OPM's own, as `opm.home`).
- A source says what it can: calendars and/or lists, read and/or write.

### 5.2 The class (sketch)

```python
class CalendarSource:
    name = "caldav"
    def __init__(self, config: dict, secrets: dict, state_dir, bus=None): ...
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

1. **alerts** – this device's own, through alerts' bus messages: reading with `ovos.alerts.get_alerts` (works today), adding and removing with `ovos.alerts.create` / `.cancel` (#508). Events, reminders and lists, where they already are.
2. **ics** – a calendar address, read only: school (if its system gives one), sport, the bin collection, holidays.
3. **homeassistant** – Home Assistant's calendar and to-do entities, which already bring Google, CalDAV, Todoist, Bring! and more: little work, a lot gained, for a house with Home Assistant.
4. **caldav** – Nextcloud, iCloud, Fastmail … directly (a house without Home Assistant; alerts' own CalDAV sync covers a single device).
5. **google** and **msgraph** (Outlook calendar, Microsoft To Do) – last: both need OAuth, which for a house you run yourself means making your own app keys there, as Home Assistant asks.

## 6. The skills

All speak the contract only, so they work on any OVOS with the manager – with Emkay's screens, a control-panel page, an icon and every Emkay language, like the exercise coach:

- **ovos-skill-calendar** – "what are we doing today / this weekend?", "put the dentist in the calendar on Tuesday", one answer from every calendar (yours and the family's), the day on the screen. "Remind me an hour before" goes to alerts (`ovos.alerts.create`).
- **ovos-skill-lists** – "what's on the shopping list?", "take milk off the list", the list on the screen to tick off; a list in the house shared by the whole family. Where a list is alerts', alerts' own intents keep adding to it; the lists skill adds where alerts can't (the house's list).
- **ovos-skill-schedule** – "what does Emil have tomorrow?", "when is Emil off on Friday?", "is Mum working on Saturday?", the week grid on the screen, filled in on the panel.

**Who answers what.** One sentence, one skill:

| Skill | Answers |
|---|---|
| ovos-skill-alerts (as it is) | what rings: "set an alarm", "a timer for 10 minutes", "remind me to call mum at 9", "when is my next alarm?" |
| ovos-skill-calendar | the calendar: "what are we doing today?", "when is Sonia picked up from sport?", "put the dentist in the calendar on Tuesday" (yours or the family's), moving and cancelling appointments |
| ovos-skill-lists | lists: "put milk on the shopping list", "what's on it?", "take milk off" |
| ovos-skill-schedule | schedules: "what does Emil have tomorrow?", "is Mum working on Saturday?" |

Where our skills are installed, alerts' own calendar and list intents are left out with OVOS' own `intents.blacklisted_intents` (alerts' `create_event`, `create_list`, `add_list_subitems`, `query_list_names`, `query_list_entries`, `delete_list_entries`, `delete_list`, `calendar_list`) – the data still goes to alerts, through #508, so it has one home. On an OVOS without our skills, alerts works as always. One intent can't be split: alerts' `list_alerts` answers both "when is my next alarm?" and "is there anything between Friday and Sunday?", so it stays alerts'; the calendar skill listens for calendar sentences ("what are we doing …", "what's in the calendar …").

## 7. Scope, decisions, open

**In 0.1:** the contract, the manager with the alerts source and the schedules, ics, the panel page (sources, default calendar, the schedules' week grid), peers' presets for `ovos.calendar` and `ovos.lists`, then the three skills.

**Not this:** alarms and timers (alerts', on the device); waking devices to say a reminder (the house saying it on the devices – emkay-home#50).

**Decided:** who answers what (6), with alerts' calendar and list intents left out where our skills are; the house's data stays in the house – not copied to devices outside it through My Emkay (4); as many calendars and schedules as wanted, each with an owner and maybe a person; a schedule is a cycle of whole weeks, what repeats yearly is a calendar (2.3); work with ovos-skill-alerts – it keeps what rings and the device's own data and is the device's source; our own skills for what alerts doesn't do (family calendar, shared lists, schedules); one manager for calendars and lists; sources as plugins (`opm.calendar`); a schedule is a calendar of kind `schedule`.

**Open:**

1. **#508** merged – or the alerts source read only until it is.
2. **My Emkay:** sync carrying alerts' store and the manager's schedules (4).
