"""Car record fields the Volvo Cars iOS app 7.7.0 named, as the integration uses them (checked in the source)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).parents[1] / "custom_components" / "polestar"
SENSOR = (ROOT / "sensor.py").read_text()


def _class_body(name: str) -> str:
    return SENSOR.split(f"class {name}(", 1)[1].split("\nclass ", 1)[0]


def _description(key: str) -> str:
    return SENSOR.split(f'key="{key}",', 1)[1].split("PolestarSensorDescription(", 1)[0]


def test_vehicle_info_is_on_by_default_and_turned_back_on_once():
    assert "_attr_entity_registry_enabled_default = False" not in _class_body("PolestarVehicleInfoSensor")
    enable = SENSOR.split("def _enable_vehicle_info(", 1)[1].split("\ndef ", 1)[0]
    assert "RegistryEntryDisabler.INTEGRATION" in enable  # one the user turned off stays off
    assert "_enable_vehicle_info(hass, coordinator.vehicle.vin)" in SENSOR


def test_average_electric_consumption_sensors_honour_the_bug_flag():
    for key in ("avg_consumption", "avg_consumption_auto", "avg_consumption_since_charge"):
        assert "volvo_can_flag_wrong=True" in _description(key), key
    assert "volvo_can_flag_wrong=True" not in _description("avg_speed")
    assert '"avg_consumption_bug"' in SENSOR and '"volvo_reports_wrong_value"' in SENSOR


def test_software_installed_sensor_is_added_and_named():
    assert "PolestarSoftwareInstalledSensor(coordinator)" in SENSOR
    body = _class_body("PolestarSoftwareInstalledSensor")
    assert "SensorDeviceClass.TIMESTAMP" in body and '"software_installed_at"' in body
    for path in (ROOT / "strings.json", ROOT / "translations" / "en.json"):
        assert json.loads(path.read_text())["entity"]["sensor"]["software_installed"]["name"] == "Software installed"
    assert re.search(r'_attr_unique_id = f"\{self\._vehicle\.vin\}_software_installed"', body)


def test_time_to_charge_for_trip_and_to_minimum_soc_are_unknown_when_not_given():
    for key in ("time_to_target", "time_to_min_soc"):
        value = eval(re.search(r"value_fn=(lambda d: .*),", _description(key))[1])  # noqa: S307 - our own source
        assert value(SimpleNamespace(battery=SimpleNamespace(**{key: 0}))) is None
        assert value(SimpleNamespace(battery=SimpleNamespace(**{key: 42}))) == 42
        assert value(SimpleNamespace(battery=None)) is None
