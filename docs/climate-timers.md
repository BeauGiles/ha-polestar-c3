# Climate timers

Turn on the **Climate timers** option in **Settings → Devices & Services → Polestar C3 → Configure**.

With the option on, each timer slot¹ gets a **Climate timer** switch and a **Parking climate timer** calendar. There is also a **Next climate timer** sensor, and the three climate timer actions ([Services](../README.md#services)).

- A switch turns its timer on or off without changing it, as in the app. Its attributes give the time, days, repeat and whether the car has the change yet (`sync_status`).
- Each switch and calendar is named after its timer, as the app lists them (**Climate 07:00 Mon–Fri**, **Climate 16:00 Sun (once)**), and the name follows the timer when it changes. Entity IDs stay `climate_timer_1` and so on.
- Empty slots (**Climate timer 3 (empty)**) are hidden, and show again when a timer is added to them, from the app or with `set_climate_timer`.
- Timer temperature and seat and steering wheel heating appear only on cars whose record says they have timer settings². Battery preconditioning is experimental, as the Polestar app never sets it.
- A car with one timer³ also gets **Climate timer departure time**, **Climate timer repeat weekly** and a switch for each day. A timer that doesn't repeat runs the next time the clock shows its departure time. The day switches are unavailable unless it repeats weekly.
- The timers are not read at all while the option is off. If you used a timer calendar before 0.6.11b6, the option was turned on for you.

1. As many as the car allows, up to eight. A Polestar 2 allows eight; three if the car doesn't say; none on a car without timers.
2. Not a Polestar 2: it always uses 22°C.
3. A Polestar 4.

## Actions

- `set_climate_timer` adds a new timer in the car's first empty slot, and says so when all slots are in use.
- `change_climate_timer` changes a timer in place; give only what changes. On a car with one timer slot this is how its timer changes, as `set_climate_timer` only adds.
- `delete_climate_timer` deletes a timer.

They need the climate timers option turned on. Fields are in **Developer tools → Actions**. To use them from Claude, Gemini or Assist, see [Using with an AI assistant](ai-assistant.md).
