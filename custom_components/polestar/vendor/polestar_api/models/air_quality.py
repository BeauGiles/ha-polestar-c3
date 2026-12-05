"""Outside air quality and pollen at the car's location (REST ``/air-quality/current-conditions/{vin}``).

Live reply (Australia, December 2026)::

    {"aqiData": {"datetime": 1796464800000, "aqi": -1, "numLevels": 3,
                 "pollutants": [{"displayName": "NO₂", "fullName": "Nitrogen dioxide", "aqi": -1,
                                 "concentration": {"value": "6", "unit": "µg/m³", "level": 1}}, ...]},
     "pollenData": {"numLevels": 6,
                    "pollenTypes": [{"displayName": "Grass", "overallLevel": 3,
                                     "plants": [{"displayName": "Graminales", "level": 3}]}]},
     "error": null}

``aqi`` is -1 where the provider gives no index. Pollutant levels run 1 good, 2 moderate, 3 bad and pollen
levels 1 none to 6 very high (the apps' PollutantModel.Level and PollenModel.Level); 0 is unknown.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

POLLUTANT_LEVELS: dict[int, str] = {1: "good", 2: "moderate", 3: "bad"}
POLLEN_LEVELS: dict[int, str] = {1: "none", 2: "very_low", 3: "low", 4: "moderate", 5: "high", 6: "very_high"}
# Botanical names the reply may use for a pollen type, mapped to the plain key.
_POLLEN_ALIASES = {"graminales": "grass", "poaceae": "grass", "artemisia": "mugwort", "ambrosia": "ragweed"}


@dataclass(frozen=True)
class Pollutant:
    key: str  # pm25, pm10, no2, o3, co, so2 ...
    display_name: str
    full_name: str | None
    value: float | None
    unit: str | None
    level: int | None  # 1 good .. 3 bad; None when not sent
    aqi: int | None  # None when the reply has -1

    @property
    def level_name(self) -> str | None:
        return POLLUTANT_LEVELS.get(self.level) if self.level is not None else None


@dataclass(frozen=True)
class Pollen:
    key: str  # grass, birch, ragweed ...
    display_name: str
    level: int | None  # 1 none .. 6 very high
    plants: tuple[tuple[str, int | None], ...] = ()

    @property
    def level_name(self) -> str | None:
        return POLLEN_LEVELS.get(self.level) if self.level is not None else None


@dataclass(frozen=True)
class AirQualityReport:
    timestamp_epoch_millis: int | None
    aqi: int | None  # None when the reply has -1 (no index where the car is)
    num_levels: int | None
    pollutants: tuple[Pollutant, ...] = ()
    pollen_num_levels: int | None = None
    pollen: tuple[Pollen, ...] = ()

    @property
    def worst_level(self) -> int | None:
        """The worst pollutant level (1 good .. 3 bad), as the apps colour the air quality card."""
        levels = [p.level for p in self.pollutants if p.level]
        return max(levels) if levels else None

    @property
    def worst_level_name(self) -> str | None:
        level = self.worst_level
        return POLLUTANT_LEVELS.get(level) if level is not None else None

    def pollutant(self, key: str) -> Pollutant | None:
        return next((p for p in self.pollutants if p.key == key), None)

    def pollen_type(self, key: str) -> Pollen | None:
        return next((p for p in self.pollen if p.key == key), None)


def slug(name: str) -> str:
    """"PM2.5" -> "pm25", "NO₂" -> "no2", "Grass" -> "grass"."""
    text = unicodedata.normalize("NFKC", name or "").casefold()
    return re.sub(r"[^a-z0-9]+", "", text)


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number


def _level(value: Any) -> int | None:
    number = _int(value)
    return number if number is not None and number > 0 else None


def _aqi(value: Any) -> int | None:
    number = _int(value)
    return number if number is not None and number >= 0 else None


def _float(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pollutant(item: dict[str, Any]) -> Pollutant | None:
    display = str(item.get("displayName") or "").strip()
    key = slug(display)
    if not key:
        return None
    conc = item.get("concentration") if isinstance(item.get("concentration"), dict) else {}
    return Pollutant(
        key=key,
        display_name=display,
        full_name=item.get("fullName") or None,
        value=_float(conc.get("value")),
        unit=conc.get("unit") or None,
        level=_level(conc.get("level", item.get("level"))),
        aqi=_aqi(item.get("aqi")),
    )


def _pollen(item: dict[str, Any]) -> Pollen | None:
    display = str(item.get("displayName") or "").strip()
    key = slug(display)
    key = _POLLEN_ALIASES.get(key, key)
    if not key:
        return None
    plants = tuple(
        (str(p.get("displayName") or ""), _level(p.get("level")))
        for p in item.get("plants") or ()
        if isinstance(p, dict)
    )
    return Pollen(key=key, display_name=display, level=_level(item.get("overallLevel", item.get("level"))), plants=plants)


def parse_air_quality(data: Any) -> AirQualityReport | None:
    """Parse the reply; None when it holds neither air quality nor pollen."""
    if not isinstance(data, dict):
        return None
    aqi_data = data.get("aqiData") if isinstance(data.get("aqiData"), dict) else {}
    pollen_data = data.get("pollenData") if isinstance(data.get("pollenData"), dict) else {}
    pollutants = tuple(p for p in (_pollutant(i) for i in aqi_data.get("pollutants") or () if isinstance(i, dict)) if p)
    pollen = tuple(p for p in (_pollen(i) for i in pollen_data.get("pollenTypes") or () if isinstance(i, dict)) if p)
    aqi = _aqi(aqi_data.get("aqi"))
    if not pollutants and not pollen and aqi is None:
        return None
    return AirQualityReport(
        timestamp_epoch_millis=_int(aqi_data.get("datetime")) or None,
        aqi=aqi,
        num_levels=_int(aqi_data.get("numLevels")),
        pollutants=pollutants,
        pollen_num_levels=_int(pollen_data.get("numLevels")),
        pollen=pollen,
    )
