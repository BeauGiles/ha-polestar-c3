# How updates work

How Polestar C3 keeps Home Assistant up to date while making as few requests as it can. The intervals are set in [Options](../README.md#options).

Battery, location, doors and locks, climate, odometer and the car's usage mode are streamed in real time, so polling mainly covers the rest. **In use** and **Connection** follow the usage mode stream, so they change within seconds of the car being unlocked or driven. A streamed value is only polled when its stream has stopped, or every 30 minutes as a safety net.

Polestar ends each stream after about 2 minutes, and each resubscribe is a request, so streams resubscribe only as often as they need to:

| When | Streams resubscribe |
| --- | --- |
| Something happens (a door, unlock, plug in, end of a trip, a command) | At once, and for 3 to 5 minutes after |
| In use | At once, except odometer, climate and air purification, which only change at the start or end of a trip: they wait until the trip ends |
| Charging | Battery and climate at once; the rest as if parked |
| Parked | After 5 minutes; odometer, location and air purification after 15; battery after 30 seconds and climate after 1 minute, so plugging in or starting climate from the app shows soon after |
| Always: doors and locks (the lookout) | After 30 seconds, so a door, unlock or the alarm shows within about 30 seconds and wakes the rest |

The charging error stream is only open for 5 minutes after the car is plugged in and after a command, since an error is only sent at the moment a change fails.

Data that changes slowly is read less often than the poll:

| Data | How often |
| --- | --- |
| Weather and health | Every 15 minutes (5 while in use) |
| Charge and climate timer settings | The **Settings check interval** option while parked and unplugged; every 5 minutes while in use or plugged in |
| Parked location | Every 30 minutes, and 1 and 3 minutes after a trip ends² |
| Charge now override | Every poll while plugged in, hourly otherwise |
| Charge locations | Every 15 minutes¹ |
| Software updates, connectivity, outside air quality and pollen | Hourly |
| Car record (capabilities) | Daily |

1. Whether the car is at one is read only when it has saved locations.
2. Under a minute of driving counts as a trip only once the odometer has moved.

- **Refresh** reads all of it at once, re-checks features the car didn't support, and re-reads the car record.
- After a command, only what that command changes is read again: after 3 seconds, then up to five more times over about 2 minutes, stopping as soon as the car reports a change. What a live stream already covers is read at most twice.
- What the car answers "not supported" to is remembered for that car across restarts, so startup doesn't ask again. It is re-checked daily.
- The **Last successful update** sensor (off by default) shows when a poll last got an answer, even with nothing new. Live updates don't move it, only polls.
- A car that reports it is unreachable (power saving or no internet) for an hour is polled at three times the idle interval (at most every 30 minutes).
- If Polestar answers "too many requests", polling pauses for 5 minutes, doubling each time it happens again, up to an hour.

> [!NOTE]
> None of this polling wakes the car. It reads what Polestar's cloud already has, which the car sends when it chooses.

For what one car actually did, see [Diagnostics](diagnostics.md): its event history shows each pushed change, stream failure and poll interval change, and it counts every connection.
