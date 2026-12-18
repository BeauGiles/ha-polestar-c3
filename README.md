# Polestar C3 — Home Assistant integration

[![Open your Home Assistant instance and open this repository in the Marketplace (HACS on 2026.10 or older).](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=BeauGiles&repository=ha-polestar-c3&category=integration)
[![Open your Home Assistant instance and start setting up this integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=polestar)
[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Native Home Assistant custom integration for Polestar cars on Volvo Cars' C3 platform, using the same services as the Polestar app. Battery, location, doors, locks, climate, charging settings and more, with live updates streamed from the car's cloud and commands sent back through the same channel.

The matching integration for Volvo cars is [Volvo C3](https://github.com/BeauGiles/ha-volvo-c3). The two talk to the same backend and share entity names, states and behaviour.

For a dashboard, use [Volvo Car Card](https://github.com/BeauGiles/ha-volvo-card), which works with this integration and shows the car the way the app does. See [Dashboard card](#dashboard-card).

> [!WARNING]
> **Unofficial and unsupported.** This is a community project. It is **not made, endorsed or supported by Polestar or Volvo Cars**. It uses the same private services as the Polestar app, not an official API, and they can change or be blocked at any time without notice.
>
> **Check the official option first.** If you live in Austria, Belgium, Luxembourg, Denmark, Estonia, Finland, France, Germany, Iceland, Ireland, Italy, Latvia, Lithuania, the Netherlands, Norway, Portugal, Spain or Sweden, Polestar offers an official [Data Portal](https://data-portal.polestar.com). It is read only. Use it if reading your car's data is all you need. Use this integration where it isn't available, or if you want to control the car.

> [!NOTE]
> **Why "Polestar C3"?** The name tells this integration apart from the web-based GraphQL [Polestar API](https://github.com/pypolestar/polestar_api) integration (`polestar_api`). This one uses the C3 gRPC services that the Polestar app itself uses, which is why it has live streams, command results and the car's own capability flags. You do not need `polestar_api` alongside it.

## Supported cars

Built and tested on a **Polestar 2**. The integration implements the C3 backend, so other models should work, but features differ between them and not every model has been tested. The integration asks the car which features it supports and hides the rest, so a missing entity usually means the car doesn't offer it.

Reports of what works and what doesn't on your model are welcome. Please [open an issue](https://github.com/BeauGiles/ha-polestar-c3/issues).

## Features

[Volvo C3](https://github.com/BeauGiles/ha-volvo-c3) and Polestar C3 talk to the same Volvo Cars C3 platform, so most features are the same. Both READMEs share this table, each with its own integration in the first column.

✅ supported · 🧪 experimental (limited testing: see [TESTING.md](TESTING.md) to help confirm it) · ◐ only on cars that report it · ➖ not available

### Read

| Feature | Polestar C3 | Volvo C3 |
| --- | :---: | :---: |
| State of charge, range | ✅ | ✅ |
| Charging status, power, current, voltage, charger connection | ✅ | ✅ |
| Charging type, charger power status | ✅ | ✅ |
| Time to full charge | ✅ | ✅ |
| Time to charge for trip, time to minimum SoC¹ | 🧪 | 🧪 |
| Charge port², plugged in | ✅ | ✅ |
| Charging schedule overridden³ | ✅ | ✅ |
| Last charging error⁴ | ✅ | ✅ |
| Last command (how the car or Volvo answered the last command sent from Home Assistant: sent or failed with the reason; done or delivered when the reply says so) | ✅ | ✅ |
| Saved charge locations, "at charge location" | 🧪 ◐ | 🧪 ◐ |
| Location, with address | ✅ | ✅ |
| Parked location | ✅ | ➖ |
| Altitude, heading, speed⁵ | ◐ | ➖ |
| Doors (and any door open), windows, bonnet, boot | ✅ | ✅ |
| Sunroof | ➖ | ◐ |
| Central lock, boot lock | ✅ | ✅ |
| Alarm triggered, In use, Online, Connection, unavailable reason | ✅ | ✅ |
| Odometer, trip meters, average consumption, average speed (manual and auto trip) | ✅ | ✅ |
| Fuel amount, fuel level, fuel range, average fuel consumption⁶ | ➖ | 🧪 |
| Outside temperature | ✅ | ✅ |
| Weather condition at the car (cloudy, partly cloudy, sunny, rainy, snowy) | ✅ | ✅ |
| Outside air quality and pollen at the car, as attributes of Weather condition (good, moderate or poor; the index where the provider gives one; PM2.5, PM10, NO₂, O₃, CO, SO₂ with their levels; each pollen type, none to very high). Read hourly | ✅ | ✅ |
| Service required (with urgency), days, distance and engine hours to service | ✅ | ✅ |
| Service plan⁷ | 🧪 | ➖ |
| Tyre warning, per-wheel grades | ◐ | ◐ |
| Per-wheel tyre pressures | ◐ | ◐ |
| 12V battery, brake fluid, washer fluid | ✅ | ✅ |
| Light status: on when any light has failed, with one attribute per light the car reports (`ok`, `failure` or `unknown`): turn indicators, beams, fog, brake, position, daytime running, registration plate and, where the car has them, reverse, cornering, concealable headlamp and side marker lights | ✅ | ✅ |
| Battery thermal event⁸ | 🧪 | 🧪 |
| Cold battery status⁹ | ◐ | ◐ |
| Battery energy available, energy gain when warm, discharge power limit⁹ | 🧪 ◐ | 🧪 ◐ |
| Engine coolant low | ✅ | ✅ |
| Oil level (combustion cars) | ➖ | ◐ |
| Climate active, status and time remaining | ✅ | ✅ |
| Climate action (heating, cooling, ventilating) and why the car stopped or refused it | ✅ | ✅ |
| Engine remote start status, why a start was refused | ➖ | 🧪 ◐ |
| Cabin PM2.5 | ✅ | ✅ |
| Air purification last cycle¹⁰ | ✅ | ✅ |
| Cabin air filter rating (excellent, good, moderate or poor) and a replacement alert at moderate or poor⁹ | ➖ | 🧪 |
| Software version | ✅ | ✅ |
| Software installed (when the current software was installed) | ✅ | ✅ |
| Driving journal: last trip, trips and distance this month (opt in) | ➖ | ✅ |
| VIN, vehicle info, registration plate | ✅ | ✅ |
| Car images (every picture of the car as built, as the app shows it, for Lovelace cards) | ✅ | ✅ |

1. Time to charge for trip is probably set by the car's navigation when the next leg needs a charge (the car's field is the charging time to a target distance). Time to minimum SoC is for the minimum SoC setting of a saved charge location. Neither car has sent a value yet.
2. Charge port is hidden on the Polestar 2, XC40 and C40, where it always reads closed. On a Volvo with an engine it is called Fuel filler flap.
3. On while charging was started now in spite of the charging schedule (the app's Charge now button, or turning on the Charging switch).
4. Which setting the car couldn't apply, and why. Listened for while the car is plugged in and for 5 minutes after a command from Home Assistant.
5. The Polestar 2 does not send them.
6. Petrol and plug-in hybrid cars. Fuel level needs the car to report its tank size.
7. Prepaid service contract: products, end dates and mileage limits.
8. High-voltage battery safety warning.
9. Hidden on cars that do not send it, such as the XC40 and Polestar 2.
10. Start time and air quality index.

### Control

| Feature | Polestar C3 | Volvo C3 |
| --- | :---: | :---: |
| Lock, unlock, lock with reduced alarm | ✅ | ✅ |
| Boot lock (unlock the boot only) | ✅ | ✅ |
| Open and close boot (power tailgate) | ✅ | ✅ |
| Flash lights, horn, lights and horn | ✅ | ✅ |
| Open and close all windows | ✅ | ✅ |
| Open and close the sunroof¹¹ | ➖ | ✅ |
| Start and stop climate | ✅ | ✅ |
| Climate target temperature | ◐ | ◐ |
| Seat and steering wheel heating | ◐ | 🧪 ◐ |
| Engine remote start and stop, run time¹² | ➖ | 🧪 ◐ |
| Air purification | ✅ | ✅ |
| Target SoC, charging amp limit | ✅ | ✅ |
| Target SoC mode (daily, long trip, custom) | ◐ | 🧪 ◐ |
| Charging schedule: switch, start and end times | ✅ | ✅ |
| Actions: start climate with settings, set and clear the charging schedule | ✅ | 🧪 |
| Start and stop charging | ✅ | ✅ |
| Parking climate timers: switches and next timer (opt in) | ✅ | ✅ |
| Parking climate timers: calendars (opt in) | ✅ | ✅ |
| Parking climate timers: temperature, heating, battery preconditioning (opt in) | ◐ | 🧪 ◐ |
| Software update: schedule, install, cancel | ✅ | 🧪 |
| Manage saved charge locations (services) | 🧪 ◐ | ➖ |

11. Cars with an opening sunroof. All Polestars have a fixed glass roof.
12. Petrol, diesel and plug-in hybrid cars that report it. Hidden on electric cars.

### Behaviour

| Feature | Polestar C3 | Volvo C3 |
| --- | :---: | :---: |
| Clear error when a command is refused¹³ | ✅ | ✅ |
| Live updates streamed from the car's cloud | ✅ | ✅ |
| Adaptive polling¹⁴ | ✅ | ✅ |
| Entities hidden for features the car doesn't have | ✅ | ✅ |
| Reconfigure flow, diagnostics download | ✅ | ✅ |
| Demo mode | ✅ | ➖ |
| More than one car (one entry per car) | ✅ | ✅ |

13. Offline, privacy mode, in use, busy or timed out.
14. Polls faster while driving or running the climate, and while charging if the battery isn't streaming.

> [!CAUTION]
> These commands act on a real car. You are responsible for how you use them and for any automations you build on them.

## Entities

| Platform | Examples |
| --- | --- |
| Sensor | State of charge, range, charging status, charger connection, Cold battery, climate status, Climate action, odometer, service sensors, tyre pressures, software version, Software installed, Connection, Vehicle info, Service plan (only when Polestar has one for the car), Car images, Last charging error, Last command, Air purification last cycle, Next climate timer (climate timers option) |
| Binary sensor | Online, In use, Any door open, Climate active, Engine coolant low, Plugged in, Charging schedule overridden, Alarm triggered, Tyre warning, Service required, 12V battery status, Brake fluid, Washer fluid, Light status, Battery thermal event, doors, windows, bonnet, boot, charge port (not on a Polestar 2) |
| Device tracker | Location, Parked location |
| Lock | Lock, Boot lock |
| Switch | Climate, Charging, Charging schedule, Air purification, Climate timer 1 to 8 (climate timers option), repeat weekly and days (cars with one timer) |
| Number | Target SoC, Charging amp limit, Climate target temperature, Timer target temperature (climate timers option, cars with timer settings) |
| Select | Seat and steering wheel heating, Target SoC mode, timer heating and battery preconditioning (climate timers option, cars with timer settings) |
| Button | Flash lights, Horn, Lights and horn, Lock with reduced alarm, Open and Close windows, Open and Close boot, Refresh |
| Time | Charging schedule start and end, Climate timer departure time (climate timers option, cars with one timer) |
| Calendar | Parking climate timer slots, up to eight (climate timers option; in the Configuration category) |
| Update | Software update |

Entity IDs come from the device name when the car is first added: the model and the last 6 characters of the VIN, for example `sensor.polestar_2_123456_battery_level`. They never depend on the registration plate, which is shown on the device and the Vehicle info sensor. Which entities appear depends on what the car supports.

## Install

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=BeauGiles&repository=ha-polestar-c3&category=integration)

### Home Assistant 2026.11 or newer (Marketplace)

From 2026.11, HACS is built into Home Assistant as the **Marketplace**. The first badge at the top opens this repository in the Marketplace: select **Install**, and setup starts straight away.

Without the badge:

1. Go to **Settings → Marketplace**. (Administrators only, and GitHub must be connected to add a repository.)
2. In the upper-right corner, select **Add from link**.
3. Under **GitHub link**, enter `BeauGiles/ha-polestar-c3` and select **Add**. If you're asked for a **Type**, choose **Integration**.
4. Open **Polestar C3** and select **Install**. Setup starts without a restart. If it doesn't, go to **Settings → Devices & Services → Add Integration → Polestar C3**.

If Home Assistant needs a restart, it says so under **Settings → System → Repairs**.

### Home Assistant 2026.10 or older (HACS)

Requires [HACS](https://hacs.xyz/). The first badge at the top adds this repository to HACS. Once it is installed, the second one starts setup.

1. In HACS, open **⋮ → Custom repositories**.
2. Add `https://github.com/BeauGiles/ha-polestar-c3` with category **Integration**.
3. Find **Polestar C3** in HACS and select **Download**.
4. Restart Home Assistant.
5. Go to **Settings → Devices & Services → Add Integration → Polestar C3**.

### Manual

1. Download `polestar.zip` from the [latest release](https://github.com/BeauGiles/ha-polestar-c3/releases/latest) and unzip it into `config/custom_components/polestar/`.
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → Polestar C3**.

### Sign in

Enter your Polestar ID email and password. The integration finds the cars on your account and lets you pick one. Each entry sets up one car, so to add a second car add the integration again and pick the other one.

> [!TIP]
> **Car not listed?** This is normal if the account isn't the car's owner (a secondary user or guest). Check that the owner has shared the car with this account, then enter the VIN (choose **My car is not listed** if other cars are shown). Entering a VIN doesn't give an account access to the car: setup checks the VIN looks right and that the account can read the car before saving. An entry set up this way is titled with the model and year, for example **Polestar 2 2026**. Using a secondary account that has been given access to your car, not your main account, is a good idea.

> [!NOTE]
> **Demo mode:** tick **Demo mode** on the first step and enter any VIN to get a fake car with static data and no connection to Polestar.

### Updating

> [!IMPORTANT]
> After updating, **restart Home Assistant**. A reload is not enough. Read the [changelog](CHANGELOG.md) first, because some updates change sensor states or remove entities.

## Options

Open **Settings → Devices & Services → Polestar C3 → Configure**.

- **Polling interval** (default 10 minutes): how often data that is not streamed is fetched, such as charging settings, odometer, charge locations and weather.
- **Active polling interval:** a shorter interval used while the car is being driven or running climate, for a few minutes after a trip, and while charging if the live battery stream isn't working (when it is, the stream already pushes the charge level).
- **Settings check interval** (minutes, default 30, between 5 and 60): how often the charge and timer settings are read while the car is parked and unplugged. Every 5 minutes while it is in use or plugged in. A change made in Home Assistant shows at once; one made in the Polestar app shows within this time.
- **Live updates** (default on): keep connections open so changes arrive as they happen. Turn off to poll only, with no streams.
- **Climate timers** (default off): the car's parking climate timers, as set in the Polestar app or the car. Adds a **Climate timer** switch and a **Parking climate timer** calendar per slot (as many as the car allows, up to eight; a Polestar 2 allows eight; three if the car doesn't say; none on a car without timers), a **Next climate timer** sensor and the `set_climate_timer`, `change_climate_timer` and `delete_climate_timer` actions. A switch turns its timer on or off without changing it, as in the app; its attributes give the time, days, repeat and whether the car has the change yet (`sync_status`). Each switch and calendar is named after its timer, as the app lists them (**Climate 07:00 Mon–Fri**, **Climate 16:00 Sun (once)**), and the name follows the timer when it changes; entity IDs stay `climate_timer_1` and so on. Empty slots (**Climate timer 3 (empty)**) are hidden, and show again when a timer is added to them, from the app or with `set_climate_timer`. The timers are not read at all while the option is off. Timer temperature and seat and steering wheel heating appear only on cars whose record says they have timer settings (a Polestar 2 doesn't: it always uses 22°C); battery preconditioning is experimental, as the Polestar app never sets it. If you used a timer calendar before 0.6.11b6, the option was turned on for you.
  - A car with one timer (a Polestar 4) also gets **Climate timer departure time**, **Climate timer repeat weekly** and a switch for each day, to set the timer as in the app. A timer that doesn't repeat runs the next time the clock shows its departure time. The day switches are unavailable unless it repeats weekly.
- **Registration plate** (optional): shown on the device.

Battery, location, doors and locks, and the car's usage mode are streamed in real time, so polling mainly covers the rest. **In use** and **Connection** follow the usage mode stream, so they change within seconds of the car being unlocked or driven. A streamed value is only polled when its stream has stopped, or every 30 minutes as a safety net. The backend ends each stream after about 2 minutes; while the car is parked and idle the integration waits 5 minutes before resubscribing (15 for the odometer and location, which don't change while parked; at once when something happens), since each resubscribe is a request. Charging alone only keeps the battery and charging error streams resubscribing at once; the rest wait as if parked. The charging error stream is only open while the car is plugged in or just after a command, since a charging error can't happen otherwise. While the car is being driven, the odometer, climate and air purification streams wait until the trip ends (they only change at the start or end of a trip; the poll still reads them). The doors and locks stream is the lookout: it resubscribes after 30 seconds even while parked, so a door, unlock or the alarm shows within about 30 seconds and wakes the rest. Data that changes slowly is read less often than the poll: weather, health and the trip dashboard every 15 minutes (weather and health every 5 and the dashboard every poll while the car is in use), charge and climate timer settings every 30 minutes while parked and unplugged (the Settings check interval option; every 5 while in use or plugged in; a change made from Home Assistant shows at once), the parked location every 15 minutes (every poll while in use, and 1 and 3 minutes after a trip ends), the charge now override every poll while plugged in (hourly otherwise), charge locations every 15 minutes (and whether the car is at one only when it has saved locations), software updates, connectivity, and outside air quality and pollen hourly, and the car record (capabilities) daily. What the car answers "not supported" to is remembered for that car across restarts, so startup doesn't ask again; it is re-checked daily. The **Refresh** button reads all of it at once, re-checks features the car didn't support, and re-reads the car record.

A car that reports it is unreachable (power saving or no internet) for an hour is polled at three times the idle interval (at most every 30 minutes). If Polestar answers "too many requests", polling pauses for 5 minutes, doubling each time it happens again, up to an hour. Diagnostics show how long ago each value was polled and how often that happened.

## Services

The integration registers services for the parts of the Polestar API that do not fit a single entity:

- `polestar.start_climate`: start the climate now. Its temperature and seat and steering wheel heating apply only on cars that let you set them remotely; a Polestar 2 ignores them and always uses 22°C.
- `polestar.set_charge_timer`: set the charging schedule: when charging starts and stops while plugged in. Only the fields you give change.
- `polestar.clear_charge_timer`: remove the charging schedule, so the car charges as soon as it is plugged in.
- `polestar.create_charge_location`: save the car's current position as a charge location with its own charging settings.
- `polestar.update_charge_location`: change a saved charge location. Only the fields you give change.
- `polestar.delete_charge_location`: delete a saved charge location.
- `polestar.schedule_ota`: schedule the downloaded software update to install later. The car must be parked and not in use when it starts.
- `polestar.cancel_ota`: cancel a scheduled software update.
- `polestar.set_climate_timer`: add a new timer (target the car, or any of its entities such as a Climate timer switch): ready time (when you plan to leave; the car is ready by then), days, repeat weekly (off runs it once, on the next of the days) and on or off. It always adds, in the car's first empty slot (the car puts a new timer there whichever slot it's sent), and says so when all slots are in use.
- `polestar.change_climate_timer`: change a timer in place (target its Climate timer switch or timer calendar). Give only what changes: ready time, days, repeat weekly, on or off. On a car with one timer slot (a Polestar 4), this is how its timer changes, as `set_climate_timer` only adds.
- `polestar.delete_climate_timer`: target a Climate timer switch or timer calendar, or give a `timer_id`

The three climate timer actions need the climate timers option turned on. Details and fields are in **Developer tools → Actions**.

Using Claude, Gemini or Home Assistant Assist with the timers and climate: see [Using with an AI assistant](docs/ai-assistant.md), with a prompt to paste and an example script.

## Dashboard card

[Volvo Car Card](https://github.com/BeauGiles/ha-volvo-card) shows the car on a dashboard the way the app does: its own pictures in its own colour, battery and range, what's open, charging, climate, climate timers, the outside weather and the main controls. It's made for this integration (climate timers and the outside weather need 0.7.0 or later). Install it from HACS as a custom repository, category *Dashboard*, then add the card from the dashboard editor.

<img src="https://raw.githubusercontent.com/BeauGiles/ha-volvo-card/main/assets/screenshot-polestar-2.jpg" alt="Polestar 2 cards: the Polestar layout while charging, and the Volvo layout with a door and a window drawn open" width="420">

## Notifications and Live Activities

Example automations for a charging and a climate (preconditioning) Live Activity on iOS and Android: see [docs/live-activities.md](docs/live-activities.md).

## FAQ

**The charging switch doesn't do anything.**
It uses the same start and stop override calls as the Polestar app, which only override an *active* charging schedule. If no schedule is active and the car is charging freely, there is nothing to override. A reliable way to stop a free charge is to set a charging schedule that excludes the current time, or to set the target SoC below the current level.

**Setup or reauth says Polestar wants this account to finish a step first.**
Since late November 2026 some Polestar ID accounts are asked for one more step after the password, usually a one-time code sent by text message to verify the phone number. It happens once per account. Home Assistant can't enter the code, so sign in once at [polestar.com](https://www.polestar.com) or in the Polestar app with the same account, enter the code there, then try again in Home Assistant. Accepting new terms works the same way. Until then, the integration stops signing in on its own, so it won't keep sending you codes.

**Which cars have been tested?**

| Car | Market | Reported by | Notes |
| --- | --- | --- | --- |
| Polestar 2 | Australia | maintainer | Everything in the tables above except where marked ➖ or ◐. No cold battery status, altitude, heading or speed |

Polestar 3 and 4 use the same platform and should work; several of the fixes taken from upstream were checked on a Polestar 4. [Open an issue](https://github.com/BeauGiles/ha-polestar-c3/issues/new/choose) with **Car report** to add yours.

**An entity is missing, or says "Disabled by integration".**
The integration hides entities for features the car says it doesn't have, or that it never sends data for (for example tyre pressures on a car without TPMS, or the climate settings on a car without rear seat settings). The Polestar 2 sends no average speed and no cold battery status. These are disabled, not deleted, and come back by themselves if the car starts sending the data.

**Does this wake the car or drain the 12V battery?**
No. Streaming and polling read what Polestar's cloud already has; the car sends updates when it chooses. Only commands (lock, climate, charging and so on) reach the car itself.

**How can I tell AC from DC charging?**
The **Charging type** sensor reads None, AC, DC or Wireless. **Charger power status** says whether the charger is supplying power.

**Can I use this alongside another Polestar integration?**
Yes. Other Polestar integrations, such as [pypolestar's `polestar_api`](https://github.com/pypolestar/polestar_api), use a different domain, so both can be set up at once. Each one signs in to Polestar ID on its own, so giving each its own account (a secondary account with access to the car) keeps them from getting in each other's way. There is no official Polestar integration in Home Assistant.

**Something stopped working.**
Download diagnostics from **Settings → Devices & Services → Polestar C3 → ⋮ → Download diagnostics**. It is redacted (no VIN, email, password, registration plate or GPS). It includes an **event history** of the last 24 hours (streams connecting and closing, usage mode changes, poll interval changes and more, up to 5,000 lines), each stream's status, what the car doesn't support, and a count of API calls per endpoint. Download it straight after something goes wrong, such as **In use** showing late: the event history shows what led up to it, with no need to turn on debug logging first. Attach it to an issue.

## For developers

The code that speaks to Polestar's servers is a Python library in `src/polestar_api`. It is bundled into the integration in `custom_components/polestar/vendor`, so Home Assistant needs no extra install. Run `python scripts/sync_vendor.py` after changing it, and `uv run pytest` for the tests.

The upstream project publishes an [API reference](https://kildahldev.github.io/unofficial-polestar-api/) for the library, with all methods, models and enums. This fork has changed since it was taken (for example, the older PCCS backend was removed), so treat the reference as a guide and check the code in `src/polestar_api` for the details. [docs/backends.md](docs/backends.md) explains how the C3 and PCCS backends relate, and why this fork is C3-only.

A design for sharing this library with Volvo C3 is in the [Volvo C3 repository](https://github.com/BeauGiles/ha-volvo-c3/blob/main/docs/design-shared-c3-library.md).

## Credits

This started as a fork of [kildahldev/unofficial-polestar-api](https://github.com/kildahldev/unofficial-polestar-api) (MIT) and has since been reworked. [Compared to upstream](docs/compared-to-upstream.md) lists what's different. Thanks to its author and the contributors whose fixes were taken from the upstream project: mvillarejo, ericyew, Martin Leisssoo (`MartinLeisssoo`), vladyspavlov, Rick van der Staaij (`rick-nu`) and TheOriginal92. See the [changelog](CHANGELOG.md) for what came from where.

## ☕ Support

If this saved you some time and you'd like to support me, you can leave a tip at [b3.au/tip-jar](https://b3.au/tip-jar).

## License

MIT, see [LICENSE](./LICENSE).

## Disclaimer

This project is independent. It is not affiliated with, authorised by, endorsed by or supported by Polestar, Volvo Cars, or any of their subsidiaries. "Polestar", "Volvo" and related names and logos are trademarks of their owners and are used only to say which cars this works with.

> [!WARNING]
> **Unofficial access.** It was built by reverse engineering how the Polestar app talks to the C3 platform's servers. It does not use an official, published API. The services can change at any time, with no warning and no migration path.

- **Terms of service.** Using it may breach the Polestar or Volvo Cars terms of service, and could lead to your account being limited or blocked. Consider using a secondary account that has been given access to your car.
- **It controls a real car.** Commands such as lock, unlock, start climate and start or stop charging act on your actual vehicle. You are responsible for how you use them, and for automations you build on them. Do not rely on this for anything safety critical.
- **Your credentials.** Sign-in tokens are stored in your Home Assistant configuration. Protect your Home Assistant backups and access accordingly.
- **No warranty and no support from Polestar or Volvo.** Use it at your own risk. It is provided as is, as set out in the licence. The authors are not responsible for any consequences of using it, including vehicle malfunctions, warranty implications or account restrictions. **Please do not contact Polestar, Volvo Cars or a dealer for help with this integration**; open an issue here instead.

### Official options

If you live in Austria, Belgium, Luxembourg, Denmark, Estonia, Finland, France, Germany, Iceland, Ireland, Italy, Latvia, Lithuania, the Netherlands, Norway, Portugal, Spain or Sweden, you can use Polestar's official [Data Portal](https://data-portal.polestar.com). This integration exists for people outside those countries, or who need something the official option doesn't provide. The Data Portal is read only, so it can't lock, unlock, start climate or change a timer.

There is also an archived Home Assistant integration for the Data Portal, [lvlie/ha_polestar-data-portal](https://github.com/lvlie/ha_polestar-data-portal) (MIT). Its author no longer owns a Polestar and offered to hand it over, so it is a starting point for anyone who wants to pick it up.
