# The calendar and lists contract – draft 0.1

> **Status: draft.** The manager with the built-in `my`, `alerts` and `house` sources is in 0.1.4, and the sources ics, sync, homeassistant and caldav (5.3); names, messages and fields can change until 0.1 is released. Part of what the house lends ([peers' docs/LENDING.md](https://github.com/emkay-voice/ovos-PHAL-plugin-peers/blob/main/docs/LENDING.md), part 5).

A household's calendars, its shopping list and its schedules – the children's school week, work shifts, training – on one device, following a person between their devices, or shared by the house – through one contract on the bus, whatever keeps them: this device, your own devices (ovos-PHAL-plugin-sync), Home Assistant, Nextcloud, Google, Microsoft.

```
 ovos-skill-calendar  ─┐                                                     ┌─ my (built in: yours, here – or on all your devices: ovos-calendar-plugin-sync)
 ovos-skill-lists     ─┼── bus contract ── ovos-PHAL-plugin-calendar ── source API ─┼─ alerts (what ovos-skill-alerts holds on this device)
 ovos-skill-schedule  ─┤  (ovos.calendar.*,     (manager)                          ├─ ovos-calendar-plugin-ics
 control panel, GUI   ─┘   ovos.lists.*)                                           ├─ ovos-calendar-plugin-homeassistant
                                                                                   ├─ ovos-calendar-plugin-caldav (Nextcloud, iCloud …)
                                                                                   ├─ ovos-calendar-plugin-google / -msgraph
                                                                                   └─ the house (peers, part 4)
```

The same shape as the home ([ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home)): skills speak the contract and never know where the data is; a source is a plugin; the manager merges them.

## 1. Working with what OVOS has

**[ovos-skill-alerts](https://github.com/OpenVoiceOS/ovos-skill-alerts)** (OpenVoiceOS, in `ovos-core[skills-essential]` and in Emkay) sets alarms, timers, reminders, events and todo lists by voice, in many languages, and syncs reminders, events and todos with CalDAV. It keeps them in its own file – which ovos-PHAL-plugin-sync doesn't carry – and others could only read them (`ovos.alerts.get_alerts`). **OpenVoiceOS/ovos-skill-alerts#508** adds `ovos.alerts.create` and `ovos.alerts.cancel`, so other skills can make and cancel alerts too – quietly, the asker speaks.

So alerts and the new pieces **work together**, the way the exercise coach uses the jam band:

- **Alerts keeps what rings:** alarms, timers, reminders – on the device where they were set, with its intents, its sounds, its GUI. A reminder our skills set ("an hour before Emil's football") is set *in alerts* (`ovos.alerts.create`), so alerts rings it.
- **Alerts is a source** too (`alerts`, 5.3): what it holds on this device – its reminders, and events and lists made with it before – is seen by the calendar and lists skills ("what are we doing today?" includes the dentist reminder).
- **Your own calendars, lists and schedules live in the `my` source** (5.3): built in, on this device; with [ovos-calendar-plugin-sync](https://github.com/emkay-voice/ovos-calendar-plugin-sync), on all your devices through [ovos-PHAL-plugin-sync](https://github.com/emkay-voice/ovos-PHAL-plugin-sync) (Emkay's *My Emkay*), with no server. The manager itself knows nothing of sync.
- **Our skills** speak the contract: one answer from your calendar and the family's, lists ticked off on the screen, schedules.
- **No sentence twice** – 6.

Looked at and left: OVOSHatchery's ovos-skill-calendar (2020, unmaintained), ovos-skill-notes (deprecated), the Bring! and Todoist skills (one service each – they become sources).

## 2. The model

### 2.1 Calendars

```json
{"id": "my:family", "title": "Familien", "source": "my", "kind": "events",
 "owner": "me", "writable": true, "person": null}
```

- **`id`**: `<source>:<its own id>`, stable.
- **`kind`**: `events` (appointments, and what repeats yearly: birthdays), `schedule` (a cycle of weeks that repeats, 2.3) or `subscription` (read only, from an address: school, sport, the bin collection, holidays).
- **`owner`**: `me` (yours) or `house` (lent by the house, part 4) – so a skill can say "and in the family calendar".
- **`person`**: whose it is when it is one person's (Emil's school week, Mum's shifts), else null.
- **Many of them.** A household has as many calendars and schedules as it wants – most will have one family calendar, and maybe "Fødselsdage", a schedule per child and one for the bins.

### 2.2 Events

```json
{"id": "house:family/3f2a", "calendar": "house:family", "title": "Emils fodbold",
 "start": "2026-12-05T16:00:00+01:00", "end": "2026-12-05T17:30:00+01:00",
 "all_day": false, "where": "Kvistgård stadion", "person": "Emil", "recurring": true}
```

Times are ISO 8601 with their offset (without one: the device's own time zone); all-day events give dates, the end the day after. A recurring event carries `repeat`, an RFC 5545 RRULE (`"FREQ=YEARLY"`, `"FREQ=WEEKLY;INTERVAL=2;BYDAY=MO;UNTIL=20270626"`), and is answered as its occurrences in the asked range – each with the series' `id`, `"recurring": true` and `series_start`, kept in the device's time zone (16:00 stays 16:00 over summer time). An answered event also says `calendar_title`, `owner`, `kind` (its calendar's) and `person` (its own, else its calendar's). Alerts' reminders are events with no end.

### 2.3 Schedules

A schedule is events that repeat in a fixed cycle of whole weeks – 1 week (the school week), 2 weeks (week A/B, the bins), 4 weeks (a shift roster), or any other number – for one person or the household. What makes it a schedule is only how it is filled in and shown: **one cycle in a grid** on the control panel page (days × times, a cycle of N weeks), which then repeats from a start date until an end date (the school year) or for ever.

Underneath it is ordinary recurring events (weekly, every N weeks), so:

- the contract answers them as events too – "what are we doing today?" includes Emil's school day, and the calendar skill sees them like anything else;
- a source that keeps recurring events (CalDAV, Google) can keep a schedule as well; `my` keeps them otherwise;
- a calendar of kind `schedule` carries its cycle: `{"kind": "schedule", "cycle_weeks": 2, "starts": "2026-08-10", "ends": "2027-06-26"}`.

What repeats every year – birthdays, anniversaries – belongs in a **calendar** ("Fødselsdage"), as yearly recurring events, not in a schedule: a twelve-month grid is nothing to fill in, a yearly event is. Holidays come from a calendar address (ICS). The bins: the municipality's calendar address if it gives one, else a schedule with a two-week cycle.

### 2.4 Lists

```json
{"id": "my:shopping", "title": "Indkøb", "source": "my", "owner": "me", "writable": true}
{"id": "my:shopping/a1", "text": "mælk", "done": false}
```

A list is items with a done mark – the shopping list, a to-do list. (Alerts' todo lists; CalDAV tasks, VTODO; Home Assistant's to-do entities.)

## 3. The bus contract

Every request is answered on `<request>.response` with `message.response()` (it keeps the context, so peers can lend it). Errors are the home contract's: `{"ok": false, "error": {"code", "message"}}` – `not_found`, `read_only`, `source_unavailable`, `invalid`. The groups are peers' (and the home's): `read`, `control`, `admin`.

### 3.1 Calendars (`ovos.calendar.*`)

| Request | Group | Data | Answer |
|---|---|---|---|
| `ovos.calendar.calendars.get` | read | `{}` | `{"calendars": [calendar…], "default"}` |
| `ovos.calendar.calendar.add` | control | `{"title", "kind"?, "person"?, "cycle_weeks"?, "starts"?, "ends"?, "source"?}` | `{"ok": true, "calendar"}` |
| `ovos.calendar.calendar.update` / `.remove` | control | `{"id", …fields}` / `{"id"}` | `{"ok": true, "calendar"?}` |
| `ovos.calendar.events.get` | read | `{"start", "end", "calendars"?, "person"?, "owner"?}` | `{"events": [event…]}` |
| `ovos.calendar.event.add` | control | `{"calendar"?, "title", "start", "end"?, "all_day"?, "where"?, "person"?, "repeat"?, "notes"?}` | `{"ok": true, "event"}` |
| `ovos.calendar.event.update` | control | `{"id", …fields}` | `{"ok": true, "event"}` |
| `ovos.calendar.event.remove` | control | `{"id"}` | `{"ok": true}` |

`calendar` may be an id or a title as said ("fødselsdage"). Without it, an event goes to the default calendar (set on the panel; else the first of `my`, made when there is none – "Min kalender"). An event added to a schedule without `repeat` gets the schedule's cycle (`FREQ=WEEKLY;INTERVAL=<cycle_weeks>`, until it `ends`). Updating or removing a recurring event changes the whole series – except where the source can only do less: Home Assistant changes a series from the occurrence asked about on (5.3).

### 3.2 Lists (`ovos.lists.*`)

| Request | Group | Data | Answer |
|---|---|---|---|
| `ovos.lists.get` | read | `{}` | `{"lists": [list…], "places": [place…], "away": [name…], "default"}` |
| `ovos.lists.items.get` | read | `{"list", "ask"?, "default"?, "names"?}` | `{"list", "items": [item…]}` |
| `ovos.lists.item.add` | control | `{"list", "text"}` | `{"ok": true, "list", "item"}` |
| `ovos.lists.item.update` | control | `{"list", "id" or "said", "done"?, "text"?}` | `{"ok": true, "list", "item"}` |
| `ovos.lists.item.remove` | control | `{"list", "id" or "said"}` | `{"ok": true, "list", "item"}` |
| `ovos.lists.add` / `ovos.lists.remove` | control | `{"title", "source"?}` / `{"list"}` | `{"ok": true, "list"?}` |
| `ovos.lists.default.set` | – (never lent) | `{"list"}`, `""` to forget it | `{"ok": true, "default"}` |

An item may be named by its text as said (`said`: "mælk"; the one not yet done first), so a skill needn't look it up first. `ovos.lists.add` with a title that is already there answers that list. `list` may be an id or a title as said ("indkøb", "the shopping list") – the manager finds it, as `ovos.home.find` does for the home. When the house and you both have a list of that name, the house's (the shared one) is meant, and the answer says so (`owner`).

**A list lives in one place.** There may be several: this device, the house, a service such as Home Assistant – and a service may bring lists from others (Todoist, Bring! …). Nothing is copied between them. Each list says where it is, for people: `where` (a name) and `where_kind` – `here` (this device's own), `house` or `service` (called by its name). `places` are where a new list can be made – `{"id", "title", "kind"}`, the id being `ovos.lists.add`'s `source`. A source tells its own (`list_places()`), so a new kind of source turns up in a skill's question by itself. On the house (`is_house`) what the manager keeps is the house's.

**More than one that fits.** With `ask: true`, `ovos.lists.items.get` doesn't choose: `{"ok": false, "error": {"code": "ambiguous", "lists": [list…]}}`, and the skill asks which. Without it the house's comes first, as before.

**The shopping list.** With `default: true` the list chosen for this device (`ovos.lists.default.set`, or the control panel) is meant, wherever it is; when none is chosen, the one with that name (or one of `names`).

**Something can't be reached.** `away` – in `ovos.lists.get`'s answer, and in a `not_found` or `source_unavailable` error – names what couldn't be asked ("Home Assistant"), so a skill says so instead of making the list again somewhere else. A source nobody set up (`not_connected`) is left out quietly.

### 3.3 Changes

`ovos.calendar.changed` and `ovos.lists.changed` `{"ids": […]}` when something changed – here, at a source, or on another of your devices (a source tells the manager at once, or when asked: `poll()`) – events in peers' sense: they go to whoever borrows.

### 3.4 Administration (control panel)

`ovos.calendar.sources.get` → `{"sources": [{"name", "display_name", "enabled", "status", "built_in", "config", "has_secrets"}], "default_calendar"}`; `ovos.calendar.source.update` `{"name", "enabled"?, "config"?, "secrets"?}` (the source is started again with them); `ovos.calendar.default.set` `{"calendar"}` (admin). A source with several calendars (ICS addresses) keeps them in its own config.

The page in [ovos-control-panel](https://github.com/OpenVoiceOS/ovos-control-panel) (`controlpanel.json`, *Kalender*) uses its own messages, `ovos.calendar.panel.*`: the calendars (rename, delete, make default), a new calendar or schedule (kind, whose, a cycle of 1–4 weeks, when it starts and ends), the schedules' entries – filled in one at a time: week of the cycle, weekday, from, to, what; the manager makes each a weekly repeat of the cycle – calendar addresses (when ics is installed), connecting a CalDAV server (address, user, password – when caldav is installed) and another Home Assistant than the device's own (address, token – when homeassistant is installed, under Advanced), and the sources. A grid to fill a whole cycle in at once would be a block of its own in the panel – later. Never lent (peers' `admin` isn't offered by default). Secrets are kept by the manager and never answered.

## 4. Sharing: one device, your devices, the house

- **Yours, everywhere you are:** your calendars, lists and schedules are the `my` source. Built in, it keeps them on the device; with ovos-calendar-plugin-sync they follow you to every Emkay of yours – the work PC knows what the bedroom Emkay was told – sealed, with no server.
- **The house** lends `ovos.calendar` and `ovos.lists` with peers: the family calendar, the shopping list, the household's schedules – from the house's own sources (`my` on the house, Home Assistant, Nextcloud …) – only the house needs their logins, and its sources' ids are lent as they are (`house:homeassistant:calendar.familien/…`), so a borrowed event can be changed and removed too. The permits are the house's – a child's Emkay may read the family calendar and add to the shopping list without moving appointments, if the house says so.
- **The house's stays in the house.** A device outside the house (the work PC) doesn't see the family's calendar or lists: peers lends on the LAN only, and copying the house's data into a person's sync would be one more sync with its own problems (how fresh, what was added away from home). Decided: not for now. A family that keeps its calendar in a service reachable from anywhere (Google, Microsoft, Nextcloud, Home Assistant with remote access) can give the work PC that same source directly.
- **The house as a source.** A device with a manager of its own still wants the house's: its manager has **the house** as one more source (`house`, built in, `owner: "house"`, started where ovos-PHAL-plugin-peers is). It asks the contract with the mark `context.peers_borrow: true`; peers sends only marked requests to the house that lends `ovos.calendar` and `ovos.lists` *alongside* (peers' SPEC.md 2.3) and answers them on `<request>.response.borrowed`, so no skill waiting for this device's answer takes the house's. The local manager never answers a marked request. Nobody lending: peers says `not_borrowed` at once, and the source is quiet for a minute. The house's changes come as its `ovos.calendar.changed` / `ovos.lists.changed` (with `context.peers.from`) and are said again here with `house:` ids. Then "what are we doing today?" is answered once, from your calendar and the family's.
- **A device without a manager** that only borrows simply gets the house's answers as the contract.

## 5. Sources

### 5.1 Packaging

- One repo and one pip package per source: `ovos-calendar-plugin-<source>`, Apache-2.0, found through the entry point group **`opm.calendar`** (shaped like OPM's own, as `opm.home`). `my` is built into the manager.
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
    def list_places(self) -> list: ...   # where it can make a new list
    def poll(self) -> list: ...      # ids changed since last time -> ovos.calendar.changed
```

Fetching and caching are the source's own; the manager asks and merges.

### 5.3 The first sources, in order

1. **my** (built in) – yours: calendars, schedules and lists in a file on this device, one record per calendar, event, list and item, each with the time it changed, a removed one kept as removed. A plugin may take a built-in source's place (`opm.calendar` entry point with the same name): **ovos-calendar-plugin-sync** keeps the same records with ovos-PHAL-plugin-sync's messages for skills (`ovos.sync.set` / `ovos.sync.get`, ns `ovos-PHAL-plugin-calendar`), newest change wins, so they follow you to all your devices – what was kept before is given to sync when it answers.
2. **alerts** – what ovos-skill-alerts holds on this device: its reminders, events and lists, read with `ovos.alerts.get_alerts` (works today); reminders made and cancelled with `ovos.alerts.create` / `.cancel` (#508).
3. **ics** – a calendar address, read only: school (if its system gives one), sport, the bin collection, holidays.
4. **homeassistant** ([ovos-calendar-plugin-homeassistant](https://github.com/emkay-voice/ovos-calendar-plugin-homeassistant)) – Home Assistant's calendar and to-do entities, which already bring Google, CalDAV, Microsoft 365, Todoist, Bring! and more: little work, a lot gained, for a house with Home Assistant. The same login as the home's Home Assistant brand (its own address and token, a credentials file such as Emkay Home's `ha.json`, or ha-link's). Read with the REST API; written as far as each entity's `supported_features` allow – items with the `todo` services, events over the WebSocket API (`calendar/event/*`, the only place they can be changed or removed). Home Assistant changes a repeating event from the occurrence asked about on (`THISANDFUTURE`); removing removes the series. A new list is made as a *Local to-do* there, when the login is an administrator's. A list another service brings says so (`where`: "Todoist").
5. **caldav** ([ovos-calendar-plugin-caldav](https://github.com/emkay-voice/ovos-calendar-plugin-caldav)) – Nextcloud, iCloud, Fastmail, Radicale … directly (a house without Home Assistant). A collection that keeps events is a calendar, one that keeps tasks a list, one that keeps both is both. Events read and written (repeats, exceptions and moved occurrences as the server keeps them; changing a repeat changes the series; new ones in the device's zone); items added, ticked off, renamed, removed. Calendars and lists are made on the server.
6. **google** and **msgraph** (Outlook calendar, Microsoft To Do) – last: both need OAuth, which for a house you run yourself means making your own app keys there, as Home Assistant asks. Until then, Home Assistant's Google and Microsoft 365 integrations bring them (4).

homeassistant and caldav say what changed when the manager polls (the coming month of each calendar, each list), and both are tested lent by the house through peers (part 4): a device with its own manager borrows them alongside, and an item added or an event moved there lands in Home Assistant or on the server.

## 6. The skills

All speak the contract only, so they work on any OVOS with the manager – with Emkay's screens, a control-panel page, an icon and every Emkay language, like the exercise coach:

- **ovos-skill-calendar** – "what are we doing today / this weekend?", "when is Sonia picked up from sport?", "put the dentist in the calendar on Tuesday" (yours or the family's), one answer from every calendar, the day on the screen. "Remind me an hour before" goes to alerts (`ovos.alerts.create`).
- **ovos-skill-lists** – "put milk on the shopping list", "what's on it?", "take milk off", the list on the screen to tick off – yours, or the house's shared by the whole family.
- **ovos-skill-schedule** – "what does Emil have tomorrow?", "when is Emil off on Friday?", "is Mum working on Saturday?", the cycle's grid on the screen, filled in on the panel.

**Who answers what.** One sentence, one skill:

| Skill | Answers |
|---|---|
| ovos-skill-alerts (as it is) | what rings: "set an alarm", "a timer for 10 minutes", "remind me to call mum at 9", "when is my next alarm?" |
| ovos-skill-calendar | the calendar: "what are we doing today?", "when is Sonia picked up from sport?", "put the dentist in the calendar on Tuesday", moving and cancelling appointments |
| ovos-skill-lists | lists: "put milk on the shopping list", "what's on it?", "take milk off" |
| ovos-skill-schedule | schedules: "what does Emil have tomorrow?", "is Mum working on Saturday?" |

Where our skills are installed, alerts' own calendar and list intents are left out with OVOS' own `intents.blacklisted_intents` (alerts' `create_event`, `create_list`, `add_list_subitems`, `query_list_names`, `query_list_entries`, `delete_list_entries`, `delete_list`, `calendar_list`). What alerts held before stays readable through the alerts source. On an OVOS without our skills, alerts works as always. One intent can't be split: alerts' `list_alerts` answers both "when is my next alarm?" and "is there anything between Friday and Sunday?", so it stays alerts'; the calendar skill listens for calendar sentences ("what are we doing …", "what's in the calendar …").

## 7. Scope, decisions, open

**In 0.1:** the contract, the manager with the `my` and alerts sources, ics, homeassistant, caldav, the panel page (sources, default calendar, the schedules' grid), peers' presets for `ovos.calendar` and `ovos.lists`, then the three skills.

**Not this:** alarms and timers (alerts', on the device); waking devices to say a reminder (the house saying it on the devices – emkay-home#50).

**Decided:**
- the house is one more source on a device with its own manager, through peers' alongside offers (`house`);
- your own calendars, lists and schedules live in the `my` source; built in on the device, and on all your devices with ovos-calendar-plugin-sync – the manager stays plain OVOS and knows nothing of sync (alerts' own file isn't carried);
- alerts keeps what rings, and is a source for what it holds; our own skills for the calendar, lists and schedules; who answers what (6), with alerts' calendar and list intents left out where our skills are;
- the house's data stays in the house – not copied to devices outside it (4);
- as many calendars and schedules as wanted, each with an owner and maybe a person; a schedule is a cycle of whole weeks, what repeats yearly is a calendar (2.3);
- one manager for calendars and lists; sources as plugins (`opm.calendar`).

**Open:**

1. **#508** merged – until then the calendar skill can't set reminders in alerts ("remind me an hour before"); everything else works without it.
