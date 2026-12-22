"""The phases attribute of Charging current (battery field 32, worked out from a Polestar 2 on 22 December 2026)."""

from __future__ import annotations

import pytest

from polestar_api.codec import encode
from polestar_api.models.battery import Battery, ChargingStatus

from .test_climate_sync import utils  # noqa: F401  (the utils.py loader fixture)


def _battery(status, field_32=None):
    schema, values = {"status": (7, "int32")}, {"status": int(status)}
    if field_32 is not None:
        schema["phases"], values["phases"] = (32, "int32"), field_32
    battery = Battery.from_bytes(encode(schema, values))
    assert battery.charging_status == status
    return battery


@pytest.mark.parametrize(
    ("status", "field_32", "phases"),
    [
        (ChargingStatus.CHARGING, 1, 1),
        (ChargingStatus.CHARGING, 3, 3),
        (ChargingStatus.CHARGING, 4, None),  # away from home, likely DC
        (ChargingStatus.CHARGING, None, None),  # a car that doesn't send it
        (ChargingStatus.IDLE, 1, None),  # plugged in and idle also sends 1
        (ChargingStatus.IDLE, 4, None),  # unplugged
    ],
)
def test_phases_are_shown_only_while_charging_on_ac(utils, status, field_32, phases):  # noqa: F811
    assert utils.charging_phases(_battery(status, field_32)) == phases


def test_no_battery_reading_gives_no_phases(utils):  # noqa: F811
    assert utils.charging_phases(None) is None
