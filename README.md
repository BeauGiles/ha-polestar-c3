# Polestar C3 for Home Assistant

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

> [!CAUTION]
> **Commands are at your own risk.** Lock, unlock, windows, boot, climate and charging commands act on a real car. You are responsible for the commands you send and the automations you build. Check the car or the Polestar app when it matters, and don't rely on this for anything safety critical.

> [!NOTE]
> **Why "Polestar C3"?** The name tells this integration apart from the web-based GraphQL [Polestar API](https://github.com/pypolestar/polestar_api) integration (`polestar_api`). This one uses the C3 gRPC services that the Polestar app itself uses, which is why it has live streams, command results and the car's own capability flags. You do not need `polestar_api` alongside it.

## Supported cars

Built and tested on an **Australian Polestar 2 (2026)**. The integration uses the C3 platform, the same one the Polestar app uses, so other Polestar cars on that platform should work, but features differ between models and not every model has been tested. The integration asks the car which features it supports and hides the rest, so a missing entity usually means the car doesn't offer it. For example, the Polestar 2 reports no tyre pressures and no cold battery status.

Reports of what works and what doesn't on your model are welcome. Please [open an issue](https://github.com/BeauGiles/ha-polestar-c3/issues).

## Features

What works depends on the car, so this is listed by car platform. An entity is hidden when your car doesn't report the feature.

- ✅ Confirmed on a real car
- ◯ Expected, but no owner has confirmed it. A [car report](https://github.com/BeauGiles/ha-polestar-c3/issues/new?template=car_report.yml) turns it into ✅
- ⚠️ Reported not working
- ➖ The car doesn't have it or doesn't report it

> [!IMPORTANT]
> Polestar is moving newer cars to another backend, PCCS, which this integration doesn't support. It decides per car, so some cars (newer models such as the Polestar 3 and 4 in particular) **may** not work, or only partly. If yours doesn't, please [open a car report](https://github.com/BeauGiles/ha-polestar-c3/issues/new?template=car_report.yml) with the diagnostics. If setup fails, so there are no diagnostics to download, include the error from the Home Assistant log instead. See [backends](docs/backends.md).

| Platform | Tested on |
| --- | --- |
| CMA | Polestar 2 2026 (maintainer) |
| SPA2 | No car report yet |
| SEA | No car report yet |

**SPA2 (Polestar 3) and SEA (Polestar 4):** no car reports yet, so they aren't in the table. Most features are expected to work. These cars may also have altitude, heading and speed, per-wheel tyre pressures, cold battery status, seat and steering wheel heating, climate timer temperature and heating, target SoC mode and battery preconditioning. A Polestar 4 may also have live location while driven and controls for one climate timer; a Polestar 3 owner says location updates only when parked.

### Read

| Feature | CMA<br>Polestar 2 |
| --- | :---: |
| **Charging and battery** | |
| State of charge, range, charging status, time to full charge | ✅ |
| Charging power, current, voltage | ✅ |
| Plugged in, charger connection and type | ✅ |
| 12V battery level (%) | ➖ |
| Cold battery status, battery energy available | ➖ |
| **Location and trips** | |
| Parked location, with address | ✅ |
| Live location while driven | ➖ |
| Altitude, heading, speed | ➖ |
| Odometer, trip meters, average consumption | ✅ |
| Average speed | ✅ |
| **Body, service and software** | |
| Doors, windows, bonnet, boot, central lock | ✅ |
| Service and fluid warnings, light status | ✅ |
| Tyre warning | ◯¹ |
| Per-wheel tyre pressures | ➖ |
| Software version and date installed | ✅² |
| Service plan | ◯ |
| Last successful update | ✅ |
| **Climate and air** | |
| Cabin PM2.5, air purification status | ✅ |
| Weather and outside air quality at the car | ✅ |

### Control

| Feature | CMA<br>Polestar 2 |
| --- | :---: |
| **Locks and body** | |
| Lock, unlock, boot lock | ✅ |
| Open and close boot (power tailgate) | ✅ |
| Flash lights and horn | ✅ |
| Open and close all windows | ✅ |
| **Climate** | |
| Start and stop climate | ✅ |
| Choose the climate temperature³ | ➖ |
| Choose seat and steering wheel heating³ | ➖ |
| Start air purification | ✅ |
| Parking climate timers: times and days (opt in)³ | ✅ |
| Controls for a car with one climate timer | ➖ |
| Choose a climate timer's temperature and heating (opt in)³ | ➖ |
| **Charging** | |
| Target SoC, charging amp limit | ✅ |
| Target SoC mode (daily, long trip, custom) | ➖ |
| Charging schedule, start and stop charging | ✅ |
| Start and stop battery preconditioning for fast charging, with status | ➖ |
| Saved charge locations | ◯ |
| Minimum charge level, amp limit and optimised charging at each saved location | ◯ |
| **Actions and software** | |
| Start climate and charging schedule actions | ✅ |
| Software update: schedule, install, cancel | ✅ |

1. Not yet seen to report on a Polestar 2. The car may show a tyre warning on its own screen that never reaches Home Assistant, so **Tyre warning** being off doesn't prove the tyres are fine.
2. Date installed not yet seen on a Polestar 2. It's expected after the car's first over-the-air update.
3. A Polestar 2 always uses 22°C and ignores a chosen temperature. You can't choose seat or steering wheel heating either, but climate and timers still work.

For how this compares with Volvo C3, see [Polestar C3 and Volvo C3](docs/compared-to-volvo.md).

## Entities

The [features](#features) tables list what is read and controlled. By Home Assistant platform:

| Platform | Entities |
| --- | --- |
| Sensor | Charge, range and charging; 12V battery level; climate; odometer, trips and consumption; service, service plan and tyres; software; location address, plus altitude, heading and speed on cars that send them; connection and last successful update; charge locations; battery preconditioning status; weather; vehicle info, VIN and car images; last command and last charging error |
| Binary sensor | Online, In use, Climate active, Plugged in, Charging, Charging schedule overridden, At charge location, doors, windows, bonnet, boot, charge port, and one for each warning |
| Device tracker | Parked location; Location, once the car has reported a live position while driving |
| Lock | Lock, Boot lock |
| Switch | Climate, Charging, Charging schedule, Air purification, Battery preconditioning, Climate timer 1 to 8¹⁵, repeat weekly and days¹⁵ ¹⁶, optimised charging per saved charge location |
| Number | Target SoC, Charging amp limit, Climate target temperature, Timer target temperature¹⁵, minimum charge level and amp limit per saved charge location |
| Select | Seat and steering wheel heating, Target SoC mode, timer heating and battery preconditioning¹⁵ |
| Button | Flash lights, Horn, Lights and horn, Lock with reduced alarm, Refresh, and open and close for windows and boot |
| Time | Charging schedule start and end, Climate timer departure time¹⁵ ¹⁶ |
| Calendar | Parking climate timers, up to eight¹⁵ |
| Update | Software update |

15. With the [climate timers](#climate-timers) option on.
16. Cars with one climate timer, such as a Polestar 4.

Entity IDs come from the model and the last 6 characters of the VIN, for example `sensor.polestar_2_123456_state_of_charge`. They never contain the registration plate. An entity keeps the ID it was first given, so an older install can have different ones.

## Install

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

### Updating

> [!IMPORTANT]
> After updating, **restart Home Assistant**. A reload is not enough. Read the [changelog](CHANGELOG.md) first, because some updates change sensor states or remove entities.

## Sign in

Before you start, make sure the car is on your Polestar ID in the Polestar app.

> [!TIP]
> **Use a second Polestar ID if you can.** Have the owner share the car with it, and use it only for Home Assistant. That keeps Home Assistant's sign-in apart from the one on your phone.

1. Enter your Polestar ID email and password.
2. If Polestar asks this account for one more step, such as a one-time code, follow it (see the [FAQ](#faq)).
3. Choose the car. Each entry sets up one car; to add another, run setup again.

You'll see the same steps if Home Assistant asks you to sign in again, or if you change the account: **Settings → Devices & Services → Polestar C3**, then **⋮ → Reconfigure** next to the car. Both keep your entities and their history, as long as the account has the same car.

> [!TIP]
> **Car not listed?** This is normal if the account isn't the car's owner (a secondary user or guest). Check that the owner has shared the car with this account, then enter the VIN (choose **My car is not listed** if other cars are shown). Entering a VIN doesn't give an account access to the car: setup checks the VIN looks right and that the account can read the car before saving. An entry set up this way is titled with the model and year, for example **Polestar 2 2026**.

> [!NOTE]
> **Demo mode:** tick **Demo mode** on the first step and enter any VIN to get a fake car with static data and no connection to Polestar.

## Options

Open **Settings → Devices & Services → Polestar C3 → Configure**.

| Option | Default | What it does |
| --- | --- | --- |
| Idle poll interval | 600 seconds (60 to 86400) | How often data that isn't streamed is read while the car isn't active, such as charging settings, odometer, charge locations and weather. |
| Active poll interval | 120 seconds (30 to 3600) | Used instead while the car is active (see below). |
| Settings check interval | 30 minutes (5 to 60) | How often charge and timer settings are read while parked and unplugged (every 5 minutes while in use or plugged in). A change made in Home Assistant shows at once; one made in the Polestar app shows within this time. |
| Live updates | On | Keep streams open so changes arrive as they happen. Off polls only. |
| Climate timers | Off | The car's parking climate timers. See [Climate timers](#climate-timers). |
| Look up address | Off | Shows the street address outside your zones, by sending the car's position to OpenStreetMap. See [Address lookup](#address-lookup). |
| Zone only location | Off | Reports only which Home Assistant zone the car is in. See [Zone only location](#zone-only-location). |
| Registration plate | Empty | Shown on the device. |

The car counts as active while charging (unless the battery stream already pushes the charge level), with the climate on, while in use (driving, or the car reports it is in use), and for 5 minutes after a trip.

### Address lookup

**Location address** shows the name of the Home Assistant zone the car is in. With **Look up address** on, it shows the street address when the car is outside every zone: the car's position is sent to [OpenStreetMap's Nominatim service](https://operations.osmfoundation.org/policies/nominatim/). With it off, the sensor shows **Away** there and nothing is sent. The location trackers, the map and zones work either way. Setups made before this option existed have it on until you turn it off.

Its `parked_since` attribute is when the car parked there, left out while it is driven.

The integration reads the car's position whatever you choose, and Polestar receives it from the car. To keep coordinates out of Home Assistant too, use [Zone only location](#zone-only-location): it overrides **Look up address**, and nothing is sent to OpenStreetMap.

### Zone only location

With this on, Home Assistant is told which zone the car is in and never where it is:

- The location trackers show Home, the zone's name or Away, with no latitude, longitude, heading or altitude. The car is not on the map.
- **Location address** shows the zone's name or Away. Nothing is sent to OpenStreetMap.
- Charge location attributes have no coordinates.

It needs Home Assistant 2026.6 or newer; on an older one the trackers show Unknown. It only changes what Home Assistant holds: Polestar still receives the car's position. History recorded before you turned it on stays until Home Assistant purges it.

### Climate timers

The option adds a switch and a calendar for each of the car's parking climate timers, a **Next climate timer** sensor and three actions to add, change and delete timers. More: [Climate timers](docs/climate-timers.md).

### How updates work

Battery, location, doors and locks, and the car's usage mode are streamed in real time, so polling mainly covers the rest. **In use** and **Connection** follow the usage mode stream, so they change within seconds of the car being unlocked or driven. A streamed value is only polled when its stream has stopped, or every 30 minutes as a safety net.

Most cars report only where they parked, so they have **Parked location** alone. **Location** is added for a car that gives a live position: after 2 minutes of a drive, two positions more than 200 m apart and away from the parked spot. Once added it stays.

More: [How updates work](docs/how-updates-work.md), with when streams reconnect and how often slow-changing data is read.

## Services

The integration adds actions for what doesn't fit a single entity. Fields are in **Developer tools → Actions**.

| Action | What it does | Target |
| --- | --- | --- |
| `polestar.start_climate` | Start the climate, with a temperature and seat and steering wheel heating on cars that take them. A Polestar 2 ignores them and always uses 22°C. | The car or any of its entities, or its VIN |
| `polestar.set_charge_timer` | Set the charging schedule's start, stop and on or off. Only the fields you give change. | The car or any of its entities, or its VIN |
| `polestar.clear_charge_timer` | Remove the charging schedule, so the car charges as soon as it is plugged in. | The car or any of its entities, or its VIN |
| `polestar.create_charge_location` | Save the car's current position as a charge location with its own charging settings. | The car or any of its entities, or its VIN |
| `polestar.update_charge_location` | Change a saved charge location. Only the fields you give change. | The car or any of its entities, or its VIN |
| `polestar.delete_charge_location` | Delete a saved charge location. | The car or any of its entities, or its VIN |
| `polestar.schedule_ota` | Install the downloaded software update later. The car must be parked and not in use when it starts. | The car or any of its entities, or its VIN |
| `polestar.cancel_ota` | Cancel a scheduled software update. | The car or any of its entities, or its VIN |
| `polestar.set_climate_timer` | Add a timer in the car's first empty slot. | The car or any of its entities, or its VIN |
| `polestar.change_climate_timer` | Change a timer in place. Give only what changes. | A **Climate timer** switch or timer calendar |
| `polestar.delete_climate_timer` | Delete a timer. | A **Climate timer** switch or timer calendar, or a `timer_id` with the car |

- **Climate timers** need the climate timers option.
- **Charge locations** need one saved in the Polestar app first, as the car's record doesn't say whether it supports them. Each saved location then gets its own settings entities. A renamed location keeps its old entity names until the integration is reloaded, and a deleted one's entities become unavailable.

Using Claude, Gemini or Home Assistant Assist with the timers and climate: see [Using with an AI assistant](docs/ai-assistant.md), with a prompt to paste and an example script.

## Dashboard card

[Volvo Car Card](https://github.com/BeauGiles/ha-volvo-card) shows the car on a dashboard the way the app does: its own pictures in its own colour, battery and range, what's open, charging, climate, climate timers, the outside weather and the main controls. It's made for this integration (climate timers and the outside weather need 0.7.0 or later). Install it from HACS as a custom repository, category *Dashboard*, then add the card from the dashboard editor.

<img src="https://raw.githubusercontent.com/BeauGiles/ha-volvo-card/main/assets/screenshot-polestar-2.jpg" alt="Polestar 2 cards: the Polestar layout while charging, and the Volvo layout with a door and a window drawn open" width="420">

## Notifications and Live Activities

[Example automations](docs/live-activities.md) show charging and climate as a Live Activity on iOS or a live update on Android.

## FAQ

**The charging switch doesn't do anything.**
It uses the same start and stop override calls as the Polestar app, which only override an *active* charging schedule. If no schedule is active and the car is charging freely, there is nothing to override. A reliable way to stop a free charge is to set a charging schedule that excludes the current time, or to set the target SoC below the current level.

**Setup or reauth says Polestar wants this account to finish a step first.**
Since late November 2026 some Polestar ID accounts are asked for one more step after the password, usually a one-time code sent by text message to verify the phone number. It happens once per account. Home Assistant can't enter the code, so sign in once at [polestar.com](https://www.polestar.com) or in the Polestar app with the same account, enter the code there, then try again in Home Assistant. Accepting new terms works the same way. Until then, the integration stops signing in on its own, so it won't keep sending you codes.

**Which cars have been tested?**

| Car | Market | Reported by | Notes |
| --- | --- | --- | --- |
| Polestar 2 | Australia | maintainer | See the CMA column in [Features](#features). No cold battery status, altitude, heading or speed |

Polestar 3 and 4 use the same platform and should work; several of the fixes taken from upstream were checked on a Polestar 4. [Open an issue](https://github.com/BeauGiles/ha-polestar-c3/issues/new/choose) with **Car report** to add yours.

**An entity is missing, or says "Disabled by integration".**
The integration hides entities for features the car says it doesn't have, or that it never sends data for (for example tyre pressures on a car without TPMS, or the climate settings on a car without rear seat settings). The Polestar 2 sends no cold battery status. These are disabled, not deleted, and come back by themselves if the car starts sending the data.

**A command failed.**
Polestar refuses a command in some situations, for example when the car is offline, being driven, or already busy. The error in Home Assistant says which, where Polestar tells us. Try again in a few minutes.

**Does this wake the car or drain the 12V battery?**
No. Streaming and polling read what Polestar's cloud already has; the car sends updates when it chooses. Only commands (lock, climate, charging and so on) reach the car itself.

**How can I tell AC from DC charging?**
The **Charging type** sensor reads None, AC, DC or Wireless. **Charger power status** says whether the charger is supplying power.

**Can I use this alongside another Polestar integration?**
Yes. Other Polestar integrations, such as [pypolestar's `polestar_api`](https://github.com/pypolestar/polestar_api), use a different domain, so both can be set up at once. Each one signs in to Polestar ID on its own, so giving each its own account (a secondary account with access to the car) keeps them from getting in each other's way. There is no official Polestar integration in Home Assistant. For Polestar's read-only Data Portal there is an archived one, [lvlie/ha_polestar-data-portal](https://github.com/lvlie/ha_polestar-data-portal) (MIT), whose author has offered to hand it over.

**Something stopped working.**
Download diagnostics from **Settings → Devices & Services → Polestar C3 → ⋮ → Download diagnostics**, straight after the problem if you can, and attach it to an issue. More: [Diagnostics](docs/diagnostics.md), with what it contains and what it leaves out.

## For developers

The code that speaks to Polestar's servers is a Python library in `src/polestar_api`. [Backends and services](docs/backends.md) lists what it calls. The library is bundled into the integration in `custom_components/polestar/vendor`, so run `python scripts/sync_vendor.py` after changing it, and `uv run pytest` for the tests.

Upstream publishes an [API reference](https://kildahldev.github.io/unofficial-polestar-api/) for its version of the library. This one has changed since, so check the code for the details.

Planned work is in the [open issues](https://github.com/BeauGiles/ha-polestar-c3/issues), and what still needs trying on a car is in [TESTING.md](TESTING.md). There is also a [proposal](https://github.com/BeauGiles/ha-volvo-c3/blob/main/docs/design-shared-c3-library.md) for sharing the server code with Volvo C3.

## Credits

This started as a fork of [kildahldev/unofficial-polestar-api](https://github.com/kildahldev/unofficial-polestar-api) (MIT) and has since been reworked. [Compared to upstream](docs/compared-to-upstream.md) lists what's different. Thanks to its author and the contributors whose fixes were taken from the upstream project: mvillarejo, ericyew, Martin Leisssoo (`MartinLeisssoo`), vladyspavlov, Rick van der Staaij (`rick-nu`) and TheOriginal92, and to [hugo-nz](https://github.com/hugo-nz) for the 12V battery level. See the [changelog](CHANGELOG.md) for what came from where.

## ☕ Support

If this saved you some time and you'd like to support me, you can leave a tip at [b3.au/tip-jar](https://b3.au/tip-jar).

## License

MIT: see [LICENSE](./LICENSE).

## Disclaimer

This project is independent. It is not affiliated with, authorised by, endorsed by or supported by Polestar, Volvo Cars, or any of their subsidiaries. "Polestar", "Volvo" and related names and logos are trademarks of their owners and are used only to say which cars this works with.

- **Terms of service.** Using it may breach the Polestar or Volvo Cars terms of service, and could lead to your account being limited or blocked. Consider using a secondary account that has been given access to your car.
- **It controls a real car.** You are responsible for the commands you send and the automations you build. Do not rely on this for anything safety critical.
- **Your credentials.** Your Polestar ID email and password are stored in your Home Assistant configuration, as it signs in with them again when needed. Protect your backups and access accordingly.
- **No warranty.** Use it at your own risk. It is provided as is, as set out in the licence. The authors are not responsible for any consequences of using it, including vehicle malfunctions, warranty implications or account restrictions. **Please do not contact Polestar, Volvo Cars or a dealer for help with this integration**; open an issue here instead.
