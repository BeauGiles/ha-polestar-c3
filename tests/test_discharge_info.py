"""Battery discharge info (battery field 27): energy available now, the gain once warm, and the power limit."""

from __future__ import annotations

import json
import struct
from pathlib import Path

from polestar_api.models.battery import Battery, DischargeInfo

from .test_climate_sync import utils  # noqa: F401  (the utils.py loader fixture)

ROOT = Path(__file__).parents[1] / "custom_components" / "polestar"


def _discharge(available: float, increase: float, limit: float) -> bytes:
    inner = (
        b"\x0d" + struct.pack("<f", available) + b"\x15" + struct.pack("<f", increase)
        + b"\x1d" + struct.pack("<f", limit)
    )
    return b"\xda\x01" + bytes([len(inner)]) + inner  # field 27, length-delimited


def test_discharge_info_is_read():
    battery = Battery.from_bytes(_discharge(52.5, 6.25, 120.0) + b"\x10\x37")  # and charge level 55

    assert battery.discharge_info == DischargeInfo(52.5, 6.25, 120.0)
    assert battery.charge_level == 55


def test_no_discharge_info_when_the_car_sends_none():
    assert Battery.from_bytes(b"\x10\x37").discharge_info is None


def test_the_car_sends_it_or_not(utils):
    assert utils.reports_discharge_info(Battery.from_bytes(_discharge(1, 0, 10))) is True
    assert utils.reports_discharge_info(Battery.from_bytes(b"\x10\x37")) is False
    assert utils.reports_discharge_info(None) is True  # unknown before the first reading


def test_the_sensors_have_names():
    for path in ("strings.json", "translations/en.json"):
        sensors = json.loads((ROOT / path).read_text())["entity"]["sensor"]
        for key in ("discharge_energy_available", "discharge_energy_increase", "discharge_power_limit"):
            assert sensors[key]["name"]
