# Polestar C3 compared to upstream

How Polestar C3 **0.7.4b5** (January 2027) differs from the project it was forked from, [kildahldev/unofficial-polestar-api](https://github.com/kildahldev/unofficial-polestar-api) **0.4.0** (13 December 2026).

Both use the domain `polestar` and the C3 services the Polestar app uses. This was compared with upstream's code at 0.4.0-beta.3, and with its release notes for 0.4.0. The [README](../README.md#features) has the full feature list.

## Added

- **Controls:** lock with reduced alarm, boot lock, open and close boot, and air purification.
- **Climate timers** (an option): a switch per timer, named after it as in the app; **Next climate timer**; actions to add and change timers; controls for cars with one timer (Polestar 4); and timer temperature, seat heating and battery preconditioning on cars that have them.
- **Charging:** charging schedule overridden, last charging error, charging phases, and the detailed states the app shows, such as scheduled charging that won't finish in time.
- **Climate:** what it is doing (heating, cooling or ventilating), when it started and ends, and its errors and warnings.
- **Warnings:** alarm triggered, cold battery, battery thermal event, engine coolant, light status, and grades per tyre.
- **Car:** vehicle info, car images, service plan, battery capacity, when the software was installed, and air purification's last cycle.
- **Status:** connection, location address, and how the car answered the last command.
- **Weather** at the car, with outside air quality and pollen.
- **Average speed**, from the odometer, now that Polestar has removed the service it came from.
- **Changes the car hasn't applied yet** show as pending on the charging schedule, climate timers and Target SoC.
- **Software update:** full release notes, install time and scheduling window.
- **Entities hidden** for features the car doesn't have or never sends data for. They come back if it starts sending it.
- **Fewer requests:** streams wait between reconnections while the car is parked, slow-changing data is read less often, and polling pauses when Polestar answers "too many requests".
- **12V battery level**, on cars that send it (experimental), and **Last successful update** (off by default).
- **Options** for the active interval, settings check interval, live updates, climate timers and registration plate.
- **Diagnostics download** with a 24-hour event history.
- **Guides** for [Live Activities](live-activities.md) and [AI assistants](ai-assistant.md).

## Changed

- **Name:** **Polestar C3**, to tell it apart from the [`polestar_api`](https://github.com/pypolestar/polestar_api) integration.
- **Entity names** use Australian and UK wording, such as Boot and Bonnet. Enum states are the same keys as upstream, with translated text.
- **Climate settings** are attributes of the Climate switch and the heating selects, not separate sensors.
- **Cabin PM2.5** (was PM2.5) and **Time to charge for trip** (was Time to target) are renamed.
- **Charging status** waits 15 seconds before showing a drop to idle while the car is plugged in.
- **Charge and timer settings** are read every 30 minutes while parked and unplugged, and every 5 otherwise.
- **The parked location** is polled, not streamed. The live location still is.
- **The library is bundled** in the integration instead of installed from PyPI.
- **Device name** is the model and the last 6 characters of the VIN. Upstream uses the plate when the car has one.

## Fixed

- **Sign-in:** when Polestar asks for a one-time code, the integration stops signing in until you do it yourself. Each attempt could send another code.
- **Target SoC** starts at the car's own minimum (40% on a Polestar 2).
- **Climate:** stopping it a few seconds after starting no longer leaves it running, and a start the car doesn't act on is sent again.
- **Climate timers:** times use Home Assistant's time zone, a slot switched off in the app can be used again, a refused delete is reported, and a one-off timer shows off once it has run.
- **Boot:** opening and closing no longer warn of a failure when the boot moves anyway.

## Taken from upstream

Credited in the [changelog](../CHANGELOG.md):

- the new login page (TheOriginal92, #47);
- creating and editing climate timers from the calendar (Martin Leisssoo, #41);
- the amp limit command's status (vladyspavlov, #35);
- the start and stop charging reply, steering wheel heat levels and streamed values surviving a poll (ericyew);
- the installed software version instead of the offered one (#43);
- the icon and logo (Rick van der Staaij, #28).

## Removed

Entities in upstream 0.4.0 that Polestar C3 doesn't have. On an update in place their registry entries are deleted at setup.

| Upstream entity | In Polestar C3 |
|---|---|
| Connected | **Connection** sensor |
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

The library's PCCS profile is also removed, which only matters to scripts that use the library directly. [Backends and services](backends.md) explains why.

## Switching between them

Both use the same domain, so only one can be installed at a time.

- **Replacing upstream's files** with Polestar C3's keeps the entry, entity IDs and history. Removed entities are cleaned up.
- **Removing one and adding the other** starts from scratch: entity IDs come from the VIN instead of the plate, climate timers are off until you turn the option on, and options go back to their defaults.

Either way, check automations that use an entity from the table above.
