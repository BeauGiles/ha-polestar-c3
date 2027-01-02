"""Utility helpers for the Polestar integration."""

from __future__ import annotations

import html
import re
import time
from dataclasses import fields, is_dataclass, replace
from datetime import UTC, datetime, time as dt_time, timedelta, tzinfo
from enum import IntEnum
from typing import Any

from homeassistant.util import dt as dt_util

from polestar_api.models.battery import ChargingStatus, ChargingStatusV2
from polestar_api.models.charge_location import ChargeLocation
from polestar_api.models.exterior import AlarmStatus, CarAlarmStatus
from polestar_api.models.common import Timestamp, Weekday
from polestar_api.models.parking_climate_timer import ParkingClimateTimer


_EXCLUDED_ENUM_NAMES = {"UNSPECIFIED", "UNDEFINED", "UNKNOWN"}


def vin_tail(vin: Any) -> str:
    """The last 6 characters of the VIN, for logs: enough to tell two cars apart, and already in the device name."""
    return str(vin or "?")[-6:]


def enum_name(value: IntEnum | None, *, allow_unspecified: bool = False) -> str | None:
    """Convert an enum value to a Home Assistant friendly option."""
    if value is None:
        return None
    name = getattr(value, "name", None)
    if not name:
        return None
    if not allow_unspecified and name in _EXCLUDED_ENUM_NAMES:
        return None
    return name.lower()


def enum_options(enum_cls: type[IntEnum], *, exclude_unspecified: bool = True) -> list[str]:
    """Return HA-friendly options for an enum class."""
    options: list[str] = []
    for member in enum_cls:
        if exclude_unspecified and member.name in {"UNSPECIFIED", "UNDEFINED", "UNKNOWN"}:
            continue
        options.append(member.name.lower())
    return options


# Charging status options: the older ChargingStatus states, then the ones only ChargingStatusV2 has.
CHARGING_STATUS_OPTIONS = enum_options(ChargingStatus) + [
    name for name in enum_options(ChargingStatusV2) if name not in enum_options(ChargingStatus)
]


def charging_status(battery: Any) -> str | None:
    """The detailed charging status (field 28) when the car sends it, else the older field 7."""
    if battery is None:
        return None
    detailed = enum_name(getattr(battery, "charging_status_v2", None))
    if detailed in CHARGING_STATUS_OPTIONS:
        return detailed
    basic = enum_name(battery.charging_status)
    return basic if basic in CHARGING_STATUS_OPTIONS else None


# The car sometimes reports "idle" for a few seconds in the middle of a charge, then "charging" again. The Charging
# status sensor holds "charging" this long before showing such a drop, so dashboards don't flicker and automations
# listening for "charging stopped" don't fire. Unplugging, "done" and every other change still show at once.
CHARGING_BLIP_HOLD_SECONDS = 15


# C3 battery field 32: the number of charging phases (``chargingPhases`` where Volvo's backend sends names). A
# Polestar 2 (22 Dec 2026) sent 1 or 3 in step with its charging power, about 1.4 or 4.3 kW at the same 6 A, over 14 AC
# sessions; 1 also while plugged in and idle, and 4 while unplugged or away from home (likely DC). Neither app's schema
# has it, so the library leaves it unmapped: read here, so diagnostics keep recording the raw value.
_BATTERY_PHASES_FIELD = 32


def charging_phases(battery: Any) -> int | None:
    """How many AC phases the car is charging on, or None when it isn't charging or doesn't say."""
    if battery is None or not getattr(battery, "is_charging", False):
        return None
    phases = (getattr(battery, "_unknown", None) or {}).get(_BATTERY_PHASES_FIELD)
    return phases if phases in (1, 3) else None


def status_changes(previous: Any, current: Any, path: str) -> list[str]:
    """Every status that differs between two readings, each as ``path: OLD -> NEW``, for the diagnostics event history.
    A part the car left out counts as unspecified."""
    if is_dataclass(previous) or is_dataclass(current):
        names = [f.name for f in fields(current if is_dataclass(current) else previous)]
        return [
            line
            for name in names
            for line in status_changes(getattr(previous, name, None), getattr(current, name, None), f"{path}.{name}")
        ]
    old, new = ("UNSPECIFIED" if v is None else str(getattr(v, "name", v)) for v in (previous, current))
    return [f"{path}: {old} -> {new}"] if old != new else []


def hold_charging(shown: Any, raw: Any, battery: Any) -> bool:
    """Whether a change from what the sensor shows to the car's latest status waits out the hold."""
    connection = getattr(getattr(battery, "charger_connection_status", None), "name", None)
    return shown == "charging" and raw == "idle" and connection != "DISCONNECTED"


def install_time_attributes(software: Any) -> dict[str, Any]:
    """How long the offered update takes to install, and when it may be scheduled, in minutes."""
    if software is None:
        return {}
    rules = getattr(software, "scheduling_rules", None)
    durations = {
        "estimated_install_minutes": getattr(software, "estimated_installation_time", None),
        "earliest_schedule_minutes_ahead": getattr(rules, "minimum_schedule_time_from_now", None),
        "latest_schedule_minutes_ahead": getattr(rules, "maximum_schedule_time_from_now", None),
        "reschedule_limit_minutes": getattr(rules, "reschedule_time_limit", None),
    }
    return {name: round(d.seconds / 60) for name, d in durations.items() if d is not None}


def time_to_minutes(value: dt_time) -> int:
    """Convert a time object to minutes after midnight."""
    return (value.hour * 60) + value.minute


