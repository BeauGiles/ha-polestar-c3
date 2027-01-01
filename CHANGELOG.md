# Changelog

All notable changes to Polestar C3 (domain `polestar`), the Home Assistant integration in this repository. This integration and [Volvo C3](https://github.com/BeauGiles/ha-volvo-c3) talk to the same Volvo C3 backend and were brought in line with each other on 18 and 19 November 2026, so most entries here have a matching entry in the Volvo changelog.

Dates are 2026.

## 0.7.4b7 (2 January)

Updating needs nothing: no entity IDs change.

### Added

- **Battery preconditioning** switch and **Battery preconditioning status** sensor: start and stop the app's manual preconditioning for fast charging. Only on cars whose record says they offer it. Experimental: not yet tried on a car.
- Settings entities for each saved charge location: **minimum charge level**, **amp limit** and, where the car offers it, **optimised charging**. Experimental: not yet tried on a car with a saved location.

## 0.7.4b6 (1 January)

Updating needs nothing: no entity IDs change.

### Fixed

- Turning the climate off a moment after turning it on now stops it. The stop could be skipped while the start was still being sent, leaving the climate running.
- Turning the climate off and straight back on now leaves it on, even when the car answers the off last.
- The **Climate** switch keeps showing what you chose while the car catches up (up to about 2 minutes), instead of the old state.

## 0.7.4b5 (1 January)

Updating needs nothing: no entity IDs change.

### Added

- **Last successful update** sensor (diagnostic): when a poll last got an answer. It moves on even when nothing changed, and stays readable while polls fail. Off by default, as it changes on every poll: enable it on the car's device page.
- **12V battery level** sensor (diagnostic, %) for cars that send a charge level. It is hidden on cars that don't. Experimental: the field comes from community testing, with thanks to [hugo-nz](https://github.com/hugo-nz).

### Changed

- Warning sensors (Washer fluid, Brake fluid, Engine coolant low, Service required, Tyre warning and Light status) keep their own icon while on, instead of a generic alert circle. **Alarm triggered** has its own icon.

## 0.7.4b4 (29 December)

Updating needs nothing: no entity IDs change.

### Added

- **Location address** has a `parked_since` attribute: when the car parked there. It is left out while the car is driven. The car card shows it as "Parked since".

## 0.7.4b3 (29 December)

**Location** is removed for cars that report only where they parked, so check anything that uses it. The address lookup stays on for existing setups.

### Changed

- **Location** is now only added for a car that reports a live position while it is driven. Other cars have **Parked location** alone, and their **Location** entity is removed on update. **Update dashboards, automations and scripts that use it** to use **Parked location**. A car that does report a live position gets **Location** back, under the same entity ID, during its next drive of a few minutes.

### Added

- **Look up address** option, off for new setups: whether the car's position is sent to OpenStreetMap to show its street address. With it off, **Location address** shows the zone's name or Away. Existing setups keep the lookup on.

## 0.7.4b2 (28 December)

Updating needs nothing: no entity IDs change.

### Fixed

- Saving the options, or otherwise reloading the integration, no longer leaves it failing to load with `module 'custom_components.polestar.time' has no attribute 'time'`.

## 0.7.4b1 (28 December)

Updating needs nothing: no entity IDs change.

### Added

- **Zone only location** option, off by default: Home Assistant is told which zone the car is in and never where it is. Location trackers have no latitude or longitude, **Location address** shows the zone's name or Away with no address lookup, and charge location attributes lose their coordinates. Needs Home Assistant 2026.6 or newer. See the README.

## 0.7.3 (26 December)

Everything since 0.7.2, gathered from the 0.7.3 betas. Updating needs nothing: no entity IDs change.

### Added

- **Charging** diagnostic binary sensor, on while the car is charging. Home Assistant uses it to show the car's battery icon as charging, for example at the top of the device page, which a switch can't do. The **Charging** switch stays as it is.
- **Charging current** has a `phases` attribute: 1 or 3 while charging on AC, otherwise empty. The current is per phase, so 6 A is about 1.4 kW on one phase and 4.3 kW on three. Worked out from one Polestar 2, so please say if it doesn't match your charger (see [TESTING.md](TESTING.md)).
- **Target SoC** has a `pending_target` attribute while the car hasn't confirmed a new target yet. It is left out the rest of the time. Not seen on a real car yet.
- The event history in the diagnostics names each door, window and lock that changes, for example `lookout change: exterior.central_lock.lock_status: LOCKED -> UNLOCKED`. It only said that something on the exterior had changed.

### Changed

- **Climate** started from the Polestar app or by a timer shows sooner. While parked, the climate stream now reconnects after 1 minute instead of 5, and while charging it stays live. This is about 275 more requests a day.
- **Charger connection** and **Charging status** show sooner after plugging in a parked car. The battery stream now reconnects after 30 seconds instead of 5 minutes while parked, as plugging in doesn't show on the doors and locks stream. This is about 370 more requests a day.
- Fewer requests while plugged in: charging errors are listened for during the 5 minutes after plugging in and after a command from Home Assistant, not the whole time the car is plugged in. **Last charging error** may miss an error from a change made in the app later in a charge.
- The climate [Live Activity](docs/live-activities.md) example shows the target temperature (`Heating to 22°C`, or `Cool 22°C` in its short text) and a flame, snowflake or fan to match what the car is doing, and refreshes when that changes. It says "Starting climate" until the car reports what it is doing, and no longer shows what started the climate.
- The documents are shorter and up to date. [Backends and services](docs/backends.md) now lists the services the integration calls.
- Starts a little faster: four lookups about the car run at the same time instead of one after another.
- **Climate action** showing Heating is confirmed on a Polestar 2.
- While parked, the air purification stream reconnects after 15 minutes instead of 5. A trip ending or climate starting still wakes it at once.
- A door, lock or climate change keeps the streams quick for 3 minutes instead of 5.
- The parked location is read every 30 minutes, instead of every 15 while parked and on every poll while in use. During a drive it is still the previous spot. It is still read 1 and 3 minutes after a trip.
- **Time to charge for trip** and **Time to minimum SoC** show as unknown instead of 0 when the car gives no time, which is whenever no trip needs a charge or no minimum SoC applies.
- The diagnostics download keeps the car's visual id.
- The diagnostics event history leaves out routine stream reconnects, which happen every 2 minutes or so and filled most of its 5,000 lines, so it covers a full day. The first connection, early closes, failures and recoveries are still listed.
- The event history leaves out pushed updates that changed nothing. `pushed_updates` in the diagnostics still counts them.
- The event history also shows when a field nobody has mapped yet appears, changes or goes away.
- When the car reports driving for under a minute, it counts as a trip only once the odometer has moved. Getting in or opening a door can report driving for a few seconds, and each time set off 5 minutes of quick updates and two reads of the parked location.
- The climate countdown no longer counts as someone using the car, so streams settle as soon as the climate stops. Starting and stopping the climate still counts.
- **Vehicle info** and the diagnostics download name what the app offers when the car changes hands (`c3_end_ownership_actions`), for example `remove_app_access`.
- The **create, update and delete charge location** actions are refused until the car has a saved charge location: save the first one in the Polestar app. The car record doesn't say whether a car supports charge locations (a Polestar 2's allows 20 though the app offers none), so a saved one is the only sure sign. Update and delete also refuse an id the car doesn't have, and list the saved ones.
- `wakes` in the diagnostics counts only what cut a stream's wait short, and no longer every reading during a drive.
- `sections_without_data` in the diagnostics lists only what the car supports but hasn't given yet. Sections the car doesn't support are in `unsupported_fetches`, and those it had nothing for on the first poll, whose entities are hidden, are in the new `hidden_sections` (#193).

### Fixed

- Home Assistant no longer uses a full processor core for minutes at a time while the car is unplugged and in use or just parked, mostly in the 5 minutes after a trip. The charging error listener was checking over and over instead of waiting. This began on 29 November.
- An outage at Polestar's sign-in service no longer asks you to sign in again or stops updates. The last readings are kept, and it tries again by itself. You are still asked when the sign-in is refused or needs another step.
- Climate starts and stops the car ignores are followed up. A start the car takes but never acts on is sent once more, 20 seconds later, including one sent just after a stop. If the climate still hasn't started after another 100 seconds, **Last command** shows `failed` with the reason and any error the car reports, and a notification says so. It used to stay on `sent` or `success` with the climate off. Stopping the climate cancels the second try, and a stop sent while the climate is starting is sent again once it runs, so turning it off a few seconds after turning it on no longer leaves it running.
- A command that undoes the one just sent is no longer dropped. Unlocking within a few seconds of locking (or the reverse), or starting the climate or charging just after stopping it, was skipped because the car's last reading still showed the old state.
- When Polestar's servers don't reply to a settings read, **Target SoC**, the charging current limit, the charging schedule and the climate timers keep their last value. They used to change to 0, off or none until the next good read.
- **Next climate timer** no longer jumps a week ahead when a timer that runs once has just run and the car hasn't switched it off yet. It showed that date until the timers were next read. The timer's calendar did the same.
- After a charging or air purification command, the car is read again until it reports a change, up to about two minutes. The reads stopped after the first one, so a slower change could show late.
- A calendar event with an end date is refused with the reason, whatever way the date is written. Most gave an unknown error.
- A software update command that fails shows a readable error, and these commands now appear in **Last command**.
- A setup that fails partway closes its connection to Polestar before Home Assistant tries again.
- The demo car has an odometer reading, and its charging and charge location commands work.
- **Start climate** and the other actions that take a car accept a target: the car itself, or any of its entities. They refused both, and only worked with an entity or VIN given under `data`.
- The example Live Activity automations and the README use the entity IDs a new install gets.
- Changing two parts of the charging schedule quickly, such as the start and then the stop time, keeps both. The second change used to send the old value of the first one again. The same goes for the climate timer settings (temperature, seat and steering wheel heating, battery preconditioning).
- For the first 5 minutes after the computer running Home Assistant starts up, the live streams no longer reconnect as if a command had just been sent. It only cost a few extra requests.
- How the car is being used is read every minute while you use the car and its live stream is down, as intended. It never started unless live updates were turned off. **Target SoC** and the charging current limit now follow the **Settings check interval** option with live updates off too.
- **Last command** shows `failed` when a command is lost to a dropped connection or a failed sign-in, and when a climate timer change gets no reply. It used to show nothing for the first and `success` for the second. Climate timer settings changes are recorded as well.
- A change to a saved charge location that Polestar refuses is reported as an error and in **Last command**. It used to look like it had worked.
- The device page no longer shows an offered software version as installed when the installed one isn't known.
- Smart charging shows as charging, in **Charging**, the charging switch and how often updates are read. Paused smart charging still doesn't. Not seen on a real car yet.
- A climate timer that runs once shows on its calendar only on the day it runs. It used to appear in every week.
- An update that is downloaded or scheduled can be installed from Home Assistant, which refused because it counted as already in progress.
- The 5 minute refresh in the climate Live Activity example no longer runs while the climate is off. If it landed just as the climate stopped, it could cut off the "Climate finished" message or leave the activity showing.
- Changing the account with **Reconfigure** uses the new account. The old account's saved sign-in was kept and used instead.
- Starting and stopping the climate, and changing the charging schedule, are refused while the car can't take commands, time out after 30 seconds, and show as `failed` in **Last command** when they fail. The other commands already did this.
- **Last command** changes to `failed` when the car reports later that it didn't complete a command. It kept showing `sent`.
- Changing the charging schedule before it has been read from the car is refused. It used to send midnight for the times it didn't know, replacing the car's own. The Set charging schedule action still works then if you give both times.
- A live stream that gets "too many requests" waits out the pause (5 minutes or more, for polling too) and doesn't count it towards giving up. It used to retry after 30 seconds and stop after 10 attempts.
- **Address** is looked up at most once a minute, including when a lookup fails. While the address service was refusing requests it was asked again at every update.
- `api_calls` in the diagnostics counts from when the integration was last set up. Reloading it without restarting Home Assistant kept the old counts, which skewed the daily rate.
- Drives of over 30 minutes no longer restart the odometer, climate and air purification streams, with a warning in the log each time. They are held on purpose until the trip ends.
- Logs name the car by the last 6 characters of its VIN, as its device name does, instead of the whole VIN.
- While the car charges, only the battery, charging error and climate streams stay live. Each battery update (about every 13 seconds) also woke the usage mode, air purification, odometer and location streams, so they reconnected every 2 minutes instead of every 7 to 17. This saves about 80 requests per hour of charging. Plugging in, unlocking, driving, climate and commands still wake them.

### Removed

- `poll_active` in the diagnostics. It said true whenever the car was charging, even while polling at the idle rate. `update_interval_seconds` gives the rate in use, and the event history shows each change.

## 0.7.2 (18 December)

Everything since 0.7.1, gathered from the 0.7.2 betas. Updating needs nothing: no entity IDs change.

### Added

- **Software installed** diagnostic sensor: when the car's current software was installed. It was already the `installed_at` attribute of **Software update**; it is now a sensor of its own. Unknown on a car that hasn't had an over-the-air update yet.
- **Vehicle info** now shows the car's charging inlet (`c3_charging_electric_inlet_type`, for example `ccs_type_2` on an Australian Polestar 2) and whether it charges on AC and on DC (`c3_charging_supports_ac_charging`, `c3_charging_supports_dc_charging`).
- The diagnostics download now has an **event history**: the last 24 hours of what the integration did, at most 5,000 lines. It covers each stream connecting, closing and pushing, the car's usage mode as it changes, the every-minute usage mode check, reads skipped after "too many requests", and poll interval changes. A download right after something goes wrong (for example "In use" showing late) shows what led up to it, with no need to turn on debug logging first. It holds no VIN, position or other identifiers, and starts empty after a restart or reload. The same lines go to the debug log when debug logging is on.
- Diagnostics also show, for each stream, whether it has pushed a change (`pushes_updates`), whether it is a real stream (`proven`, once a subscription has stayed open for a minute) and when it last delivered (`last_line_at`); why streams resubscribe when they do (`stream_pacing`); whether slow reads follow their in-use rates (`slow_readers_in_use_mode`); the data sections the car has given nothing for yet (`sections_without_data`, leaving out last command, charging error and software, which stay empty until something happens); the **Live updates** and **Climate timers** options; and the regional server the integration is using (`c3_discovery`).

### Changed

- **Connection** and **In use** now follow the car's usage mode on a live stream instead of a poll, so they change within seconds of the car. Before, they could show up to 10 minutes late: on 18 December the car went in use at 14:51:36 and Home Assistant showed it at 14:56:47. After the change, unlocking to driving showed in 6 seconds. If the stream is down, usage mode is polled as before.
- What the car answered "not supported" to is kept across restarts, per car, so startup no longer asks for it again. The daily re-check and the **Refresh** button still ask, so a feature added later is picked up.
- **Vehicle info** is now on by default, since it holds much of what the car reports about itself. Where the integration had it turned off, updating turns it on; if you turned it off yourself, it stays off. Its attributes are still kept out of the history database.
- **Average consumption (trip)**, **Average consumption (auto)** and **Average consumption since charge** show as unknown, with a `volvo_reports_wrong_value` attribute, while the car record flags that car's average electric consumption as wrong. The Volvo Cars app shows "Average electric consumption unavailable" in the same case.
- An entry set up by entering the VIN is now titled with the car's model and year (for example **Polestar 2 2026**), like one picked from the list, instead of `Polestar (<VIN>)`. Existing entries with that automatic title are renamed when the integration loads; a title you chose is kept.
- The device's model now includes the year, for example **Polestar 2 (2026)**. No entity IDs or device names change.
- Setup says why a car may not be listed (the account isn't its owner) and to check that the car has been shared with the account before entering its VIN. The picker's last choice is now **My car is not listed (enter its VIN)**.
- A VIN typed in setup must now look like a VIN. Setup and **Reconfigure** also try to read the car, and stop if Polestar says the account may not access it. A car that is offline is still accepted.

## 0.7.1 (6 December)

Everything since 0.7.0, gathered from the 0.7.1 betas. Updating needs nothing: no entity IDs change.

### Added

- **Battery energy available**, **Battery energy gain when warm** and **Battery discharge power limit** sensors, from the battery's discharge info: how much energy a cold battery can give now, how much more it will once it has warmed up, and its power limit. They are hidden on cars that don't send it (the Polestar 2 and XC40 tested here don't), and come back by themselves if the car starts sending it. Thanks to [Hisingen](https://github.com/NicolasKheirallah/Hisingen) for the units.
- [Compared to upstream](docs/compared-to-upstream.md): what's different from kildahldev/unofficial-polestar-api 0.4.0-beta.3, and what happens when switching between them.

### Changed

- The same command is no longer sent twice in quick succession. While a command is on its way, or for 10 seconds after it worked, sending it again (a double tap, or an automation that fires twice) does nothing, unless another command was sent in between. A command that failed can be sent again at once. Settings count as the same command only with the same value.
- **Lock**, **Boot lock**, **Climate** and **Charging** send nothing when the car already reports the state asked for: lock when locked, unlock when unlocked, climate on while it is starting or running, climate off while it is off (unless it was started from Home Assistant in the last minute), start charging while charging, stop charging while unplugged. When the car's state isn't known, the command is sent as before. Each skipped command is logged at info level.
- The **12V battery** problem sensor is now called **12V battery status**, so it reads OK when the battery is fine. Existing entity IDs stay the same.

### Fixed

- **Location** and **Parked location** no longer get a new last changed time on every update while the car stays put. Triggers and conditions with `for:` on them now hold, and a parked car no longer adds a history row on every update. They still update when the position or zone changes.

## 0.7.0 (6 December)

Everything since 0.6.10, gathered from the 0.6.11 and 0.7.0 betas.

### Upgrading from 0.6.10

- Parking climate timers are now behind the **Climate timers** option (Configure, off by default). If you had a timer calendar enabled, the option is turned on for you, so nothing disappears. With the option off the timers aren't read at all.
- Empty timer slots are hidden instead of disabled. Home Assistant reloads the integration once after updating to do this. Slots you disabled or hid yourself are left alone.
- `delete_climate_timer` takes the Climate timer switch or timer calendar as its target. Automations that give `entity_id` (or `vin` and `timer_id`) under `data` keep working.
- The Climate switch's `action`, `start_reason`, `started_at` and `ends_at` attributes now describe the running climate only, and are left out while it is off. `action` is `heating`, `cooling` or `ventilating` (`not_required` became `ventilating`). Automations that read `action` while the climate is off see no attribute instead of the last value.
- **Climate running status** shows Not running (`idle`) while the climate is off, and Unknown (`undefined`) only when the car doesn't say. Its states and **Climate request type**'s are the ones the car sends: `no_request` and the pre-cleaning and heater states are gone, and `keep_climate` is new.
- Entity IDs don't change, and nothing else needs doing.

### Added

- **Outside air quality and pollen** at the car's location, as the app's air quality card shows them, read hourly. They are attributes of the **Weather condition** sensor: `air_quality` (good, moderate or poor), `air_quality_index` (only where the provider gives one; Australia doesn't), `air_quality_time`, each pollutant's concentration (`pm25`, `pm10`, `no2`, `o3`, `co`, `so2`) with `<pollutant>_level`, `pollutant_unit`, and `pollen_<type>` (none to very high). What's there varies by country and season. Where it isn't offered, it's asked again once a day or with the Refresh button.
- **Weather condition** sensor: cloudy, partly cloudy, sunny, rainy or snowy, from the weather report the outside temperature comes from (it used to be an attribute of Outside temperature). The icon follows the weather.
- **Climate timers** (with the option on):
  - A **Climate timer** switch per slot turns a timer on or off without deleting it, as the app's timer list does. Attributes give the ready time, days, repeat and `sync_status` (`synced`, or `pending` until the car has the change).
  - Switches and calendars are named after their timer, as the app lists them (**Climate 07:00 Mon–Fri**, **Climate 16:00 Sun (once)**) and follow it when it changes. Entity IDs stay `climate_timer_1`, `parking_climate_timer_1` and so on.
  - **Next climate timer** sensor: when a switched-on timer next has the car ready, with that timer's details.
  - `set_climate_timer` adds a new timer in the car's first empty slot: target the car, or any of its entities. It can set a one-off timer on several days (it runs once, on the next of them), which a calendar event can't. When all slots are in use it says so.
  - `change_climate_timer` changes a timer in place (target its switch or calendar), only the fields given: ready time, days, repeat, on or off. On a car with one timer slot, such as a Polestar 4, this is how its timer changes.
- **Last command** sensor (diagnostic): how the car answered the last command sent from Home Assistant: Done, Delivered, Sent or Failed, with the command, the reason when it failed and when it was sent. Climate timer changes are included. Commands from the Polestar app don't show here.
- **Car images** sensor (diagnostic): the studio pictures of the car the Polestar app shows, in its own paint, wheels and interior, as attributes (`exterior_side`, `exterior_front`, `interior_1`, `rims` and so on, with `exterior_side_left` and `exterior_back` for Lovelace car cards). Read at startup and once a day, and kept out of the recorder.
- **Climate action** sensor: Off, Heating, Cooling or Ventilating, so History and the logbook show what the climate did. It is also the Climate switch's `action` attribute.
- Climate switch attributes `started_at`, and `errors` and `warnings` while the car reports them: why it refused or stopped the climate (`battery_low`, `not_connected_to_power`, `reached_max_runtime` and so on) and what it warns about (`battery_low`, `run_time_nearing_limit`).
- **Controls for cars with one climate timer** (a Polestar 4), as the app shows it, with the Climate timers option on: **Climate timer departure time**, **Climate timer repeat weekly** and a switch for each day. Setting the departure time adds the timer if there is none. The day switches are unavailable unless the timer repeats weekly. A timer that doesn't repeat is set to the next time the clock shows its departure time, also when its Climate timer switch is turned on. Several changes in a row are sent one at a time, so none is lost. The Climate timer switch and calendar stay as they were. Adapted from [ericyew/unofficial-polestar-api](https://github.com/ericyew/unofficial-polestar-api/commit/007ad69c74a2b51ee16ad8d03d8b45d533a03366). Not yet tested on a car.
- Names and descriptions for `start_climate`, the charging schedule, charge location and software update actions in **Developer tools → Actions**. `start_climate` says a Polestar 2 ignores its temperature.
- [Live Activities](docs/live-activities.md) for charging and climate (iOS and Android), with the fixed entity names, a finish time taken from the climate's `ends_at`, and what the climate is doing (cooling, heating or ventilating). It moved from `example-live-activities.md` into `docs`. The hand-built `example-dashboard-cards.md` is gone, since the [Volvo Car Card](https://github.com/BeauGiles/ha-volvo-card) covers the dashboard.
- [Using with an AI assistant](docs/ai-assistant.md): which entities to read, which actions to call, what `sync_status` and Last command mean, a prompt to paste into Claude, Gemini or Assist, and an example script for Assist.

### Changed

- **Climate running status** is a diagnostic entity, next to Climate request type. The Climate switch, Climate active and Climate action show the same thing on the device page.
- Up to eight climate timer slots (as many as the car allows; a Polestar 2 allows eight) instead of three, so timers made in the app in slots 4 to 8 show up. Timer switches and calendars are under **Configuration** on the device page, and calendars use the clock calendar icon.
- The car record's timer capabilities are read. A timer the car can't hold is refused before anything is sent, and timer temperature, seat heating and battery preconditioning only appear on cars that have timer settings (a Polestar 2 doesn't). A car with no climate timers gets no timer entities and isn't asked for its timers.
- Fewer requests: while charging, only the battery and charging error streams reconnect at once (about 70 fewer requests an hour on a charging night), and while parked the odometer and location streams wait 15 minutes between connections (about 250 fewer a day). Anything happening still reconnects every stream at once.
- The Charging status sensor waits 15 seconds before showing a drop from charging to idle while the car is still plugged in, so the car's brief mid-charge "idle" reports no longer flicker dashboards or set off automations. Unplugging, done and every other change still show at once.
- The diagnostics download names the rest of the car record's capability flags, not just the ones the integration uses. That includes whether the app's manual battery preconditioning is offered for your car (`supports_remote_manual_fast_charging_battery_preconditioning`), the charge timer and departure time support, Charge now, notification support, and the infotainment and brand. They showed as `unknown_<number>` before. The battery pack serial number, visual ID and inverter number stay redacted.
- The diagnostics download says whether the faster poll is on (charging, driving or the climate running), next to the poll count and read ages it already had, so a report shows why polls were frequent or slow.
- **Light status** also reads the car's newer list of lights, the one the app's light warnings view uses. It turns on for a failure in either list, and its attributes add the lights only the newer list has, such as reverse lights, cornering lights, concealable headlamps and the rear fog lights on each side, when the car reports them. Lights a car leaves unspecified aren't listed. Cars that send only the older list are unaffected.

### Fixed

- The Climate switch's `action` read the car's ventilation field as "ventilating" whenever it was set, so a Polestar 2 showed `ventilating` all the time, even while off. It now reads it as the car means it: cooling, heating or neutral (fans only, shown as ventilating).
- A climate started by the car's keep climate showed request type No request. It shows Keep climate.
- When a climate a one-off timer started ends, the timers are read again, so the timer shows switched off at once instead of up to 30 minutes later.
- The charging schedule shows a change the car hasn't confirmed yet, as the app does. A change made while the car was asleep showed the old time until the car woke, and changing the other end of the window in that time sent the old time back. Its switch's `sync_status` says `syncing` until the car has it.
- Slow reads come as often as they should. Hourly reads (air quality and pollen, software) came every 70 minutes and 30 minute reads (charge and timer settings) every 40, because each slipped one poll. No extra requests.
- Open boot and Close boot no longer warn "Polestar command failed" when the boot moves anyway. A failed tailgate command is only reported if the boot hasn't moved after 30 seconds.
- Stopping climate a few seconds after starting it no longer leaves it running: the stop is sent once more if the car starts anyway.
- Diagnostics count the air quality read under `api_calls`.

## 0.6.10 (29 November)

### Added

- **Settings check interval** option (minutes, default 30, between 5 and 60): how often the charge and timer settings are read while the car is parked and unplugged. Still every 5 minutes while in use or plugged in.
- A **Live updates** option (on by default). Turn it off to poll only, with no streams.
- Diagnostics show, per stream, how many subscriptions it has made, how many readings arrived and how many of those were pushed mid-subscription (`pushed_updates`) rather than being the first reading after a resubscribe. This shows which streams are worth keeping open.
- Diagnostics show whether the charging error stream is listening and why (`charging_error_listener`).

### Changed

- While the car is being driven, the odometer, climate and air purification streams wait until the trip ends instead of resubscribing every 2 minutes. History on 26 to 29 November showed them change only at the start or end of a trip, never mid-drive. The poll still reads them while driving, and they resubscribe as soon as the trip ends.
- The charging error stream is only open while the car is plugged in, or for 5 minutes after a command from Home Assistant (two or three connections). The backend sends an error only at the moment a charging or timer change fails and keeps no error state, so it can't be polled, but listening all the time cost a resubscribe every few minutes while parked and unplugged. Errors from changes made in the Polestar app while unplugged are no longer caught here; the app shows those itself.
- The parked location is polled instead of streamed. Its stream rarely pushed while each resubscribe was a request (200 to 700 a day). It is read every poll while the car is in use, 1 and 3 minutes after a trip ends (the spot read during the drive is dropped then), and every 15 minutes while parked. The live location stream, the position while driving, stays.
- The options screen is reworded. It no longer says polling can't wake the car, since that hasn't been confirmed.
- Charge and timer settings (target charge level, amp limit, charge timer, climate timers) are read every 30 minutes while the car is parked, unplugged and quiet, instead of every 5. While the car is in use or plugged in (charging or not) they are still read every 5 minutes, and a change made from Home Assistant still shows at once. About 950 fewer requests a day while parked.
- Health (service due, warning lights) is read every 5 minutes while the car is in use instead of every poll. Still every 15 minutes while parked.

## 0.6.9 (29 November)

### Changed

- While parked, the doors and locks stream still resubscribes 30 seconds after the backend closes it, so a door, lock, unlock or the alarm shows within about 30 seconds instead of up to 5 minutes. A change on it keeps every stream live for 5 minutes and resubscribes the waiting ones at once (usage mode is then checked every minute). The other streams keep the 5 minute wait while parked.

## 0.6.8 (29 November)

### Changed

- The backend ends each live update stream after about 2 minutes, and every resubscribe is a request: about 6,000 a day across the streams (29 November diagnostics: 8 to 11 subscriptions per stream in under 20 minutes). While the car is parked and nothing is happening, a closed stream now waits 5 minutes before resubscribing. Nothing is lost: the first message of the new subscription is the current state. A command, a stream showing the car in use, charging, climate or driving resubscribes at once, as before. About 70% fewer stream requests while parked.
- Diagnostics show how long each stream's last subscription stayed open (`last_session_s`).

## 0.6.7 (29 November)

### Changed

- "At a charge location" is no longer asked on every poll when the car has no saved charge locations (it can't be at one). The Polestar 2 has none, so this saves about 144 calls a day. The Refresh button still asks.
- The charge now override state is read on every poll only while a charger is connected, and hourly otherwise (it only matters when a charge timer can be overridden).

## 0.6.6 (29 November)

### Changed

- The background check of usage mode (driving or parked) now runs every minute only while the car is in use. While it is parked it waits until a live update shows activity (unlocked, a door opened, the climate started, the car moved), and the normal poll still reads usage mode. Charging updates don't count, and neither does Inactive, which both cars report while charging. The Target SoC and amp limit are re-read every 5 minutes instead of every minute (and still straight after a change from Home Assistant). Before, all three were read every minute around the clock, about 4,300 calls a day.
- Values that a working live stream delivers (battery, location, parked location, doors and locks, climate, air purification, odometer) are no longer re-read by every poll; they are polled only when their stream has stopped, or every 30 minutes as a safety net.
- Charging no longer forces the active poll interval when the live battery stream is working: the stream already pushes the charge level. Before, a car on the charger had a full poll every 2 minutes all night.
- Slow-changing data is read less often than the poll: weather, health and the trip dashboard every 15 minutes (weather every 5 minutes, and the others every poll, while the car is in use, the climate runs or a trip just ended), charge timer and climate timer settings every 5 minutes, charge locations every 15 minutes, software update, OTA schedule and connectivity hourly.
- The car record (capabilities, limits, software install time) is re-read once a day instead of every 6 hours, and still straight after a software install completes.
- The Refresh button now reads everything, re-checks features the car said it didn't support, and re-reads the car record.
- A car that reports it is unreachable (power saving or no internet) for an hour is polled at three times the idle interval, at most every 30 minutes.

### Added

- When Polestar answers "too many requests" (gRPC RESOURCE_EXHAUSTED), polling pauses for 5 minutes, then 10, 20 and up to an hour if it happens again; entities keep their last values meanwhile.
- Diagnostics show how long ago each value was read by a poll, and how often "too many requests" happened.

## 0.6.5 (29 November)

### Added

- Outdoor temperature has the weather condition at the car as two attributes: `condition_code` (the number the weather service sends) and `condition` (Cloudy, Partly cloudy, Sunny, Rainy or Snowy). Names from the Volvo app; the Polestar 2 sent 3 and 4.
- Software update shows how long an offered update takes to install (`estimated_install_minutes`) and, when the backend sends them, how far ahead an install can be scheduled (`earliest_schedule_minutes_ahead`, `latest_schedule_minutes_ahead`) and `reschedule_limit_minutes`.2.16.
- Charging status now shows the detailed states the app shows, from the newer status field the car also sends: charge level good to go, charging en route, charging to minimum level, scheduled charging will or can't finish in time, smart charging won't finish in time, and discharging to home (V2H) or to devices (V2L). Cars that send only the older field show the same states as before.

### Fixed

- Software version showed the *offered* update while one was waiting (for example 4.3.0 on a car still on 4.2.11), because it read OTA discovery first. It now shows the installed version from the car record, as the app's Garage screen does, and the update entity's installed version is refreshed from the car record too, so it catches up even when the backend never reports the install as completed. Matches upstream's fix for #43 (kildahldev e96711e).

## 0.6.4 (29 November)

### Fixed

- Charging and climate settings carried the time zone of the operating system Home Assistant runs on, not Home Assistant's own. They match on Home Assistant OS, but a Docker install without `TZ` runs in UTC, which would put parking climate timers and charge times hours out. They now use Home Assistant's time zone, as the charging schedule already did.
- A parking climate timer switched off in the app has no event in its calendar, so its slot used to be stuck ("already in use"). Creating an event in that slot now replaces the timer and switches it on.
- Deleting a parking climate timer read the reply's request ID as its status, so a delete the car refused (offline, busy) was reported as done. The status is now read from the right field, and a refused delete shows the reason, as setting a timer already did.

## 0.6.3 (29 November)

### Changed

- The Time to target charge sensor is now called Time to charge for trip. The car's field is the charging time to a target distance, probably set by navigation when the next leg needs a charge, not the time to reach Target SoC. The entity ID is unchanged.
- The Charge now binary sensor is now called Charging schedule overridden, which says what it shows: on while charging was started in spite of the charging schedule. Off while the car charges normally. The entity ID is unchanged.
- README: install steps for the Home Assistant 2026.11 Marketplace (Settings → Marketplace → Add from link), with the HACS steps kept for 2026.10 or older. Manual install now uses `polestar.zip` from the latest release.
- Removed unused imports, and the issue templates point to Settings → Marketplace.

## 0.6.2 (28 November)

### Fixed

- **A refused command says "in use" plainly.** While the car is being driven, a command now fails with "The car is in use, so it can't take commands", instead of calling the car offline or repeating "in use" twice. A car that really is offline gets "The car has been offline since 20:18 (…)".

### Changed

- **The options dialog is clearer.** It's now titled Polestar C3 options, with Idle and Active poll interval labels, the default and range under each, and a note that polling reads Polestar's cloud copy of the car, so it doesn't wake the car. The old warning about 12V battery use is gone. Only the wording changed: your settings are kept.

## 0.6.1 (28 November)

### Changed

- **The trip sensors say which trip they follow.** The car sends these for the trip meter you reset yourself, so they're now called Trip meter (manual trip), Average speed (trip) and Average consumption (trip), next to Trip meter (auto) and Average speed (auto). Only the display names change: entity IDs, history and automations stay the same.

## 0.6.0 (28 November)

### Added

- **Has the car got the change yet?**
  - The Charge timer switch has a `sync_status` attribute: `synced` once the car has the change, or `syncing`, `retrying`, `retrying_car_offline` or `error` while it hasn't. It also shows `updated_at` and, when the backend sends one, `sync_message`, and `changed_by` (`mapp` for the app, or `car`). Until now a pending change looked the same as an applied one.
  - Target SoC and Charge current show `updated_at` (when the backend last changed the setting) and `changed_by`. These settings have no sync status.
  - Climate timers aren't included, because neither car sends a sync status for them.

 
- **Air purification last cycle has attributes:**
  - `started_at`: when the cycle started.
  - `measured_at`: when the cabin air was last measured.
  - `air_quality_index`: the car's own index, a different value from the PM2.5 that the Air quality sensor shows.
  - `pm2_5`.
  - `last_cycle_valid`.

 
- **Climate time remaining shows the longest climate run** as `max_runtime_minutes`, from the car record (30 on a Polestar 2).
- **Vehicle info shows more facts from the car record:**
  - `c3_driver_side`
  - `c3_gross_vehicle_weight_rating` (kg)
  - `c3_supports_pilot_assist`
  - `c3_charging_electric_inlet_dc_location`
  - `c3_parking_climatization_type`, `c3_parking_climatization_heating_type` and `c3_parking_climatization_max_runtime`
- **Charge now.** A binary sensor shows whether charge now is overriding the charge timer, read from the same backend state the app uses. Its attributes say the exact state, including pending, and which charge-now button the app offers (`charge_now`, `resume_schedule` or `not_applicable`). It's refreshed after Start or Stop charging.
- **Last charging error.** A diagnostic timestamp sensor listens to the backend's error stream, which stays silent until the car can't apply a change to charging or the climate timers. It then shows when that happened, with `setting`, `error` and `action` attributes, for example charge now, `car`, `start_override_charge_timer`. Its state changes, so automations can trigger on it.
- **The software update shows when the current software was installed.** An `installed_at` attribute comes from a car record field neither app names (92). An XC40 sends it about 47 s after its last OTA install finished. A car that has never had an OTA, such as a Polestar 2 still on its factory software, doesn't send it, so the attribute stays empty until the first OTA. The car record is now re-read every 6 hours and right after an install completes, instead of only at startup.
- **The VIN sensor shows the vehicle type code** from the car record: 534 for a Polestar 2, 536 for an XC40 / EX40.
- **The software update shows its full release notes** under "Release notes", converted from the backend's markup to plain text. The summary is now only the short description, without the markup.
- **Diagnostics include more of what the backend sends:**
  - The whole car record, with the VIN, PCID, battery pack serial, visual ID and registration redacted.
  - Fields the integration doesn't know yet, as `unknown_<n>` in every reply: for example charging fields 43, 44 and 45 in the car record. New fields now show up in a download before anyone maps them.
  - A few read-only calls the integration doesn't poll, made once when diagnostics are downloaded: car preview, connected services, Plug & Charge on/off, the error stream, charge now and data sharing.
  - The VIN, PCID and registration are also removed from values, not only from known keys.
- **Vehicle info shows whether the car is set up for Plug & Charge.** A new `plug_and_charge_ready` attribute on the Vehicle info sensor comes from the car record: true when the car has a Plug & Charge contract ID. `plug_and_charge_pcid` shows the contract ID, as the Polestar app does. Both are read-only, because Polestar's backend doesn't offer a remote on/off for a Polestar 2. Diagnostics redact the ID.
- **Air purification last cycle.** A diagnostic timestamp sensor shows when the last air purification cycle finished. It comes from the pre-cleaning reply the integration already reads.
- **Diagnostics show what the car lets the app set for parking climate.** These are the car record's flags for front seat, rear seat and steering wheel settings, the number of heat levels for each, and the steering wheel level count the select uses. The field numbers come from the Volvo app's proto: 8, 9, 10, 11, 15 and 16. Nothing changes in which entities appear. The Polestar 2 still has no climate seat, steering wheel or temperature settings, which matches the Polestar app, where it can only set these in the car.

### Changed

- **The Cabin air quality index sensor is now called Cabin PM2.5.** It has always shown PM2.5 in µg/m³, not the car's air quality index, which is now the `air_quality_index` attribute on Air purification last cycle. Only the display name changes: the entity ID, history and automations are the same.

### Fixed

- **Diagnostics are easier to read:**
  - The API call rate is only worked out after the first hour. Before that it multiplied the startup burst (every read once) out to a day, showing about 16,000 calls a day. A new `minutes_counted` shows how long the count covers.
  - Negative numbers from the backend are no longer read as huge positive ones. For example, the OTA schedule's `relative_time` is now -2 (nothing scheduled) instead of 18446744073709551614.
  - The car's `reports_light_warnings` list shows as numbers instead of a Python bytes string.
- **The alarm sensor now sees a triggered alarm.** The car reports its alarm in a field of the exterior reply that the integration skipped (15), so Alarm triggered could never turn on, even while the app showed the alarm and sent a notification. It now reads that field, and still checks the per-door alarm states as before. Both cars report `IDLE` when parked.
- **The charge current slider follows the car's own range.** The car record says which currents the car accepts: 6–32 A on an Australian Polestar 2, up to 48 A in North America. The slider was fixed at 6–32 A. The charge location actions now accept up to 80 A and check the value against the car's maximum.
- **Average speed sensors come back.** Polestar removed the dashboard service the average speeds came from (it now answers "Method not found"), so both sensors stayed hidden. The odometer reply carries the same two values (fields 5 and 6), and the sensors now fall back to it.
- **Reading the remote data-sharing setting no longer times out.** It's a stream in the app, but the library read it as a single reply and waited for a close that never comes. It now takes the first message. No entity uses it today; this is the library getter only.
- **Start charging and Stop charging report the car's answer correctly.** The reply carries its status in field 1, but the integration looked for it inside a field-3 envelope, so it read every reply as undefined and the command could show as failed even when the car accepted it. Only SUCCESS now counts as success; a validation, internal or not-found error is reported as a failure. From ericyew ([67952fd](https://github.com/ericyew/unofficial-polestar-api/commit/67952fdf5d5bf453d52fc3a7a992b613c288598b)), originally upstream v0.4.0.
- **The Target SoC slider starts at the car's own minimum.** The car record says the lowest target charge level the car accepts (40 % on a Polestar 2). The slider used to start at 20 %, so values the car would refuse could be picked. When the car doesn't report a minimum, the slider still starts at 20 %.
- **Steering wheel heating options follow what the car reports.** The car record says how many steering wheel heat levels it has (parking climate field 16). When it says one, the select offers only Off and Level 3, on any model. When the car record isn't available, it still falls back to treating a Polestar 4 as on/off. From ericyew ([4d3f4bf](https://github.com/ericyew/unofficial-polestar-api/commit/4d3f4bf1d2f97e2e2e3f16598285de4b9268d683)).

## 0.5.1 (27 November)

### Added

- **Engine coolant low** binary sensor (health field 7). Diagnostic, Problem when the car says the level is too low. Hidden on a car that never reports a coolant level.

### Fixed

- The **Documentation** link on the integration's page in Home Assistant opened a page that does not exist; it now opens this repository.

## 0.5.0 (27 November)

### Added

- **Cold battery** sensor: whether the high-voltage battery is cold, or predicted to be cold, optionally with low charge (battery field 30). Useful for preconditioning in winter. From ericyew ([5ebf781](https://github.com/ericyew/unofficial-polestar-api/commit/5ebf781e15ea2be9229a3f9fee5e4cc9d3fe5158)), found by comparing Polestar app 5.13.0 and 5.15.1. Not yet seen from a real car.
- **Battery thermal event** binary sensor (safety): a high-voltage battery thermal event reported by the car (health field 48). The car leaves the field out when there is no event, so it reads off. Same source; the Volvo app has the same field and a help screen for it. Listed under Diagnostic. Reads Safe on a Polestar 2.
- **Open boot** and **Close boot** buttons for cars with a power tailgate. They use the same command as the Volvo app (`TailgateControl`) and only appear when the car reports power tailgate control (car record, locks field 7); the Polestar 2 reports it. Open and close both work on a Polestar 2 (27 November).
- **Service plan** diagnostic sensor: the car's prepaid service contract as the Polestar app's Service screen shows it. The state is the plan name; attributes give its status, last day, and each product's start, end and mileage limit (for example car wash, scheduled maintenance, pick-up and delivery). It only appears when Polestar returns a plan for the car, read at startup and every 3 days; a plan that appears later shows after a restart. Many accounts get none (an Australian fleet order did not); a UK-market account reported one. Investigation in [#37](https://github.com/BeauGiles/ha-polestar-c3/pull/37).

### Fixed

- **Software update shows the update icon, not the Polestar logo.** Setting no picture was not enough: Home Assistant's update entity falls back to the brand logo, so the entity now overrides the picture outright.
- **Cold battery is hidden on cars that don't report it.** The Polestar 2 leaves the field empty, so the sensor only ever read Unknown. It is now disabled when the car reports nothing for it, and comes back by itself if the car starts sending it (Polestar 3 and 4 are expected to).
- **Clearer idle states.** Climate request type and Climate running status show "Not running" instead of "Undefined". Unavailable reason shows "Not applicable" while the car is available, instead of Unknown. The state values (`undefined`, `none`) are what automations see.
- **Streamed values survive a full poll.** If a poll endpoint is unsupported for a value that a live stream delivers (for example an odometer that only arrives by stream), the poll used to clear it. The streamed value is now kept, and the poll result is built on the current data so nothing it did not fetch is reset. Port of ericyew's [0da9bc1](https://github.com/ericyew/unofficial-polestar-api/commit/0da9bc1b692d86bf5f115464cd1ed80f2829f6eb); on this fork it only mattered for cars whose poll endpoint is unsupported.

### Changed

- **Charge port hidden on the Polestar 2.** Its charge port status stays closed even with a cable in (as on the electric Volvo XC40 and C40, the same CMA platform), so the sensor is disabled. It is decided from the model, as no capability flag covers it; you can still enable it.
- **Honk and flash is now Lights and horn, and Honk is now Horn**, as the Polestar app calls them (Flash lights already matched). The entity IDs are unchanged.
- **Boot and bonnet, not tailgate and hood.** The Tailgate binary sensor is now called **Boot** and Hood is **Bonnet**, matching Boot lock and the Australian (and UK) wording. Only the names change; existing entity IDs stay.
- **Entity sections tidied** (one rule for both integrations: Diagnostic for health warnings that normally read OK, technical details and versions):
  - to Diagnostic: **12V battery**, **Brake fluid**, **Light status**, **Online** (Connection and In use cover the main view) and **Software version**;
  - to the main section: **Climate time remaining**, which is useful on a dashboard while the climate runs.
- **Name casing:** Battery capacity, Internet activation and Vehicle info (were Battery Capacity, Internet Activation, Vehicle Info).
- **Software update status** (was Software state): the car's over-the-air update progress, with a download icon. "Unknown" now reads **No update** when nothing is downloading or installing; two other states read more clearly.
- **Software update** uses Home Assistant's standard update icons (a package, with an arrow when an update is available) instead of the Polestar logo.
- **Connection reads "In use" while the car is being used**, matching the Polestar app, instead of "Offline: car in use". Polestar reports the car unavailable for remote commands while it is driven, so it never really was offline. Other reasons still read "Offline: …". The In use binary sensor is unchanged.
- The `X-Polestar-Force-Update-Version` header is now `5.15.1`, matching the app version in the user agent (`5.15.1b9417`).

## 0.4.3 (27 November)

### Fixed

- **Accounts asked for a one-time SMS code after the password** got a generic sign-in error in setup and reauth. Polestar ID now sends some accounts to a "required action" page first, usually a one-time text message code to verify the phone number (`otp-phone`). It happens once per account. Setup, reauth and reconfigure now say to sign in once at polestar.com or in the Polestar app, then try again. Accepting new terms lands on the same page and gets the same message. Entering the code in Home Assistant is not supported. Checked against the live flow on two accounts: one with the step pending, one without.
- **No repeated texts.** After Polestar asks for that step, the integration stops signing in with your password by itself (each attempt could text you another code) until you sign in again from Home Assistant.

## 0.4.2 (27 November)

### Fixed

- **Sign-in works again.** Since 26 November Polestar ID hands the login over to a new Keycloak page on `auth.polestar.com`, so every new setup and reauth failed with "Could not find resume path in auth response". The integration now signs in on that page and follows the redirects back to the app. The old login page is still supported if Polestar switches back. Refresh tokens and the token exchange are unchanged. Upstream fix by TheOriginal92 ([kildahldev/unofficial-polestar-api#47](https://github.com/kildahldev/unofficial-polestar-api/pull/47)), tested upstream on a Polestar 4 and with simulated replies here, not yet on our Polestar 2.
- **One-time code (2FA) prompt:** if Polestar asks for a one-time code after the password, the setup and reauth forms now say so ("sign in once at polestar.com with this account, then try again") instead of "Invalid email or password". Entering the code in Home Assistant is not supported.

### Changed

- **README rewritten** for this project (it was still the upstream library's README), with an unofficial and unsupported warning that points to Polestar's official Data Portal where it is available. The separate integration README is folded into it.
- Documentation uses GitHub alert boxes (note, tip, important, warning) for the points that matter.

## 0.4.1 (21 November)

### Fixed

- **Creating and editing parking climate timers from the calendar** (`calendar.create_event`, the calendar UI) failed with "start must be a date-time". Home Assistant passes the start under `dtstart` and the integration read `start`. Upstream fix by Martin Leisssoo ([kildahldev/unofficial-polestar-api#41](https://github.com/kildahldev/unofficial-polestar-api/pull/41)), tested on a Polestar 2. Deleting timers was never affected.
- **Setting the Charging amp limit** now checks the car's delivery status. A refused command (for example car offline) used to look successful. Upstream fix by vladyspavlov ([kildahldev/unofficial-polestar-api#35](https://github.com/kildahldev/unofficial-polestar-api/pull/35)), tested with synthetic replies only, not a real car capture.

### Changed

- **New integration icon and logo** from Rick van der Staaij ([kildahldev/unofficial-polestar-api#28](https://github.com/kildahldev/unofficial-polestar-api/pull/28)), easier to recognise at small sizes. The Inkscape source is included.

## 0.4.0 (11 to 21 November)

### Read this before updating

- **Sensor states are lowercase keys.** Charging status, Charger connection, Usage mode and the other enum sensors report keys such as `charging`, `idle`, `scheduled`, `done`, `connected`, `disconnected`, `driving`, and the frontend shows translated text. Automations and dashboards that compare to `Charging`, `Idle` or `Connected` must use the lowercase keys. Charging status: `charging, idle, scheduled, discharging, error, smart_charging, done, smart_charging_paused`. Charger connection: `connected, disconnected, fault`. Usage mode: `abandoned, inactive, convenience, active, driving, engine_on, engine_off`.
- **The Connection sensor state is short:** `Online`, `Offline: <short reason>` or `Unknown`. The longer explanation and `offline_since` are attributes.
- **Entities were removed or merged** (see Removed). Their registry entries are deleted at setup, and the data they showed moved to attributes on the surviving entity.
- **Display names changed**, entity IDs did not.
- **Climate target temperature and the front seat and steering wheel heating selects are hidden on cars without rear seat settings** (the Polestar 2). The car record has no separate flags for these, so this is a heuristic: a car with front heating but no rear heating would lose them too.
- The three parking climate timer calendars are in the Configuration category and off by default. Existing installs keep their registry state; disable or enable them in the entity settings.
- **Why it is called "Polestar C3":** the integration was renamed (11 November) to tell it apart from the web-based GraphQL [Polestar API](https://github.com/pypolestar/polestar_api) integration (`polestar_api`). This one uses the C3 gRPC services that the Polestar app itself uses, which is why it has live streams, command results and the car's capability flags that the GraphQL one cannot offer. Keeping the two names distinct also avoids confusing their entities in Home Assistant.
- [`polestar_api`](https://github.com/pypolestar/polestar_api) (the older GraphQL integration) is not needed. Move automations and dashboards to this integration's entities before removing it.

### Harmonised with Volvo C3

- Shared entity names in sentence case: Service required, 12V battery, Brake fluid, Washer fluid, Front left door and window, Charge port, Online, State of charge, Outside temperature, Time to full charge, Trip meter (auto) and (manual), Cabin air quality index, Flash lights, Honk and flash, Lock with reduced alarm, Charging amp limit, Target SoC and Target SoC mode, Climate target temperature, Front left seat heating (and the other seats and steering wheel; the timer ones are "Timer front left seat heating"), Climate, Air purification, Charging schedule with Charging schedule start and end, Boot lock.
- Same stored state vocabulary and translated display states as Volvo, whole-number display by default for distance, range, battery, speed and times, entity categories, and the same attribute names for warnings.
- Same behaviour: Start charging is refused with a clear message when the car is not plugged in; Alarm triggered shows OK instead of Unknown when no alarm is reported; In use follows the availability reason; reconfigure flow; entity names from translations; entities hidden for features the car says it lacks.
- Config entry named like Volvo's: model and year.

### Added

- **Tyre warning grade:** per-wheel attributes (`ok`, `very_low`, `low`, `high`) on cars that report individual tyre pressures. Individual pressure sensors appear only on those cars.
- **Service required** attributes `service_urgency` (`almost_due`, `due`, `overdue`) and `service_reason` (`regular`, `engine_hours`, `distance`).
- **Plain-English command failures:** car offline, privacy mode on, car being driven, another command in progress, timeouts. "undefined" is never shown.
- **Average speed** and **Average speed (auto)** sensors. They are hidden when the car sends no value, which is the case on the Polestar 2.
- **Alarm triggered**, **In use**, **Light status** (one attribute per light), fluid and warning problem sensors, and a once-a-minute availability refresh.
- **Adaptive polling:** a shorter interval while charging, driving or running climate, and for 5 minutes after a trip.
- **Lock with reduced alarm**, **Location address**, **Boot lock** (merged with the old Unlock trunk button), **Connection** sensor, **VIN** sensor with model year, battery capacity, internet activation, build week, a verbose **Vehicle info** sensor with one attribute per field, optional registration plate.
- Combustion-only entities are hidden on electric cars.
- Capability gating from the car's own record: charge locations, window and sunroof control, target SoC presets, average consumption sensors, rear seat heating, climate timer slots, tyre pressure, service warning, air purification, honk, flash, light warnings.
- Diagnostics download, reconfigure flow, live streams, and the single-flight token refresh and endpoint handling carried over from the November 11 rework.

### Changed

- **Cabin air quality index** now reports PM2.5 in µg/m³ (PM2.5 device class), like Volvo's, and the separate PM2.5 sensor is gone. The entity keeps its old ID.
- **Target SoC and Charging amp limit** are re-read every minute, so changes made in the Polestar app show up within about a minute. The app does not push these.
- Charge locations are hidden when the car has none saved.
- The privacy setting is read in the background so its timeout no longer stalls polls.
- The vendored `polestar_api` library replaces the PyPI dependency.
- The app version sent to Polestar is now `PolestarApp/5.15.1b9417 Android/14` (was `5.15.0b1118`), matching the current Polestar app.

### Removed

- **Last seen sensor.** It changed every few seconds while charging and filled the activity log. Connection keeps `offline_since`.
- **PM2.5 sensor** (merged into Cabin air quality index).
- **Target SOC sensor** (the Target SoC number shows it).
- **Duplicate Pre-cleaning switch** (one Air Purification switch remains) and the pre-cleaning runtime, start reason and error sensors, which are now attributes of the Air purification switch.
- **Climate sensors** for end time, current temperature, target temperature, seat and steering wheel heating: attributes of the Climate switch, and the heating selects show the choice.
- **Four assumed-power Charging time sensors.**
- **Remote function data sharing (privacy) sensor** and its background fetch.
- **Sunroof sensor** (the Polestar 2 has none).
- Other duplicate entities, with their data folded into the switches.

### Fixed

- Vehicle info attributes are JSON safe (raw bytes used to break state updates).
- The Tyre warning is no longer hidden on cars that omit the tyre warning flag.
- The charge timer switch reads off, not unknown, when no timer is set.
- Software info returns at once when empty and falls back to the installed version from the car record.
