# Testing: what needs confirming

Features marked 🧪 in the [README](README.md#features) work in tests but haven't been confirmed on enough real cars. If your car can check one, please try it and tell us with a [Car report](https://github.com/BeauGiles/ha-polestar-c3/issues/new?template=car_report.yml), naming the feature. A short "works on my XC60" helps as much as a bug report. The README's table covers both integrations: 🧪 marks in the Volvo C3 column are in [Volvo C3's TESTING.md](https://github.com/BeauGiles/ha-volvo-c3/blob/main/TESTING.md).

**Before reporting a problem**, turn on debug logging (Settings → Devices & services → Polestar C3 → Enable debug logging), try the feature again, then download the log and the diagnostics file and attach them. Both leave out the VIN, location and IDs, but read them before you post.

## Can be checked on the maintainer's cars

These need only an XC40 Recharge or a Polestar 2, and will be ticked off first.

| Feature | How to check |
|---|---|
| A refused timer delete shows an error | Delete a timer calendar event while the car is offline. Home Assistant should show an error, not success. |
| Replacing a timer switched off in the app | Switch a timer off in the app. Add an event in that timer's calendar: it should replace the timer and switch it on. |
| Time zone | Set a timer or the charging schedule and check the time in the app matches. Most useful just after the clocks change, or on a Docker install. |
| Time to charge for trip, time to minimum SoC | Plan a trip in the car that needs a charge stop, or set a minimum SoC on a charge location. Note when each sensor gets a value. |

## Needs other owners

| Feature | Cars | How to check |
|---|---|---|
| Service plan | Cars with a prepaid service contract | Do the products, end dates and mileage limits match the app? |
| Battery thermal event | Any | Tell us if this sensor ever turns on, and what the car showed. |

## Confirmed

Features move here, with the car and month, once confirmed. Then their 🧪 comes off in the README.

- Boot open and close: Polestar 2, Nov 2026
