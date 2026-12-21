# Polestar C3 compared to upstream

How Polestar C3 **0.7.0** (6 December 2026) differs from the project it was forked from, [kildahldev/unofficial-polestar-api](https://github.com/kildahldev/unofficial-polestar-api) **0.4.0-beta.3** (the [`v0.4.0`](https://github.com/kildahldev/unofficial-polestar-api/tree/v0.4.0) branch, 28 November 2026).

Both are Home Assistant integrations with the domain `polestar`, and both use the C3 gRPC backend the Polestar app uses. Fixes that both projects have are listed under [Taken from upstream](#taken-from-upstream) rather than as differences. The [changelog](../CHANGELOG.md) has the detail for each version.

## Added

### Controls

- **Lock with reduced alarm** button.
- **Boot lock**, and **Open boot** and **Close boot** buttons on cars with a power tailgate.
- **Air purification** switch.
- **Climate timers** (behind the Climate timers option):
  - a switch per slot, up to the 8 slots a car allows, to turn a timer on or off without deleting it;
  - switches and calendars named after their timer, as the app lists them (for example **Climate 07:00 Mon–Fri**);
  - **Next climate timer** sensor;
  - on cars with one timer (Polestar 4): **Climate timer departure time**, **Climate timer repeat weekly** and a switch for each day;
  - **Timer target temperature**, timer seat heating and battery preconditioning, on cars that have timer settings.
- Actions **`set_climate_timer`** (adds a timer in the first free slot) and **`change_climate_timer`** (changes a timer in place, only the fields given).

### Sensors

- Charging and climate:
  - **Charging schedule overridden** (charge now), with which charge-now button the app offers.
  - **Last charging error**, from the backend's error stream.
  - **Climate action**: Off, Heating, Cooling or Ventilating.
  - Climate switch attributes `action`, `started_at`, `ends_at`, and `errors` and `warnings` while the car reports them.
- Battery and warnings:
  - **Cold battery** and **Battery thermal event**.
  - **Alarm triggered**, **Engine coolant low**, and **Light status** with one attribute per light.
  - Brake fluid, washer fluid, 12V battery and service as problem binary sensors.
  - Tyre warning grade per wheel, and service urgency and reason attributes.
- Car and service:
  - **VIN** (with model year, market and type code), **Vehicle info** (the whole car record as attributes), **Battery capacity**, **Internet activation**.
  - **Service plan**: the prepaid service contract, as the app's Service screen shows it.
  - **Car images**: the app's studio pictures of the car, in its own paint and wheels.
  - **Air purification last cycle**.
- Status and location:
  - **Connection** (`Online`, `In use` or `Offline: <reason>`), **In use** and **Location address**.
  - **Last command**: Done, Delivered, Sent or Failed for the last command from Home Assistant, with the reason.
- **Average speed** sensors, read from the odometer now that Polestar has removed the dashboard service.
- **Weather condition**, with outside air quality and pollen at the car as attributes.

### Charging details

- The detailed charging states the app shows: charging en route, charging to minimum level, scheduled charging won't finish in time, discharging to home or devices (V2H/V2L), and so on.
- A `sync_status` on the charging schedule and climate timer switches, so a change the car hasn't applied yet is visible.
- Who last changed Target SoC and the charge current, and when (`changed_by`, `updated_at`).

### Software update

- Full release notes, the estimated install time and the scheduling window.
- When the current software was installed (`installed_at`).

### Car capabilities

- Entities appear only when the car record says the car supports the feature: charge locations, window and sunroof control, power tailgate, target SoC presets, seat and steering wheel heating, climate timers and timer settings, tyre pressure, air purification, honk and flash, light warnings.
- Entities the car never sends data for are hidden, and come back if it starts sending it.
- The Target SoC slider starts at the car's own minimum (upstream already follows the car's charge current range).

### Polling and streams

- Adaptive polling: a shorter interval while charging, driving or running the climate, and just after a trip.
- Live streams that wait between reconnections while the car is parked, and slow-changing data read less often. This cuts requests by thousands a day.
- The car's usage mode is streamed, not polled, so **In use** and **Connection** change within seconds of the car.
- A pause with backoff when Polestar answers "too many requests".
- Options for the active interval, the settings check interval, live updates on or off, climate timers on or off, and the registration plate.

### Other

- **Diagnostics download**: the redacted car record, fields nobody has mapped yet as `unknown_<n>`, a few read-only calls the integration doesn't poll, stream health, what the car doesn't support, API calls per method, and an event history of the last 24 hours.
- Command failures in plain English: car in use, offline since a given time, privacy mode on, another command in progress.
- Docs for [Live Activities](live-activities.md) and [using it with an AI assistant](ai-assistant.md).

## Changed

- **Name:** **Polestar C3**, to tell it apart from the GraphQL [`polestar_api`](https://github.com/pypolestar/polestar_api) integration.
- **Entity names** are translated and in sentence case, with Australian and UK wording: Boot, Bonnet, Lights and horn, Horn. Entity IDs stay the same on an update.
- **Enum states** show translated text in the frontend. The stored states are the same lowercase keys upstream uses.
- **Climate:** seat heating, steering wheel heating, temperatures and run time are attributes of the Climate switch, and the heating selects show the choice, instead of separate sensors.
- **Cabin PM2.5** (was the PM2.5 sensor) reports PM2.5 in µg/m³.
- **Time to charge for trip** (was Time to target), and the trip sensors say which trip they follow.
- **Charging status** waits 15 seconds before showing a mid-charge drop to idle while the car is still plugged in.
- **Charge and timer settings** are read every 30 minutes while the car is parked and unplugged, and every 5 while it is in use or plugged in. A change from Home Assistant shows at once.
- **The parked location** is polled instead of streamed (every 30 minutes, and after each trip). The live location stream stays.
- **The library is bundled** in the integration (`custom_components/polestar/vendor`) instead of installed from PyPI. Home Assistant installs only `httpx` and `grpclib`.
- **Device name** is the model and the last 6 characters of the VIN, so entity IDs never depend on the registration plate. Upstream uses the plate when the car has one.

## Fixed

These are fixed here and not in upstream 0.4.0-beta.3:

- **Sign-in:** accounts that Polestar ID sends to a one-time SMS code step get a clear message, and the integration stops signing in on its own (each attempt could text another code) until you sign in again.
- **Alarm triggered** sees a triggered alarm. The car reports it in an exterior field (15) that wasn't read.
- **Target SoC slider** starts at the car's own minimum (40 % on a Polestar 2) instead of 20 %.
- **Climate:**
  - The `action` no longer reads "ventilating" all the time on a Polestar 2.
  - A climate started by the car's keep climate shows as Keep climate.
  - Stopping the climate a few seconds after starting it no longer leaves it running.
- **Climate timers:**
  - Times use Home Assistant's time zone, not the operating system's (Docker installs without `TZ`).
  - A slot whose timer was switched off in the app can be used again.
  - A delete the car refused is reported as failed.
  - A one-off timer shows switched off as soon as the climate it started ends.
- **Open boot** and **Close boot** no longer warn that the command failed when the boot moves anyway.
- **Average speed** comes back, from the odometer.
- **Device tracker** state isn't rewritten on every update while the car stays put (from 0.7.1b2).

## Taken from upstream

These upstream fixes are in Polestar C3 too, credited in the [changelog](../CHANGELOG.md):

- the Keycloak login page (TheOriginal92, upstream #47) and the one-time-code hint;
- creating and editing climate timers from the calendar (Martin Leisssoo, upstream #41);
- the amp-limit command's delivery status (vladyspavlov, upstream #35);
- the start and stop charging reply, steering wheel heat levels and streamed values surviving a poll (ericyew);
- the charge current range from the car record;
- the installed software version instead of the offered one (upstream #43);
- the integration icon and logo (Rick van der Staaij, upstream #28).

## Removed

Entities in upstream 0.4.0-beta.3 that Polestar C3 doesn't have. On an update in place their registry entries are deleted at setup.

| Upstream entity | In Polestar C3 |
|---|---|
| Connected | **Connection** sensor |
| Charging (binary sensor) | **Charging status** sensor and **Charging** switch |
| Locked | **Lock** |
| Unlock trunk button | **Boot lock** |
| Pre-cleaning switch, Pre-cleaning running, and the runtime, start reason and error sensors | **Air purification** switch and its attributes |
| Climate current temperature, target temperature, heat or cool action, and seat and steering wheel sensors | **Climate** switch attributes, **Climate action**, and the heating selects |
| PM2.5 | **Cabin PM2.5** |
| Target SoC sensor | **Target SoC** number |
| 12V battery, brake fluid, washer fluid and service warning sensors | problem binary sensors of the same names |
| Market and Model year sensors | attributes of the **VIN** sensor |
| Last command error | **Last command** |
| Data sharing, Location sharing and Privacy setting | removed; a refused command says when privacy mode is on |
| Sunroof | removed (the Polestar 2 has none) |

The library's PCCS backend profile is also removed, so it is C3-only. Upstream's integration doesn't use PCCS either, so this only matters to scripts that use the library directly. [backends.md](backends.md) explains why.

## Switching between them

Both use the domain `polestar` and the same unique IDs (`<VIN>_<key>`), so only one can be installed at a time.

**Updating in place** (replacing upstream's files with Polestar C3's) keeps the config entry, entity IDs and history. Removed entities are cleaned up, and their data moves to the entities in the table above.

**Removing one and adding the other** starts from scratch:

- **Entity IDs change.** The device is named from the VIN, not the plate, so a car with a plate gets IDs like `polestar_2_abc123_…` instead of `polestar_2_<plate>_…`. Automations, dashboards and history tied to the old IDs don't follow.
- **Climate timers start off.** The Climate timers option is off on a new install, so no timer entities appear until you turn it on. An update turns it on for you if a timer calendar was enabled.
- **Options start at the defaults:** idle interval, active interval, settings check interval and live updates.
- **Automations need checking** where they use upstream entities from the table above.
