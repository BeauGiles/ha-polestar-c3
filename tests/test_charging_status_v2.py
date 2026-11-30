"""The detailed charging status (battery field 28) and how the Charging status sensor uses it."""

import json
from pathlib import Path

from polestar_api.models.battery import Battery, ChargingStatus, ChargingStatusV2

from .test_climate_sync import utils  # noqa: F401  (the utils.py loader fixture)

ROOT = Path(__file__).parents[1] / "custom_components" / "polestar"


def test_field_28_decodes():
    # Field 28 (varint 7), as a car sends it: tag (28 << 3) = 0xE0 0x01.
    battery = Battery.from_bytes(b"\x38\x03" + b"\xe0\x01\x07")
    assert battery.charging_status == ChargingStatus.SCHEDULED
    assert battery.charging_status_v2 == ChargingStatusV2.SCHEDULED_CHARGING_CANNOT_COMPLETE
    restored = Battery.from_bytes(battery.to_bytes())
    assert restored.charging_status_v2 == ChargingStatusV2.SCHEDULED_CHARGING_CANNOT_COMPLETE


def test_sensor_prefers_the_detailed_status(utils):
    both = Battery(charging_status=ChargingStatus.SCHEDULED,
                   charging_status_v2=ChargingStatusV2.SCHEDULED_CHARGING_CANNOT_COMPLETE)
    assert utils.charging_status(both) == "scheduled_charging_cannot_complete"
    assert utils.charging_status(Battery(charging_status_v2=ChargingStatusV2.DISCHARGING_V2L)) == "discharging_v2l"
    # A car that sends only the older field (or no status) still works.
    assert utils.charging_status(Battery(charging_status=ChargingStatus.DONE)) == "done"
    assert utils.charging_status(Battery()) is None
    assert utils.charging_status(None) is None


def test_options_keep_the_old_states_first_and_are_translated(utils):
    options = utils.CHARGING_STATUS_OPTIONS
    assert options[:8] == ["charging", "idle", "scheduled", "discharging", "error", "smart_charging", "done",
                           "smart_charging_paused"]
    assert len(options) == len(set(options)) == 16
    for path in ("strings.json", "translations/en.json"):
        states = json.loads((ROOT / path).read_text())["entity"]["sensor"]["charging_status"]["state"]
        assert set(states) == set(options), path


def test_hold_charging_only_rides_out_idle_while_plugged_in(utils):
    from polestar_api.models.battery import ChargerConnectionStatus

    plugged = Battery(charger_connection_status=ChargerConnectionStatus.CONNECTED)
    unplugged = Battery(charger_connection_status=ChargerConnectionStatus.DISCONNECTED)
    assert utils.CHARGING_BLIP_HOLD_SECONDS == 15
    assert utils.hold_charging("charging", "idle", plugged) is True
    assert utils.hold_charging("charging", "idle", None) is True  # no battery reply: still a blip
    assert utils.hold_charging("charging", "idle", unplugged) is False  # unplugging shows at once
    assert utils.hold_charging("charging", "done", plugged) is False
    assert utils.hold_charging("charging", "charging", plugged) is False
    assert utils.hold_charging("idle", "charging", plugged) is False
    assert utils.hold_charging("done", "idle", plugged) is False
