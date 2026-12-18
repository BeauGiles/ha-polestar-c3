"""The Charging binary sensor, which Home Assistant's battery icons look for."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "polestar"


def test_the_charging_binary_sensor_has_the_battery_charging_class_and_is_not_removed():
    source = (ROOT / "binary_sensor.py").read_text()
    description = source.split('key="is_charging"', 1)[1].split("PolestarBinarySensorDescription(", 1)[0]
    assert "BinarySensorDeviceClass.BATTERY_CHARGING" in description
    assert "d.battery.is_charging if d.battery else None" in description  # the same as the Charging switch
    removed = source.split("REMOVED_BINARY_SENSOR_KEYS = (", 1)[1].split(")", 1)[0]
    assert '"is_charging"' not in removed
    for path in (ROOT / "strings.json", ROOT / "translations" / "en.json"):
        assert json.loads(path.read_text())["entity"]["binary_sensor"]["is_charging"] == {"name": "Charging"}