def minutes_to_time(minutes: int) -> dt_time:
    """Convert minutes after midnight to a time object."""
    total = minutes % (24 * 60)
    return dt_time(hour=total // 60, minute=total % 60)


def local_utc_offset_minutes() -> int:
    """Return the current Home Assistant timezone offset in minutes."""
    now = dt_util.now()
    offset = now.utcoffset()
    if offset is None:
        return 0
    return int(offset.total_seconds() // 60)


def timestamp_to_iso(value: Timestamp | None) -> str | None:
    """Convert a protobuf timestamp to an ISO timestamp string."""
    if value is None:
        return None
    dt_value = datetime.fromtimestamp(value.seconds + (value.nanos / 1_000_000_000), tz=dt_util.UTC)
    return dt_value.isoformat()


def serialize_weekdays(days: tuple[Weekday, ...]) -> list[str]:
    """Serialize weekdays as lowercase names."""
    return [day.name.lower() for day in days]


def serialize_parking_climate_timer(timer: ParkingClimateTimer) -> dict[str, Any]:
    """Serialize a parking climate timer for entity attributes."""
    return {
        "timer_id": timer.timer_id,
        "index": timer.index,
        "ready_at": f"{timer.ready_at_hour:02d}:{timer.ready_at_minute:02d}",
        "activated": timer.activated,
        "repeat": timer.repeat,
        "weekdays": serialize_weekdays(timer.weekdays),
        "sync_status": timer.sync_status,
    }


def serialize_charge_location(location: ChargeLocation) -> dict[str, Any]:
    """Serialize a charge location for entity attributes."""
    return {
        "location_id": location.location_id,
        "alias": location.location_alias,
        "latitude": location.latitude,
        "longitude": location.longitude,
        "amp_limit": location.amp_limit,
        "minimum_soc": location.minimum_soc,
        "optimised_charging_enabled": location.is_optimised_charging_enabled,
        "bidirectional_charging_enabled": location.is_bidirectional_charging_enabled,
        "optimised_charging_type": enum_name(location.available_optimised_charging),
        "location_type": enum_name(location.location_type),
        "charge_timers": [
            {
                "id": timer.id,
                "activated": timer.activated,
                "start": f"{timer.start_hour:02d}:{timer.start_minute:02d}",
                "stop": f"{timer.stop_hour:02d}:{timer.stop_minute:02d}",
                "weekdays": serialize_weekdays(timer.active_days),
            }
            for timer in location.charge_timers
        ],
        "departure_times": [
            {
                "id": departure.id,
                "activated": departure.activated,
                "time": f"{departure.hour:02d}:{departure.minute:02d}",
                "weekdays": serialize_weekdays(departure.active_days),
            }
            for departure in location.departure_times
        ],
    }


def state_icon(is_on: bool | None, icon_on: str | None, icon_off: str | None, default: str | None) -> str | None:
    """Icon that follows a binary state; an unknown state shows the "off" icon."""
    if icon_on is None and icon_off is None:
        return default
    return icon_on if is_on else icon_off


def climate_end_time(climate) -> float | None:
    """When the running climate ends (seconds since the epoch), or ``None`` if it is not running."""
    if climate is None or not climate.is_active or not climate.ending_at:
        return None
    return float(climate.ending_at)


def climate_minutes_remaining(climate, now: float) -> int | None:
    """Minutes left of a running climate, counted from its end time when the car reports one.

    The car's own "runtime left" stays at the full duration while the climate runs.
    """
    if climate is None:
        return None
    end = climate_end_time(climate)
    if end is not None:
        return max(0, -int((now - end) // 60))
    return climate.time_remaining


def is_polestar_4(model_name: str | None, vin: str) -> bool:
    """Return True for a Polestar 4.

    Falls back to the VIN prefix because the model name is missing when vehicle
    discovery is rejected and the integration only knows the configured VIN.
    """
    if model_name:
        return model_name.casefold().replace("polestar", "").strip() == "4"
    return vin.upper().startswith("YSM4")


def steering_wheel_is_on_off(heat_levels: int | None, model_name: str | None, vin: str) -> bool:
    """Return True when the steering wheel heating has one level (on/off).

    Uses the number of heat levels the car reports in its car information. When the
    car did not report it (car information unavailable), falls back to guessing a
    Polestar 4 from the model name or VIN.
    """
    if heat_levels:
        return heat_levels == 1
    return is_polestar_4(model_name, vin)


def normalise_steering_wheel_option(option: str) -> str:
    """On a car with one steering wheel heat level, any heated level runs as level3."""
    return "level3" if option in ("level1", "level2") else option


def climate_timer_label(slot: int, max_timers: int | None, prefix: str) -> str:
    """Name of a climate timer slot, without a number when the car has only one timer."""
    return prefix if max_timers == 1 else f"{prefix} {slot + 1}"


_DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def climate_timer_days(weekdays: Any) -> str:
    """Days the way the app lists them: "Every day", "Mon–Fri", "Sat–Sun", "Mon, Wed, Fri"."""
    days = sorted({int(getattr(day, "value", day)) for day in weekdays or ()} & set(range(1, 8)))
    if len(days) == 7:
        return "Every day"
    runs: list[list[int]] = []
    for day in days:
        if runs and runs[-1][-1] == day - 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    parts: list[str] = []
    for run in runs:
        if len(run) >= 3 or run == [6, 7]:
            parts.append(f"{_DAY_NAMES[run[0] - 1]}–{_DAY_NAMES[run[-1] - 1]}")
        else:
            parts.extend(_DAY_NAMES[day - 1] for day in run)
    return ", ".join(parts)


def climate_timer_name(
    timer: ParkingClimateTimer | None,
    slot: int,
    max_timers: int | None,
    prefix: str = "Climate",
    empty: str = "Climate timer",
) -> str:
    """Name a slot after its timer ("Climate 07:00 Mon–Fri", "Climate 16:00 Sun (once)"), or "Climate timer 3 (empty)"."""
    if timer is None:
        return f"{climate_timer_label(slot, max_timers, empty)} (empty)"
    name = f"{prefix} {timer.ready_at_hour:02d}:{timer.ready_at_minute:02d}"
    if days := climate_timer_days(timer.weekdays):
        name += f" {days}"
    return name if timer.repeat else f"{name} (once)"


_CLIMATE_ACTIONS = {
    "heating": "heating",
    "cooling": "cooling",
    "cooling_fast": "cooling",
    "ventilation_only": "ventilating",
    "not_required": "ventilating",
}

# The Climate running status, request type and action sensors' states.
CLIMATE_RUNNING_STATUS_OPTIONS = ("undefined", "idle", "start_attempt", "active")
CLIMATE_REQUEST_TYPE_OPTIONS = ("undefined", "now_from_hmi", "now_from_remote", "timer", "keep_climate")
CLIMATE_ACTION_OPTIONS = ("off", "heating", "cooling", "ventilating")


def _climate_running(climate: Any) -> bool:
    return bool(climate is not None and getattr(climate, "is_active", False))


def climate_running_status(climate: Any) -> str | None:
    """``active``, ``start_attempt``, ``idle`` (off) or ``undefined`` (the car didn't say)."""
    if climate is None:
        return None
    if _climate_running(climate):
        return "active"
    name = enum_name(getattr(climate, "running_status", None))
    if name in ("start_attempt", "start_after_delay"):
        return "start_attempt"
    return "idle" if name else "undefined"


def climate_request_type(climate: Any) -> str | None:
    """What started the running climate (car, app, timer, keep climate); ``undefined`` while it is off."""
    if climate is None:
        return None
    if climate_running_status(climate) not in ("active", "start_attempt"):
        return "undefined"
    name = enum_name(getattr(climate, "request_type", None))
    return name if name in CLIMATE_REQUEST_TYPE_OPTIONS else "undefined"


def climate_action(climate: Any) -> str | None:
    """Heating, cooling or ventilating while the climate runs; ``None`` while it is off or the car didn't say."""
    if not _climate_running(climate):
        return None
    name = enum_name(getattr(climate, "heat_or_cool_action", None))
    return _CLIMATE_ACTIONS.get(name) if name else None


def climate_action_state(climate: Any) -> str | None:
    """The Climate action sensor: ``off``, or what the running climate is doing."""
    if climate is None:
        return None
    if not _climate_running(climate):
        return "off"
    return climate_action(climate)


def _iso(seconds: Any) -> str | None:
    return datetime.fromtimestamp(seconds, tz=dt_util.UTC).isoformat() if isinstance(seconds, (int, float)) and seconds > 0 else None


def climate_attributes(climate: Any) -> dict[str, Any]:
    """Attributes for the Climate switch.

    ``start_reason``, ``action``, ``started_at`` and ``ends_at`` describe the running climate, so they are left
    out while it is off. ``errors`` and ``warnings`` stay while the car reports them: they say why it stopped.
    """
    if climate is None:
        return {}
    attrs: dict[str, Any] = {"runtime_left_minutes": getattr(climate, "time_remaining", None)}
    reason = climate_request_type(climate)
    if reason and reason != "undefined":
        attrs["start_reason"] = reason
    action = climate_action(climate)
    if action:
        attrs["action"] = action
    target = getattr(climate, "target_temperature_celsius", None)
    if target is not None:
        attrs["target_temperature"] = target
    current = getattr(climate, "current_temperature_celsius", None)
    if current is not None:
        attrs["current_temperature"] = current
    if _climate_running(climate) and (started := _iso(getattr(climate, "started_at", None))):
        attrs["started_at"] = started
    end = climate_end_time(climate)
    if end is not None:
        attrs["ends_at"] = _iso(end)
    for name in ("errors", "warnings"):
        values = list(getattr(climate, name, None) or ())
        if values:
            attrs[name] = values
    return attrs


def precleaning_attributes(precleaning: Any) -> dict[str, Any]:
    """Attributes for the Air Purification switch: what the separate pre-cleaning sensors used to show."""
    if precleaning is None:
        return {}
    attrs: dict[str, Any] = {
        "runtime_left_minutes": getattr(precleaning, "runtime_left_minutes", None),
        "start_reason": enum_name(getattr(precleaning, "start_reason", None)),
    }
    error = enum_name(getattr(precleaning, "error", None))
    if error:
        attrs["error"] = error
    return attrs


def _stamp(value: Any) -> str | None:
    seconds = getattr(value, "seconds", 0) if value is not None else 0
    return datetime.fromtimestamp(seconds, tz=dt_util.UTC).isoformat() if seconds else None


def air_purification_attributes(precleaning: Any) -> dict[str, Any]:
    """Attributes for Air purification last cycle: when it started, when the air was measured and what it read.

    ``air_quality_index`` is the car's own index (field 9); the Air quality sensor shows PM2.5 (field 10).
    """
    if precleaning is None:
        return {}
    attrs: dict[str, Any] = {}
    for name, key in (("started_at", "started_at"), ("measured_at", "measurement_date")):
        stamp = _stamp(getattr(precleaning, key, None))
        if stamp:
            attrs[name] = stamp
    if getattr(precleaning, "measured_air_quality_index", 0):
        attrs["air_quality_index"] = precleaning.measured_air_quality_index
    if getattr(precleaning, "measured_particulate_matter_2_5", 0):
        attrs["pm2_5"] = precleaning.measured_particulate_matter_2_5
    if getattr(precleaning, "last_cycle_completed", None) is not None:
        attrs["last_cycle_valid"] = bool(getattr(precleaning, "last_cycle_valid", False))
    return attrs


def battery_preconditioning_attributes(battery: Any) -> dict[str, Any]:
    """When manual battery preconditioning started and ends, and why it can't be started."""
    info = getattr(battery, "manual_preconditioning", None)
    if info is None:
        return {}
    attrs: dict[str, Any] = {}
    for name in ("started_at", "ending_at"):
        stamp = _stamp(getattr(info, name, None))
        if stamp:
            attrs[name] = stamp
    reason = enum_name(getattr(info, "unavailable_reason", None))
    if reason:
        attrs["unavailable_reason"] = reason
    return attrs


def updated_at_attributes(millis: Any, source: Any = "") -> dict[str, Any]:
    """{"updated_at": ISO time, "changed_by": "RCS"} for a chronos setting, leaving out what isn't sent.

    ``changed_by`` is the backend's source of the last change: ``RCS`` (sent remotely: the app or Home Assistant) or ``car``.
    """
    attrs: dict[str, Any] = {}
    if isinstance(millis, int) and millis > 0:
        attrs["updated_at"] = datetime.fromtimestamp(millis / 1000, tz=dt_util.UTC).isoformat()
    if isinstance(source, str) and source:
        attrs["changed_by"] = source
    return attrs


def sync_attributes(metadata: Any) -> dict[str, Any]:
    """Whether a schedule change has reached the car, from chronos metadata.

    ``sync_status`` is ``synced`` once the car has the change; ``syncing``, ``retrying`` or ``retrying_car_offline``
    while it's still on its way, and ``error`` if the car refused it. A pending change otherwise looks applied.
    """
    if metadata is None:
        return {}
    attrs = updated_at_attributes(getattr(metadata, "updated_at", 0), getattr(metadata, "source", ""))
    sync = getattr(metadata, "sync_status", None)
    status = getattr(sync, "status", None)
    if status is not None and int(status):
        attrs["sync_status"] = status.name.lower()
    message = getattr(sync, "message", "") if sync is not None else ""
    if message:
        attrs["sync_message"] = message
    return attrs


# WeatherProtos.WeatherCondition in the Volvo app (the app's names).
WEATHER_CONDITIONS = {1: "Cloudy", 2: "Partly cloudy", 3: "Sunny", 4: "Rainy", 5: "Snowy"}
# The same codes as enum sensor states (0 not sent, 6 unknown: no state).
WEATHER_CONDITION_OPTIONS = {1: "cloudy", 2: "partly_cloudy", 3: "sunny", 4: "rainy", 5: "snowy"}


def weather_condition(weather: Any) -> str | None:
    """The weather service's condition at the car (cloudy, partly cloudy, sunny, rainy, snowy), or None."""
    code = getattr(weather, "condition_code", 0) if weather else 0
    if isinstance(code, bool) or not isinstance(code, int):
        return None
    return WEATHER_CONDITION_OPTIONS.get(code)


def weather_attributes(weather: Any) -> dict[str, Any]:
    """When the weather service says the outside temperature was taken (a lookup at the car's location), and its condition."""
    millis = getattr(weather, "timestamp_epoch_millis", 0) if weather else 0
    attrs: dict[str, Any] = {}
    if millis:
        attrs["report_time"] = datetime.fromtimestamp(millis / 1000, tz=dt_util.UTC).isoformat()
        attrs["source"] = "weather service"
    code = getattr(weather, "condition_code", 0) if weather else 0
    if isinstance(code, int) and not isinstance(code, bool) and code > 0:
        attrs["condition_code"] = code
        attrs["condition"] = WEATHER_CONDITIONS.get(code)
    return attrs


def charge_timer_active(charge_timer: Any) -> bool | None:
    """Whether the charge timer is on. A car with no timer set sends none: that is off, not unknown.

    None (unknown) only when the car has not answered at all, so the switch never shows both
    on and off buttons because of an unset timer.
    """
    if charge_timer is None:
        return None
    timer = getattr(charge_timer, "timer", None)
    if timer is None:
        return False
    return bool(getattr(timer, "activated", False))


def entry_title(model_name: str | None, model_year: int | None, vin: str) -> str:
    """Config entry title: "Polestar 2 2026" (VIN when the year is unknown)."""
    model = model_name or "Polestar"
    return f"{model} {model_year}" if model_year else f"{model} {vin}"


def flatten_attributes(data: Any, prefix: str = "") -> dict[str, Any]:
    """Turn nested data into flat snake_case attributes so Home Assistant lists them one per row.

    Empty values are left out and lists of simple values become one comma-separated string.
    """
    import re

    out: dict[str, Any] = {}
    if not isinstance(data, dict):
        return out
    for key, value in data.items():
        name = re.sub(r"[^0-9a-z]+", "_", re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", f"{prefix}{key}").lower()).strip("_")
        if value is None or value == "" or value == [] or value == {}:
            continue
        if isinstance(value, (bytes, bytearray)):
            # Packed lists (such as light warnings) arrive as raw bytes, which Home Assistant cannot store as JSON.
            out[name] = ", ".join(str(b) for b in value)
        elif isinstance(value, dict):
            out.update(flatten_attributes(value, f"{name}_"))
        elif isinstance(value, (list, tuple)):
            out[name] = ", ".join(str(item) for item in value)
        else:
            out[name] = value
    return out


def driving(usage_mode: Any) -> bool | None:
    """True only while the car reports Driving (not merely recently used); None when it says nothing."""
    name = enum_name(usage_mode)
    if name is None:
        return None
    return name == "driving"


def in_use(availability: Any) -> bool | None:
    """Is the car being used right now (so a remote command cannot reach it)?

    True when the car reports Driving, or reports "unavailable because the car is in use": the Polestar app
    shows "In use" from that reason. None when there is no availability reading.
    """
    if availability is None:
        return None
    if driving(getattr(availability, "usage_mode", None)) is True:
        return True
    if _reason_key(availability) == "CAR_IN_USE" and not getattr(availability, "is_available", True):
        return True
    return driving(getattr(availability, "usage_mode", None))


# Usage modes in which someone is using the car: the availability loop then checks every minute. Not INACTIVE: a
# Polestar 2 and an XC40 report it while charging and for about 10 minutes after parking (28-29 Nov 2026 dumps).
_AWAKE_MODES = frozenset({"convenience", "active", "driving", "engine_on", "engine_off"})


def car_awake(availability: Any) -> bool:
    """Is someone using the car (unlocked and in use, climate from the car, driving)? False when unknown."""
    if availability is None:
        return False
    return enum_name(getattr(availability, "usage_mode", None)) in _AWAKE_MODES


def unreachable(availability: Any) -> bool:
    """The car says it cannot be reached (power saving, no internet, service mode), not just that it is in use."""
    if availability is None or enum_name(getattr(availability, "availability_status", None)) != "unavailable":
        return False
    return _reason_key(availability) != "CAR_IN_USE"


# A read counts as made at the start of the poll it belongs to, and a read made between polls (a command's
# follow-up read, the Refresh button, a pushed stream update) as made at the poll before it. So a slow tier stays
# on the poll grid: with 10 minute polls an hourly attr is read every 6th poll, not every 7th. Comparing the real
# read time instead let every attr slip one poll each time (6 December: hourly reads came every 70 minutes, 30
# minute reads every 40). Home Assistant can start a poll up to a second short of the interval, hence the slack.
POLL_GRID_SLACK_SECONDS = 5.0


class PollGrid:
    """The start times of recent scheduled polls. Pure Python, no clock of its own."""

    def __init__(self, keep: int = 64) -> None:
        self._starts: list[float] = []
        self._keep = keep

    def poll_started(self, at: float) -> None:
        if not self._starts or at > self._starts[-1]:
            self._starts.append(at)
            del self._starts[: -self._keep]

    def snap(self, at: float) -> float:
        """The start of the latest poll at or before ``at``; ``at`` itself when there is none."""
        for start in reversed(self._starts):
            if start <= at:
                return start
        return at

    def fresh(self, read_at: float, ttl: float, now: float) -> bool:
        """An attr read at ``read_at`` isn't due yet at ``now``."""
        return now - self.snap(read_at) < ttl - POLL_GRID_SLACK_SECONDS


# "Too many requests" (gRPC RESOURCE_EXHAUSTED): pause polling for this long, doubling each time it happens again.
RATE_LIMIT_START_SECONDS = 300.0
RATE_LIMIT_MAX_SECONDS = 3600.0


class RateLimit:
    """Tracks a "too many requests" pause. Clock injectable for tests."""

    def __init__(self, clock: Any = None) -> None:
        self._clock = clock or time.monotonic
        self.until = 0.0
        self._next = RATE_LIMIT_START_SECONDS
        self.hits = 0

    def hit(self) -> float:
        """The backend said slow down. Returns the pause in seconds."""
        now = self._clock()
        if now < self.until:
            return self.until - now  # the same burst of replies does not double it again
        pause = self._next
        self.until = now + pause
        self._next = min(self._next * 2, RATE_LIMIT_MAX_SECONDS)
        self.hits += 1
        return pause

    def remaining(self) -> float:
        return max(0.0, self.until - self._clock())

    def success(self) -> None:
        if self._clock() >= self.until:
            self._next = RATE_LIMIT_START_SECONDS


def level_problem(warning: Any) -> bool | None:
    """A fluid-level warning as a problem flag: off for "no warning", on for too low / critically low."""
    name = enum_name(warning)
    if name is None:
        return None
    return name != "no_warning"


_LIGHT_LABELS = {
    "turn_indication": "turn indicator",
    "position_light": "position light",
    "high_beam": "high beam",
    "low_beam": "low beam",
    "daytime_running_light": "daytime running light",
    "fog_light": "fog light",
    "brake_light": "brake light",
    "registration_plate_light": "registration plate light",
    "side_mark_lights": "side marker lights",
}
# The newer ``light_warnings`` list names its lights differently: turn_indicator_front_left, side_marker_light_left.
_NESTED_LIGHT_LABELS = {
    "turn_indicator": "turn indicator",
    "position_light": "position light",
    "high_beam": "high beam",
    "low_beam": "low beam",
    "daytime_running_light": "daytime running light",
    "fog_light": "fog light",
    "brake_light": "brake light",
    "registration_plate_light": "registration plate light",
    "side_marker_light": "side marker light",
    "reverse_light": "reverse light",
    "concealable_headlamp": "concealable headlamp",
    "cornering_light": "cornering light",
}


def light_attributes(health: Any) -> dict[str, str]:
    """Status of every light the car reports: ``ok``, ``failure`` or ``unknown`` (one attribute per light)."""
    out: dict[str, str] = {}
    schema = getattr(health, "_schema", None) or {}
    for field in schema.values():
        if not field.endswith("_warning"):
            continue
        base = field[: -len("_warning")]
        label = next((label for prefix, label in _LIGHT_LABELS.items() if base.startswith(prefix)), None)
        if label is None:
            continue
        position = base[len(next(p for p in _LIGHT_LABELS if base.startswith(p))) :].strip("_").replace("_", " ")
        name = f"{position} {label}".strip().replace(" ", "_")
        value = getattr(health, field, None)
        state = enum_name(value)
        out[name] = "ok" if state == "no_warning" else "unknown" if state is None else state
    nested = getattr(health, "light_warnings", None)
    for field in (getattr(nested, "_schema", None) or {}).values():
        prefix = next((p for p in _NESTED_LIGHT_LABELS if field.startswith(p)), None)
        position = field[len(prefix) :].strip("_").replace("_", " ") if prefix else ""
        if prefix is None or position == "any":
            continue  # "any" is a summary of left and right; any_light_failure counts it
        name = f"{position} {_NESTED_LIGHT_LABELS[prefix]}".strip().replace(" ", "_")
        state = enum_name(getattr(nested, field, None))
        if state is None and name not in out:
            continue  # the car doesn't report this light: don't list it as unknown
        value = "ok" if state == "no_warning" else "unknown" if state is None else state
        # A failure from either list wins; the other list only fills in lights the first one doesn't report.
        if out.get(name) in (None, "unknown") or value == "failure":
            out[name] = value
    return out


def poll_is_active(data: Any, *, charging_counts: bool = True) -> bool:
    """Is something happening that deserves the faster poll: charging, driving, or the climate running?

    ``charging_counts=False`` when a working battery stream already pushes the charge level, so charging alone
    doesn't need the faster poll.
    """
    battery = getattr(data, "battery", None)
    if charging_counts and battery is not None and getattr(battery, "is_charging", False):
        return True
    climate = getattr(data, "climate", None)
    if climate is not None and getattr(climate, "is_active", False):
        return True
    availability = getattr(data, "availability", None)
    return in_use(availability) is True


def alarm_triggered(exterior: Any) -> bool | None:
    """True when the car's alarm is triggered.

    Current cars send one alarm state for the whole car (exterior field 15: IDLE or TRIGGERED; a Polestar 2 sends
    IDLE). Older replies carried a state per door, hood and tailgate, which still counts. A car that has reported its
    exterior but says nothing about an alarm counts as not triggered (shown as OK). None only before any exterior data.
    """
    if exterior is None:
        return None
    parts = []
    if exterior.doors is not None:
        parts.extend((exterior.doors.front_left, exterior.doors.front_right, exterior.doors.rear_left, exterior.doors.rear_right))
    if exterior.hood is not None:
        parts.append(exterior.hood.status)
    if exterior.tailgate is not None:
        parts.append(exterior.tailgate.status)
    states = [p.alarm_status for p in parts if p is not None and p.alarm_status != AlarmStatus.UNSPECIFIED]
    # The car's own alarm (exterior field 15), which current cars send instead of a state per closure.
    if getattr(exterior, "alarm", None) == CarAlarmStatus.TRIGGERED:
        return True
    return any(state == AlarmStatus.TRIGGERED for state in states)


# The car's reasons for being unavailable, in plain words.
_REASON_TEXT = {
    "NO_INTERNET": "the car has no mobile internet (weak signal?)",
    "POWER_SAVING_MODE": "the car is in power saving mode",
    "CAR_IN_USE": "the car is in use",
    "OTA_INSTALLATION_IN_PROGRESS": "a software update is installing",
    "STOLEN_VEHICLE_TRACKING_IN_PROGRESS": "stolen vehicle tracking is active",
    "SERVICE_MODE_ACTIVE": "the car is in service mode",
}
# Reasons for which a command cannot reach the car (it is being driven, has no internet, is updating, is in
# service or tracking a theft). Power saving is left out: the car wakes for a command.
_COMMAND_BLOCKING_REASONS = frozenset(
    {"CAR_IN_USE", "NO_INTERNET", "OTA_INSTALLATION_IN_PROGRESS", "STOLEN_VEHICLE_TRACKING_IN_PROGRESS", "SERVICE_MODE_ACTIVE"}
)


def _reason_key(availability: Any) -> str:
    name = getattr(getattr(availability, "unavailable_reason", None), "name", "") or ""
    return "" if name == "UNSPECIFIED" else name


def last_seen(data: Any) -> datetime | None:
    """The newest car-side time in the data Polestar sent (the car's own time, not our poll time)."""
    seconds = []
    for part, attr in (
        ("battery", "timestamp"), ("odometer", "timestamp"), ("availability", "timestamp"),
        ("health", "timestamp"), ("precleaning", "timestamp"), ("connectivity", "updated_timestamp"),
    ):
        stamp = getattr(getattr(data, part, None), attr, None)
        value = getattr(stamp, "seconds", 0)
        if isinstance(value, int) and value > 0:
            seconds.append(value)
    return datetime.fromtimestamp(max(seconds), UTC) if seconds else None


_SHORT_REASON = {
    "NO_INTERNET": "no internet",
    "POWER_SAVING_MODE": "power saving",
    "OTA_INSTALLATION_IN_PROGRESS": "updating",
    "STOLEN_VEHICLE_TRACKING_IN_PROGRESS": "tracking",
    "SERVICE_MODE_ACTIVE": "service mode",
}


def connection_text(data: Any) -> str:
    """Short state of the Connection sensor: "Online", "In use", "Offline: no internet" or "Unknown".

    "In use" matches the Polestar app: Polestar reports the car unavailable because it is being used.

    Short and free of clock times so the history stays quiet; the explanation and the time are attributes
    (``connection_attributes``) and the Last seen sensor.
    """
    availability = getattr(data, "availability", None)
    if availability is None:
        return "Unknown"
    if availability.is_available:
        return "Online"
    if _reason_key(availability) == "CAR_IN_USE":
        return "In use"
    return f"Offline: {_SHORT_REASON.get(_reason_key(availability), 'no connection')}"


def command_blocker(data: Any, local_time: Any) -> str | None:
    """Why a command should not be sent right now, or None when it can go."""
    availability = getattr(data, "availability", None)
    if availability is None or availability.is_available:
        return None
    key = _reason_key(availability)
    if key not in _COMMAND_BLOCKING_REASONS:
        return None
    if key == "CAR_IN_USE":
        return "The car is in use, so it can't take commands. Nothing was sent. Try again once it's parked."
    seen = last_seen(data)
    when = f" since {local_time(seen)}" if seen is not None else ""
    return f"The car has been offline{when} ({_REASON_TEXT[key]}). Nothing was sent. Try again when it is available."


def connection_attributes(data: Any) -> dict[str, Any]:
    """The longer explanation, and when the car was last heard from while offline (kept out of the state)."""
    availability = getattr(data, "availability", None)
    if availability is None:
        return {"detail": "Polestar does not say whether the car is online."}
    if availability.is_available:
        return {"detail": "The car can receive commands."}
    why = _REASON_TEXT.get(_reason_key(availability), "no connection to the car")
    attrs: dict[str, Any] = {"detail": f"{why[0].upper()}{why[1:]}. Commands may not reach the car until it is online again."}
    seen = last_seen(data)
    if seen is not None:
        attrs["offline_since"] = seen.isoformat()
    return attrs


def service_attributes(warning: Any) -> dict[str, str]:
    """How urgent a service warning is and what triggers it (empty while there is no warning).

    ``service_urgency``: ``almost_due``, ``due`` or ``overdue``; ``service_reason``: ``regular``, ``engine_hours`` or
    ``distance``. Built from the warning's name (for example ``DISTANCE_DRIVEN_ALMOST_TIME``).
    """
    name = getattr(warning, "name", None) or str(warning or "")
    name = name.upper()
    if not name or name in ("UNSPECIFIED", "NO_WARNING", "UNKNOWN_WARNING") or name.endswith("_NO_WARNING"):
        return {}
    if "ALMOST" in name:
        urgency = "almost_due"
    elif "OVERDUE" in name:
        urgency = "overdue"
    elif name.endswith("_TIME"):
        urgency = "due"
    else:
        return {}
    if "ENGINE_HOURS" in name:
        reason = "engine_hours"
    elif "DISTANCE" in name:
        reason = "distance"
    elif "REGULAR" in name:
        reason = "regular"
    else:
        return {"service_urgency": urgency}
    return {"service_urgency": urgency, "service_reason": reason}


_TYRE_WHEELS = ("front_left", "front_right", "rear_left", "rear_right")


def tyre_attributes(health: Any) -> dict[str, Any]:
    """Per-wheel warning grade (``ok``, ``very_low``, ``low``, ``high``) for cars that report tyre pressures."""
    if health is None or not any(getattr(health, f"{w}_tyre_pressure_kpa", 0) for w in _TYRE_WHEELS):
        return {}
    out: dict[str, Any] = {}
    for wheel in _TYRE_WHEELS:
        name = getattr(getattr(health, f"{wheel}_tyre_pressure_warning", None), "name", "UNSPECIFIED")
        grade = {"NO_WARNING": "ok", "VERY_LOW_PRESSURE": "very_low", "LOW_PRESSURE": "low", "HIGH_PRESSURE": "high"}.get(name)
        if grade is not None:
            out[f"{wheel}_warning"] = grade
    return out


def unavailable_reason_state(availability: Any) -> str | None:
    """Unavailable reason sensor: the reason, or "none" while the car is available."""
    if availability is None:
        return None
    if availability.is_available:
        return "none"
    return enum_name(availability.unavailable_reason)


def low_voltage_battery_level(health: Any) -> float | None:
    """The 12V battery charge in percent (health field 49), or None when the car doesn't send a usable one."""
    level = getattr(health, "low_voltage_battery_level", None)
    if not isinstance(level, float) or not 0 <= level <= 100:
        return None
    return round(level, 1)


def reports_low_voltage_battery_level(health: Any) -> bool:
    """Whether the car sends a 12V battery charge. Unknown until a health reading."""
    return health is None or low_voltage_battery_level(health) is not None


def reports_cold_battery(battery: Any) -> bool:
    """Whether the car fills in battery field 30 (Cold battery).

    The car information has no capability flag for it, and a car that supports
    it reports Normal rather than Unspecified, so Unspecified means the car does
    not send it (the Polestar 2 on 27 November 2026). Unknown until a reading.
    """
    if battery is None:
        return True
    return int(getattr(battery, "cold_battery_status", 0)) != 0


def reports_discharge_info(battery: Any) -> bool:
    """Whether the car sends battery field 27 (discharge info: energy available, its increase once warm, power limit).

    No capability flag says so, and neither car tested here sends it (a Polestar 2 and an XC40, December 2026).
    Unknown until a reading.
    """
    if battery is None:
        return True
    return getattr(battery, "discharge_info", None) is not None


def service_plan_attributes(plan: dict[str, Any] | None) -> dict[str, Any]:
    """Flat attributes for the Service plan sensor: status, the plan's last day, and each product's dates and limit.

    Product names become prefixes (``car_wash_end``, ``scheduled_maintenance_mileage_limit``).
    """
    import re

    if not plan:
        return {}
    out: dict[str, Any] = {}
    for key in ("status", "product_status"):
        if plan.get(key):
            out[key] = str(plan[key]).lower()
    ends = [p["end"] for p in plan.get("products") or [] if p.get("end")]
    if ends:
        out["ends"] = max(ends)
    unit = plan.get("mileage_unit")
    for product in plan.get("products") or []:
        name = re.sub(r"[^0-9a-z]+", "_", str(product.get("name") or "").lower()).strip("_")
        if not name:
            continue
        if product.get("start"):
            out[f"{name}_start"] = product["start"]
        if product.get("end"):
            out[f"{name}_end"] = product["end"]
        if product.get("mileage") is not None:
            out[f"{name}_mileage_limit"] = f"{product['mileage']} {unit}" if unit else product["mileage"]
    others = [n for n in plan.get("other_plans") or [] if n]
    if others:
        out["other_plans"] = ", ".join(others)
    return out


# Names some Lovelace car cards look for, pointing at the clear-background pictures.
CAR_IMAGE_ALIASES = {
    "exterior_side_left": "exterior_side_transparent",  # the side picture shows the car's left side
    "exterior_back": "exterior_rear_transparent",
}
# The entity picture: the first of these the car has.
CAR_IMAGE_PICTURE_PREFERENCE = ("exterior_side_transparent", "exterior_side", "exterior_front_three_quarters")


def car_image_attributes(images: dict[str, str] | None) -> dict[str, str]:
    """Each picture as an attribute, plus the card aliases for the ones the car has."""
    if not images:
        return {}
    out = dict(images)
    for alias, name in CAR_IMAGE_ALIASES.items():
        if name in images and alias not in out:
            out[alias] = images[name]
    return out


def car_image_picture(images: dict[str, str] | None) -> str | None:
    """The picture shown for the Car images sensor."""
    for name in CAR_IMAGE_PICTURE_PREFERENCE:
        if images and images.get(name):
            return images[name]
    return next(iter(images.values()), None) if images else None


def release_notes(text: str | None) -> str | None:
    """The app's release notes as plain Markdown.

    The backend sends them in its own markup: ``<textblock>`` paragraphs, ``<linefeed/>`` line breaks and
    sometimes ``<bullet>`` items. Anything else is dropped as a tag; the words are kept.
    """
    if not text:
        return None
    out = re.sub(r"<linefeed\s*/>", "\n", text)
    out = re.sub(r"<bullet[^>]*>", "\n- ", out)
    out = re.sub(r"</textblock>", "\n\n", out)
    out = re.sub(r"<[^>]+>", "", out)
    out = html.unescape(out)
    lines = [line.strip() for line in out.splitlines()]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out or None


def next_climate_timer(
    timers: list[ParkingClimateTimer], now: datetime, tz: tzinfo, finished: frozenset[str] = frozenset()
) -> tuple[datetime, ParkingClimateTimer] | None:
    """The switched-on timer that next has the car ready, and when (a timer without days runs every day).

    ``finished`` are one-off timers that have run but still say they are on (see one_off_timers.py).
    """
    best: tuple[datetime, ParkingClimateTimer] | None = None
    start = now.astimezone(tz)
    for timer in timers:
        if not timer.activated or timer.timer_id in finished:
            continue
        days = {int(day) - 1 for day in timer.weekdays if int(day) > 0}
        at = dt_time(hour=timer.ready_at_hour, minute=timer.ready_at_minute, tzinfo=tz)
        for offset in range(8):
            day = start.date() + timedelta(days=offset)
            when = datetime.combine(day, at)
            if (days and day.weekday() not in days) or when < start:
                continue
            if best is None or when < best[0]:
                best = (when, timer)
            break
    return best


def parse_weekdays(names: list[str]) -> tuple[Weekday, ...]:
    """Weekdays from names (``monday``, ``mon``, ``MO``), for the set_climate_timer action."""
    codes = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
    days: set[int] = set()
    for name in names:
        key = str(name).strip().upper()[:2]
        if key not in codes:
            raise ValueError(f"Unknown day: {name}")
        days.add(codes.index(key) + 1)
    return tuple(Weekday(day) for day in sorted(days))


def next_weekday_at(now: datetime, hour: int, minute: int) -> Weekday:
    """The day the clock next shows this time."""
    day = now.date() if (hour, minute) > (now.hour, now.minute) else now.date() + timedelta(days=1)
    return Weekday(day.weekday() + 1)


def edited_climate_timer(
    timer: ParkingClimateTimer | None,
    now: datetime,
    *,
    departure: dt_time | None = None,
    activated: bool | None = None,
    repeat: bool | None = None,
    day: Weekday | None = None,
    day_selected: bool = True,
    new_repeats: bool = False,
) -> ParkingClimateTimer:
    """Apply one change made with the controls of a car with one timer.

    A one-off timer is set to the next time the clock shows its departure time. Only a departure time
    can start a new timer (repeating when ``new_repeats``, for cars without one-off timers).
    Raises ValueError, with a message for the user, if the change is not possible.
    """
    if timer is None:
        if departure is None:
            raise ValueError("Set the climate timer departure time first")
        timer = ParkingClimateTimer(activated=True, repeat=new_repeats)
    if departure is not None:
        timer = replace(timer, ready_at_hour=departure.hour, ready_at_minute=departure.minute)
    if activated is not None:
        timer = replace(timer, activated=activated)
    if repeat is not None:
        timer = replace(timer, repeat=repeat)

    days = {item for item in timer.weekdays if item != Weekday.UNSPECIFIED}
    if day is not None:
        if not timer.repeat:
            raise ValueError("Turn on repeat weekly before choosing days")
        days = days | {day} if day_selected else days - {day}
        if not days:
            raise ValueError("Choose at least one day, or turn off repeat weekly")
    if not timer.repeat or not days:
        days = {next_weekday_at(now, timer.ready_at_hour, timer.ready_at_minute)}
    return replace(timer, weekdays=tuple(sorted(days)))


def same_climate_timer(first: ParkingClimateTimer, second: ParkingClimateTimer) -> bool:
    """Whether two timers schedule the same thing, ignoring the id and sync status the server sets."""

    def schedule(timer: ParkingClimateTimer) -> tuple:
        days = frozenset(timer.weekdays)
        return (timer.ready_at_hour, timer.ready_at_minute, timer.activated, timer.repeat, days)

    return schedule(first) == schedule(second)


def climate_timer_in_slot(data: Any, slot: int) -> ParkingClimateTimer | None:
    """The timer whose index is ``slot`` (0-based) in coordinator data, if any."""
    timers = getattr(data, "climate_timers", None) or []
    return next((timer for timer in timers if timer.index == slot), None)
