# Backends and services

The Polestar app talks to cars over two backends: **C3**, Volvo Cars' connected-car platform, and **PCCS**, Polestar's own newer one. Polestar C3 only uses **C3**. A car that Polestar serves over PCCS won't work.

None of this is documented by Polestar. The code is the reference: `src/polestar_api`, with the service paths in `backend.py`, one file per service in `services/` and the messages in `models/`.

## C3 services used

The server is looked up at `cnepmob.volvocars.com`.

| Service | What for |
| --- | --- |
| `services.vehiclestates.*` | Battery, availability, exterior, climate, odometer, health, air purification |
| `invocation.InvocationService` | Commands: lock, climate, windows, boot, horn and lights |
| `chronos.services.v1.*` | Target SoC, amp limit, charge now, charge locations, climate timers, charging errors |
| `chronos.services.v2.GlobalChargeTimerService` | Charging schedule |
| `car_information.CarInformation` | The car's record: what it is and what it supports |
| `dtlinternet.DtlInternetService` | Live and parked location |
| `weather.WeatherService` | Weather at the car |
| `ota_mobcache.*` | Software updates: what is offered, schedule, install, cancel |
| `userServices.PrivacySettings` | Whether data sharing is on |

Zeros are left out of a reply, so a missing number can mean 0.

## Fields worth knowing

- **12V battery level:** health field 49, a percentage. No car has been confirmed to send it.
- **Charging phases:** battery field 32, the number of AC phases the car is charging on (1 or 3). It is shown as the `phases` attribute on **Charging current**.

## C3 and PCCS

| | C3 | PCCS |
| --- | --- | --- |
| Owner | Volvo Cars, shared with Polestar | Polestar only |
| Server | Looked up at `cnepmob.volvocars.com` | `api.pccs-prod.plstr.io` |
| Service names | `invocation.InvocationService` | `pccs.invocation.v1.InvocationService` |

Both have the same services with the same messages. Only the names and the connection differ.

**Which cars use which:** Polestar's servers decide per car, not per model, with a `remoteControlType` in the car list. `pccs` means PCCS; anything else (`classic`, `icup`, `huanfu`) means C3. The Polestar 2 uses C3, and newer models are the ones moving to PCCS. The app can also move single functions of a car between backends by remote setting.

**Why PCCS isn't supported:** upstream's library had a PCCS profile that its Home Assistant integration never used, so it was removed here. Supporting those cars would mean adding the PCCS service names, server and sign-in back. The messages wouldn't change.

## Where this comes from

Reading the Polestar app 5.16.0 and the Volvo Cars app 7.6.0 (November 2026), and replies from a Polestar 2.
