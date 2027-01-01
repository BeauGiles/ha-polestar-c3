# Testing: what needs confirming

Features marked ◯ in the [README](README.md#features), and 🧪 in the comparison with Volvo C3, work in tests but haven't been confirmed on enough real cars. If your car can check one, please try it and tell us with a [Car report](https://github.com/BeauGiles/ha-polestar-c3/issues/new?template=car_report.yml), naming the feature. A short "works on my Polestar 3" helps as much as a bug report. The [comparison](docs/compared-to-volvo.md) covers both integrations: 🧪 marks in the Volvo C3 column are in [Volvo C3's TESTING.md](https://github.com/BeauGiles/ha-volvo-c3/blob/main/TESTING.md).

**Before reporting a problem**, turn on debug logging (Settings → Devices & services → Polestar C3 → Enable debug logging), try the feature again, then download the log and the diagnostics file and attach them. Both leave out the VIN, location and IDs, but read them before you post.

## Can be checked on the maintainer's cars

These need only an XC40 Recharge or a Polestar 2, and will be ticked off first.

| Feature | How to check |
|---|---|
| A climate command right after its opposite | Turn the Climate switch on, then off within 5 seconds, and the other way round. The car should end up as last asked each time, and the switch should keep showing your last choice while the car catches up. |
| `pending_target` on Target SoC | While the car is asleep, change the charge limit in the app or Home Assistant, then press Refresh. The attribute should show the new limit until the car takes it, then go away. |
| A refused timer delete shows an error | Delete a timer calendar event while the car is offline. Home Assistant should show an error, not success. |
| Time to charge for trip, time to minimum SoC | Plan a trip in the car that needs a charge stop (for example with Google Maps sending you to a DC fast charger), or set a minimum SoC on a charge location. Note when each sensor gets a value. The Volvo app added "how long to charge before you can continue" for the EX90 and ES90 (6.9.0), so newer cars may be the only ones that send it. If it stays at 0 for the whole trip, treat it as not supported on that car, not as a bug. |

## Needs other owners

| Feature | Cars | How to check |
|---|---|---|
| Saved charge locations, at charge location, managing them (services) | Cars with charge locations saved in the app (the Polestar 2 has none) | Do the locations match the app, does At charge location turn on when parked at one, and do the create, update and delete actions show in the app? The actions refuse until the car has a saved location, so save one in the app first. Each location also gets minimum charge level, amp limit and (where offered) optimised charging entities: change each and check the app shows it, and tell us if the car refuses one. |
| Service plan | Cars with a prepaid service contract | Do the products, end dates and mileage limits match the app? |
| Controls for a car with one climate timer | A Polestar 4 (or any car with one climate timer slot) | With the Climate timers option on: set the departure time with no timer, turn repeat weekly on, tap several days quickly, turn repeat off. The app should show the same each time. |
| Charging phases | Any, on an AC charger where you know the phase count | While charging, does the `phases` attribute of **Charging current** match the charger? If it is empty or wrong, attach the diagnostics, downloaded while charging. |
| Battery energy available, energy gain when warm, discharge power limit | Cars that report them (not the XC40 or Polestar 2) | Attach the diagnostics from a cold and a warm battery, with the state of charge. Do the values look right for the battery's size? |
| Battery thermal event | Any | Tell us if this sensor ever turns on, and what the car showed. |
| Manual battery preconditioning | Cars that show a Start preconditioning button in the app (the Polestar 3 on software later than 3.2.12, newer cars) | Turn **Battery preconditioning** on, then off. Does the car start and stop, does **Battery preconditioning status** follow (also when started from the app), and does `ending_at` match the app? If the switch is missing, attach the diagnostics and say whether the app shows the button ([#148](https://github.com/BeauGiles/ha-polestar-c3/issues/148)). |
| 12V battery level | A Polestar 3 or 4 | Is there a **12V battery level** sensor, and does it match what the app or another tool shows at the same time? Send a [Car report](https://github.com/BeauGiles/ha-polestar-c3/issues/new?template=car_report.yml) with the result. If there isn't one, attach the diagnostics. |
| China region | A Polestar 2 or other C3 car with a China account | Not built yet ([#158](https://github.com/BeauGiles/ha-polestar-c3/issues/158)). China accounts use a different discovery host, so they can't connect today. Tell us if you can test a branch. The Polestar 4 in China uses a different backend and won't work either way. |

## Confirmed

Features move here, with the car and month, once confirmed. Then their 🧪 comes off in the README.

- Boot open and close: Polestar 2, Nov 2026
- Weather condition, outside air quality and pollen: Polestar 2, Dec 2026
- Parking climate timers (switches, calendars, Next climate timer, deleting a timer, timers made in the app showing up): Polestar 2, Dec 2026
- Time zone for timers and the charging schedule (AEDT): Polestar 2, Dec 2026
- Last command, including timer changes: Polestar 2, Dec 2026
- Charging status through a whole charge (no flicker to idle; unplugging and done show at once): Polestar 2, Dec 2026
- Adding a timer with `set_climate_timer` (targeting the car, first empty slot), changing one with `change_climate_timer` (only the time changes), and the error when all 8 slots are in use: Polestar 2, Dec 2026
- Replacing a timer switched off in the app (an event in its calendar replaces it and switches it on): Polestar 2, Dec 2026
- Climate action (Heating, then Off): Polestar 2, Dec 2026
- Climate action (Cooling, then Off) and Home Assistant showing a one-off timer switched off soon after its climate ends: Polestar 2, Dec 2026
- Lock then unlock within 5 seconds, and the other way round: Polestar 2, Jan 2027
- One-off climate timer: off soon after its climate ends, and **Next climate timer** clears instead of showing next week: Polestar 2, Jan 2027
- `polestar.start_climate` with the car, and with one of its entities, as the target: Polestar 2, Jan 2027
- Charging current's `phases` on single-phase AC (1, on a 10 A portable charger): checked on a Volvo XC40 with [Volvo C3](https://github.com/BeauGiles/ha-volvo-c3), Jan 2027. Not yet checked on a Polestar or on three-phase.
