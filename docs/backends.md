# Backends: C3 vs PCCS

The Polestar app talks to cars over **two** gRPC backends: **C3** (Volvo Cars' connected-car platform, shared with Volvo) and **PCCS** (Polestar's own newer platform). This integration targets **C3**, and this fork has deliberately **removed the PCCS backend** carried by upstream (see [the shared-C3 library design](https://github.com/BeauGiles/ha-volvo-c3/blob/main/docs/design-shared-c3-library.md)). This note records what the two backends are, how the app routes a car to one of them, and why PCCS cars are out of scope here.

> **Source:** static analysis of the Polestar iOS app (5.16.0) and, for comparison, the Volvo Cars app (onCall 7.6.0) — string tables, SwiftProtobuf reflection metadata, and the gRPC service paths both apps embed. Not from live captures. Service paths and host names are verbatim; treat exact protobuf field numbers as "verify against a real message".

## The two backends

| | **C3** | **PCCS** |
|---|---|---|
| Full name | Volvo Cars Cloud Connectivity | Polestar Cloud Connectivity Service |
| Owner | Shared Volvo/Polestar platform | Polestar-only |
| Discovery | `cnepmob.volvocars.com` returns the per-car gRPC endpoint (`grpcHost`/`grpcPort`) at runtime | Static host `api.pccs-prod.plstr.io` (also `-dev`, `-staging`) |
| gRPC packages | `invocation.*`, `car_information.*`, `services.vehiclestates.*`, `chronos.services.v1/v2.*`, `dtlinternet.*` | the same services under `pccs.*` with a `.v1`/`.v2` version segment |
| Transport | gRPC over HTTP/2; also BLE (phone-as-key) via VocmoSDK | gRPC over HTTP/2; DPoP-bound tokens |

The two backends expose the **same logical services** with identical message shapes — only the gRPC package path differs. (That's why upstream could serve both from one `BackendProfile` map in `backend.py`, and why this fork could drop PCCS by simply removing that profile.)

### Service path mapping (representative)

| Service | C3 path | PCCS path |
|---|---|---|
| Invocation (commands) | `/invocation.InvocationService` | `/pccs.invocation.v1.InvocationService` |
| Battery | `/services.vehiclestates.battery.BatteryService` | `/pccs.vehiclestates.services.battery.v1.BatteryService` |
| Parking climate | `/services.vehiclestates.parkingclimatization.ParkingClimatizationService` | `/pccs.vehiclestates.services.parkingclimatization.v1.ParkingClimatizationService` |
| Charge timer | `/chronos.services.v2.GlobalChargeTimerService` | `/pccs.chronos.services.v2.GlobalChargeTimerService` |
| Location | `/dtlinternet.DtlInternetService` | `/pccs.location.v1.LocationService` |

## How a car is routed to a backend

The Polestar app chooses the backend **per car, not per model**. When it fetches the car list, each car carries a `remoteControlType`, delivered by the `cnepmob` registration endpoint:

```
none, classic, icup, account_linking, huanfu, pccs
```

- `pccs` → the car is served by the **PCCS** backend (`PCCSCar`).
- everything else (`classic`, `icup`, `huanfu`, …) → **C3** (`VocmoCar` / `ICupLiteCar`).

Two refinements seen in the app:

1. **A global PCCS override** (`PCCSConfiguration { enablePCCS, forceFetchPCCS, useC3ForUserManagement }`) can push the app onto PCCS during a rollout, independent of the per-car type.
2. **Per-function routing** inside an iCup car via an `ICupFeatureToggle` (`useC3ForBattery`, `useC3ForClimate`, `useC3ForClimateTimers`, …). `HybridBatteryController` / `HybridClimateController` hold both a C3 and a Vocmo controller and pick per call. These toggles come from remote config, so Polestar can move functions between backends without an app update.

**There is no model → backend table in the app.** Which backend a given VIN uses is a server-side decision. Newer connectivity (the Polestar 3/4/5 generation) is what moves to `pccs`; the Polestar 2 lineage stays on C3.

## Where Volvo fits

The Volvo Cars app (onCall 7.6.0) was analysed for comparison:

- **Volvo is C3-only.** No `pccs` string and no `plstr.io` host appear anywhere in its binary. It uses `cnepmob.volvocars.com` discovery (now the `v2` content type) → C3 gRPC hosts such as `cepotel.eu.prod.c3.volvocars.com`, with the same `invocation.*` / `car_information.*` / `chronos.services.v1.*` packages this integration uses.
- **No backend selector.** Unlike Polestar, the Volvo app has no `remoteControlType`/platform enum — there's only one backend to pick.
- **Even the newest EVs are on C3.** `EX30` and `EX90` are reached through the same C3 discovery.

So **PCCS is specifically Polestar's** newer platform (`plstr.io`); the C3 platform (`volvocars.com` / cnepmob) is the common ground this fork and [ha-volvo-c3](https://github.com/BeauGiles/ha-volvo-c3) share. One useful corollary: the Volvo app carries `invocation.ManualBatteryPreconditioningStart/Stop` on **C3**, confirming manual battery preconditioning is defined on the C3 invocation service and is not PCCS-only.

## What this means for this integration

- This integration speaks **C3** (cnepmob discovery → C3 gRPC). It works for any car whose `remoteControlType` resolves to a C3 variant — the Polestar 2 lineage and any newer car the server still serves over C3.
- A Polestar whose `remoteControlType` is `pccs` is **not reachable by this fork**, by design — the PCCS profile was removed. Re-supporting those cars means re-adding the PCCS service paths (the `PCCS` profile upstream kept) plus PCCS discovery/auth (static `api.pccs-prod.plstr.io`, DPoP). The message models are shared, so the work is mostly paths + connection setup, not re-modelling.
