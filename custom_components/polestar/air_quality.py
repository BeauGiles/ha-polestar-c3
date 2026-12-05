"""Which outside air quality and pollen sensors a reply calls for, and their states and attributes.

Kept free of Home Assistant imports so the tests can load it on its own. The sensor platform turns these into
entities, adding one the first time a reply holds that pollutant or pollen type.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

# Pollutant key (from its display name) -> SensorDeviceClass value. Carbon monoxide only takes ppm in older
# Home Assistant versions, so it gets the device class only when the reply is in ppm (see pollutant_device_class).
POLLUTANT_DEVICE_CLASSES: dict[str, str] = {
    "pm25": "pm25",
    "pm10": "pm10",
    "no2": "nitrogen_dioxide",
    "o3": "ozone",
    "so2": "sulphur_dioxide",
    "co": "carbon_monoxide",
}
# Pollen types the apps know (PollenModel.Type; "grass" is GRAMINALES). Others still get a sensor, named from
# the reply.
KNOWN_POLLEN: tuple[str, ...] = (
    "alder", "ash", "birch", "cottonwood", "grass", "hazel", "mugwort", "oak", "olive", "pine", "ragweed",
)
POLLUTANT_LEVEL_OPTIONS: list[str] = ["good", "moderate", "bad"]
POLLEN_LEVEL_OPTIONS: list[str] = ["none", "very_low", "low", "moderate", "high", "very_high"]

AQI_KEY = "outside_air_quality_index"
LEVEL_KEY = "outside_air_quality"


def pollutant_key(key: str) -> str:
    return f"outside_{key}"


def pollen_key(key: str) -> str:
    return f"pollen_{key}"


def ha_unit(unit: str | None) -> str | None:
    """The reply's "µg/m³" uses the micro sign; Home Assistant's constant uses the Greek mu."""
    if not unit:
        return None
    return unit.replace("µ", "μ").replace("m3", "m³")


def pollutant_device_class(key: str, unit: str | None) -> str | None:
    device_class = POLLUTANT_DEVICE_CLASSES.get(key)
    if device_class == "carbon_monoxide" and unit != "ppm":
        return None
    return device_class


def entity_keys(report: Any) -> list[tuple[str, str]]:
    """(kind, source key) for every sensor the reply holds data for: "aqi", "level", "pollutant" or "pollen"."""
    if report is None:
        return []
    keys: list[tuple[str, str]] = []
    if report.aqi is not None:
        keys.append(("aqi", ""))
    if report.pollutants:
        keys.append(("level", ""))
    keys.extend(("pollutant", p.key) for p in report.pollutants)
    keys.extend(("pollen", p.key) for p in report.pollen)
    return keys


def report_time(report: Any) -> str | None:
    millis = getattr(report, "timestamp_epoch_millis", None)
    if not millis:
        return None
    return datetime.fromtimestamp(millis / 1000, tz=UTC).isoformat()


def level_attributes(report: Any) -> dict[str, Any]:
    """Attributes for the overall air quality: each pollutant's level, and when the provider measured it."""
    if report is None:
        return {}
    attrs: dict[str, Any] = {}
    when = report_time(report)
    if when:
        attrs["report_time"] = when
    for pollutant in report.pollutants:
        if pollutant.level_name:
            attrs[pollutant.key] = pollutant.level_name
    return attrs


def pollutant_attributes(report: Any, key: str) -> dict[str, Any]:
    pollutant = report.pollutant(key) if report is not None else None
    if pollutant is None:
        return {}
    attrs: dict[str, Any] = {"level": pollutant.level_name}
    if pollutant.full_name:
        attrs["full_name"] = pollutant.full_name
    if pollutant.aqi is not None:
        attrs["aqi"] = pollutant.aqi
    when = report_time(report)
    if when:
        attrs["report_time"] = when
    return attrs


def pollen_attributes(report: Any, key: str) -> dict[str, Any]:
    pollen = report.pollen_type(key) if report is not None else None
    if pollen is None:
        return {}
    attrs: dict[str, Any] = {}
    if pollen.level is not None:
        attrs["level_value"] = pollen.level
    plants = {name: _pollen_name(level) for name, level in pollen.plants if name}
    if plants:
        attrs["plants"] = plants
    return attrs


def _pollen_name(level: int | None) -> str | None:
    if level is None or not 1 <= level <= len(POLLEN_LEVEL_OPTIONS):
        return None
    return POLLEN_LEVEL_OPTIONS[level - 1]
