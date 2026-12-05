"""Outside air quality and pollen as attributes of the Weather condition sensor.

Kept free of Home Assistant imports so the tests can load it on its own. One sensor per pollutant and pollen type
(0.6.11b8) cluttered the device page, so they became attributes here; removed_unique_id_suffix() picks
out the old entities for removal.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def ha_unit(unit: str | None) -> str | None:
    """The reply's "µg/m³" uses the micro sign; Home Assistant's constant uses the Greek mu."""
    if not unit:
        return None
    return unit.replace("µ", "μ").replace("m3", "m³")


def air_quality_attributes(report: Any) -> dict[str, Any]:
    """Flat attributes for templates and cards, only for what the reply holds.

    ``air_quality`` (good, moderate, bad: the worst pollutant), ``air_quality_index`` (only where given),
    ``air_quality_time``, each pollutant's concentration and ``<pollutant>_level``, ``pollutant_unit``, and
    ``pollen_<type>`` (none to very_high).
    """
    if report is None:
        return {}
    attrs: dict[str, Any] = {}
    if report.worst_level_name:
        attrs["air_quality"] = report.worst_level_name
    if report.aqi is not None:
        attrs["air_quality_index"] = report.aqi
    millis = getattr(report, "timestamp_epoch_millis", None)
    if millis:
        attrs["air_quality_time"] = datetime.fromtimestamp(millis / 1000, tz=UTC).isoformat()
    units = set()
    for pollutant in report.pollutants:
        attrs[pollutant.key] = pollutant.value
        if pollutant.level_name:
            attrs[f"{pollutant.key}_level"] = pollutant.level_name
        if pollutant.unit:
            units.add(ha_unit(pollutant.unit))
    if len(units) == 1:
        attrs["pollutant_unit"] = units.pop()
    elif units:  # mixed units: name each one
        for pollutant in report.pollutants:
            if pollutant.unit:
                attrs[f"{pollutant.key}_unit"] = ha_unit(pollutant.unit)
    for pollen in report.pollen:
        attrs[f"pollen_{pollen.key}"] = pollen.level_name
    return attrs


def removed_unique_id_suffix(suffix: str) -> bool:
    """Whether a sensor unique ID suffix (after "<vin>_") was one of 0.6.11b8's air quality or pollen sensors."""
    # Every "outside_..." sensor but the outside temperature was an air quality one (including pollutants the
    # apps don't know, which were named from the reply), and every "pollen_..." one a pollen type.
    return suffix.startswith("pollen_") or (suffix.startswith("outside_") and suffix != "outside_temperature")
