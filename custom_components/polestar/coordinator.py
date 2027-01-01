"""DataUpdateCoordinator for Polestar vehicles."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import MISSING, dataclass, field, fields, is_dataclass, replace
from datetime import UTC, datetime, time as dt_time, timedelta, timezone
from typing import TYPE_CHECKING, Any

from grpclib.const import Status as GrpcStatus
from grpclib.exceptions import GRPCError
from homeassistant.components import persistent_notification
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from polestar_api.exceptions import (
    AuthError,
    AuthUnavailableError,
    NetworkError,
    TokenExpiredError,
    is_unsupported_feature_error,
)
from polestar_api.models.availability import Availability
from polestar_api.models.battery import Battery
from polestar_api.models.charge_location import ChargeLocation
from polestar_api.models.chronos_errors import ChargeNowState, ChronosErrors
from polestar_api.models.locks import LockAlarmLevel
from polestar_api.models.charging import (
    AmpLimitResponse,
    BatteryChargeTimer,
    ChargeTargetLevelSettingType,
    ChargeTimerResponse,
    DailyTime,
    TimeZoneOffset,
    TargetSocResponse,
)
from polestar_api.models.climate import ClimatizationInfo, ClimatizationRequestType, ClimatizationRunningStatus
from polestar_api.models.climatization import HeatingIntensity
from polestar_api.models.common import Location, ResponseStatusCode
from polestar_api.models.connectivity import ConnectivityInfo
from polestar_api.models.dashboard import DashboardStatus
from polestar_api.models.exterior import ExteriorStatus, OpenStatus
from polestar_api.models.health import Health
from polestar_api.models.invocation import InvocationStatus
from polestar_api.models.odometer import OdometerStatus
from polestar_api.models.ota import CarSoftwareInfo, Scheduler, SoftwareState
from polestar_api.models.parking_climate_timer import (
    ParkingClimateTimer,
    ParkingClimateTimerSettings,
)
from polestar_api.models.precleaning import PreCleaningInfo
from polestar_api.models.air_quality import AirQualityReport
from polestar_api.models.weather import WeatherReport

from .command_guard import CommandGuard
from .events import EventHistory, FieldWatch, StreamLog
from .live_location import LiveLocationWatch
from .const import (
    CONF_ACTIVE_INTERVAL,
    CONF_CLIMATE_TIMERS,
    CONF_LIVE_UPDATES,
    CONF_SETTINGS_INTERVAL,
    DEFAULT_SETTINGS_MINUTES,
    CONF_UPDATE_INTERVAL,
    DEFAULT_ACTIVE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    POST_TRIP_SECONDS,
    STREAM_BATTERY_PARKED_RESUBSCRIBE_SECONDS,
    STREAM_CLIMATE_PARKED_RESUBSCRIBE_SECONDS,
    STREAM_MAX_RETRIES,
    STREAM_MIN_RESUBSCRIBE_INTERVAL,
    STREAM_LOOKOUT_RESUBSCRIBE_SECONDS,
    STREAM_PARKED_RESUBSCRIBE_SECONDS,
    STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS,
    STREAM_RETRY_DELAY,
)
from .climate_start import ClimateStartWatch, StartsInFlight, never_started_reason
from .one_off_timers import OneOff, OneOffTimers
from .sent_setting import sent_setting
from .trips import TripWatch
from .utils import (
    PollGrid,
    RateLimit,
    climate_timer_in_slot,
    edited_climate_timer,
    same_climate_timer,
    car_awake,
    command_blocker,
    in_use,
    local_utc_offset_minutes,
    poll_is_active,
    status_changes,
    unreachable,
    vin_tail,
)
from .zone_only import CONF_ADDRESS_LOOKUP, CONF_ZONE_ONLY

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from polestar_api.vehicle import Vehicle

_LOGGER = logging.getLogger(__name__)
# Measured against a real car: the cloud reflects a lock/unlock roughly 3-30s
# after the command is accepted, and a climatisation start can take well over a
# minute. A schedule that stops too early makes the entity fall back to the
# pre-command snapshot before the car has reported anything, which reads as
# the command having been silently undone.
_POST_COMMAND_REFRESH_DELAYS: tuple[int, ...] = (3, 5, 10, 15, 30, 60)
# When a running stream already covers the attribute it reports the change
# within seconds on its own, so the refreshes are only a fallback.
_STREAMED_POST_COMMAND_REFRESH_DELAYS: tuple[int, ...] = (10, 60)
# Endpoints that answered UNIMPLEMENTED are skipped on scheduled polls, but
# re-probed this often (seconds) in case the backend starts serving them again.
# Elapsed time rather than a poll count, so it holds if the poll interval changes.
_UNSUPPORTED_REPROBE_INTERVAL = 24 * 60 * 60
# Some endpoints answer INVALID_ARGUMENT on every call for a model that doesn't
# support them. One such answer can be a transient backend hiccup, so only
# this many in a row mark the endpoint unsupported like UNIMPLEMENTED does.
_INVALID_ARGUMENT_UNSUPPORTED_AFTER = 3
# A stream that stops pushing without erroring is indistinguishable from a healthy
# idle one, so resubscribe after this many poll intervals of silence.
_STREAM_STALE_POLL_INTERVALS = 3
# Usage mode is streamed (GetAvailability). While that stream is down, or before it has delivered, the availability
# loop polls it this often instead.
_AVAILABILITY_REFRESH_SECONDS = 60.0
# After a stream shows the car being used (unlocked, door, climate, moved), check usage mode every minute for at
# least this long, even before the car reports a usage mode that counts as in use.
_AWAKE_AFTER_ACTIVITY_SECONDS = 180.0
# Streams whose change suggests someone is about to use the car. Not battery: it changes every minute while charging.
_WAKE_STREAMS = frozenset({"exterior", "climate", "odometer", "location"})
# Streams that keep resubscribing quickly while parked (see STREAM_LOOKOUT_RESUBSCRIBE_SECONDS).
_LOOKOUT_STREAMS = frozenset({"exterior"})
# Streams that don't change while the car is driven (Home Assistant history 26-29 Nov 2026: the odometer, cabin air
# quality and parking climate changed only at the start or end of a trip, on a Polestar 2 and an XC40). While
# driving they wait instead of resubscribing every 2 minutes, and resubscribe as soon as the trip ends; the first
# reading is the current state. The 30 minute poll safety net still covers a long drive.
_DRIVING_PAUSED_STREAMS = frozenset({"odometer", "climate", "precleaning"})
_DRIVING_RECHECK_SECONDS = 15.0  # a timer, not a request
# While charging (and nothing else is happening) only these streams resubscribe at once: the others don't change
# during a charge, and resubscribing all of them every 2 minutes was most of the requests on a charging night.
# Climate is here because it is often started from the phone while plugged in, which no other stream shows.
_CHARGING_STREAMS = frozenset({"battery", "charging_error", "climate"})
# Streams that wait STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS while parked, not STREAM_PARKED_RESUBSCRIBE_SECONDS.
_QUIET_PARKED_STREAMS = frozenset({"odometer", "location", "precleaning"})
# While parked, how long each stream waits before resubscribing; STREAM_PARKED_RESUBSCRIBE_SECONDS if not listed.
_PARKED_WAITS = {
    "battery": STREAM_BATTERY_PARKED_RESUBSCRIBE_SECONDS,
    "climate": STREAM_CLIMATE_PARKED_RESUBSCRIBE_SECONDS,
    **dict.fromkeys(_QUIET_PARKED_STREAMS, STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS),
}
_COMMAND_INVOCATION_SUCCESS = {
    InvocationStatus.SENT,
    InvocationStatus.DELIVERED,
    InvocationStatus.SUCCESS,
}
# Coordinator attributes to re-read once a command finishes, keyed by invocation method.
_INVOCATION_REFRESH_ATTRS: dict[str, tuple[str, ...]] = {
    "Lock": ("exterior",),
    "Unlock": ("exterior",),
    "WindowControl": ("exterior",),
    "TailgateControl": ("exterior",),
    "ClimatizationStart": ("climate",),
    "ClimatizationStop": ("climate",),
    "PreCleaning": ("precleaning",),
    "ManualBatteryPreconditioningStart": ("battery",),
    "ManualBatteryPreconditioningStop": ("battery",),
}
# A tailgate command can come back failed ("Request denied due to unknown response from FAS", "Transaction
# timeout") while the boot still opens or closes, up to about 20 s later (seen 1 Dec 2026 on a Polestar 2). A failed
# tailgate command is only reported once the boot has had this long to move, and not at all if it did.
_TAILGATE_SETTLE_SECONDS = 30.0
_TAILGATE_CHECK_SECONDS = 3.0
# The climate status the car reports lags a start command by tens of seconds.
_CLIMATE_START_LAG = 60.0
# A stop sent while the car has not begun a just-sent start is accepted, but the car then starts anyway (seen
# 30 Nov 2026: stop 7 s after start, the car went "start attempt" 3 s later and ran). Such a stop is sent again if
# the car reports the climate starting within this long of it. The car can ignore a stop while it is starting too (seen
# 25 Dec 2026: stop 2 s after start and again at "start attempt", and it ran), so it is sent again once it runs.
_EARLY_STOP_WATCH = 90.0

# Vehicle attribute (False means the car says it lacks the feature) -> names entities depend on.
_CAPABILITY_FETCHES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("supports_climate_timer_settings", ("climate_timer_settings",)),
    ("supports_charge_locations", ("charge_locations", "current_charge_location")),
    ("supports_manual_battery_preconditioning", ("battery_preconditioning",)),
    ("supports_window_control", ("window_control",)),
    ("supports_tailgate_control", ("tailgate_control",)),
    ("supports_sunroof_control", ("sunroof",)),
    ("supports_reduced_alarm_lock", ("lock_reduced_alarm_button",)),
    ("supports_target_soc_presets", ("target_soc_presets",)),
    ("reports_avg_consumption", ("avg_consumption",)),
    ("reports_avg_consumption_auto", ("avg_consumption_auto",)),
    ("reports_avg_consumption_since_charge", ("avg_consumption_since_charge",)),
    # Front seat and steering wheel settings have their own flags in the car record (parking climate fields 8 and 10,
    # shown in diagnostics), but they are not used yet: the Polestar 2 lacks rear seat settings and cannot change any
    # of these remotely, so cars with rear seat settings are taken to have the full set.
    ("supports_rear_seat_heating", ("rear_seat_heating", "climate_settings")),
    # reports_tyre_pressure_warning is not used: the Polestar 2 does not send it yet its health record carries real
    # tyre warnings (the sensor showed "off"), so the flag would hide a working sensor.
    ("reports_tyre_pressure", ("tyre_pressure",)),
    ("reports_service_warning", ("service_warning",)),
    ("supports_air_purification", ("precleaning",)),
    ("supports_honk", ("honk_button",)),
    ("supports_flash", ("flash_button",)),
    ("supports_honk_and_flash", ("honk_flash_button",)),
    ("reports_light_warnings", ("light_warnings",)),
)
# One calendar and switch per timer the car allows, at most eight (the app's limit too).
_CLIMATE_TIMER_SLOTS = 8
# Slots offered when the car record doesn't give a number.
# How long a one-timer car's change is shown while the timers read back still hold the old one.
_CLIMATE_TIMER_PENDING_TTL = 60.0
_DEFAULT_CLIMATE_TIMER_SLOTS = 3
# Everything the Climate timers option (off by default) turns on: not read, and its entities hidden, while it's off.
_CLIMATE_TIMER_FETCHES = frozenset(
    {"climate_timers", "climate_timer_settings", *(f"climate_timer_slot_{slot}" for slot in range(1, _CLIMATE_TIMER_SLOTS + 1))}
)

# Attributes whose entities are disabled when the first poll succeeds but returns no data at all.
# Charge locations are per-location charge settings; a car with none saved (the Polestar 2 has no such feature in
# practice) gets neither the list, the current location nor the "at charge location" sensor.
_DISABLE_WHEN_EMPTY = ("precleaning", "charge_locations")
# Entities that only make sense next to another one: hidden together with it.
_HIDDEN_WITH = {"charge_locations": ("current_charge_location",)}

_COMMAND_RESPONSE_STATUS_SUCCESS = {
    ResponseStatusCode.SUCCESS,
    ResponseStatusCode.WARNING,
}


@dataclass
class ClimateCommandPreferences:
    """Preferences used for advanced climate start commands."""

    target_temperature: float = 0.0
    front_left_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED
    front_right_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED
    rear_left_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED
    rear_right_seat: HeatingIntensity = HeatingIntensity.UNSPECIFIED
    steering_wheel: HeatingIntensity = HeatingIntensity.UNSPECIFIED


@dataclass(frozen=True)
class LastCommand:
    """A command sent from Home Assistant: its name, the car's answer and when.

    ``result`` is success (the car carried it out), delivered (the car got it), sent (the backend sent it on) or
    failed; ``message`` says why a command failed.
    """

    command: str
    result: str
    message: str
    at: datetime


LAST_COMMAND_RESULTS = ("success", "delivered", "sent", "failed")

# What async_run_command and the climate commands return when they send nothing: the same command is being sent or
# just worked (see command_guard), or the car is already in the state asked for.
COMMAND_SKIPPED = object()
_INVOCATION_RESULTS = {
    InvocationStatus.SUCCESS: "success",
    InvocationStatus.DELIVERED: "delivered",
    InvocationStatus.SENT: "sent",
}


# The Last command names (see _command_name) each invocation method is sent under.
_INVOCATION_COMMANDS: dict[str, tuple[str, ...]] = {
    "Lock": ("Lock", "Lock with reduced alarm"),
    "Unlock": ("Unlock", "Unlock trunk"),
    "HonkFlash": ("Flash lights", "Horn", "Lights and horn"),
    "WindowControl": ("Open windows", "Close windows"),
    "TailgateControl": ("Open tailgate", "Close tailgate"),
    "ClimatizationStart": ("Start climate",),
    "ClimatizationStop": ("Stop climate",),
    "PreCleaning": ("Start air purification", "Stop air purification"),
    "ManualBatteryPreconditioningStart": ("Start battery preconditioning",),
    "ManualBatteryPreconditioningStop": ("Stop battery preconditioning",),
}
_CHARGE_TIMER_NOT_READ = (
    "The charging schedule hasn't been read from the car yet. Nothing was sent. Try again shortly, or give both "
    "times in the Set charging schedule action."
)


def _error_words(err: Exception) -> str:
    return "timed out" if isinstance(err, TimeoutError) else str(err) or type(err).__name__


def _command_name(error_message: str) -> str:
    """"Unlock command failed" -> "Unlock"."""
    for suffix in (" command failed", " failed"):
        if error_message.endswith(suffix):
            return error_message[: -len(suffix)]
    return error_message


@dataclass
class PolestarVehicleData:
    """Snapshot of all polled vehicle data."""

    battery: Battery | None = None
    exterior: ExteriorStatus | None = None
    location: Location | None = None
    parked_location: Location | None = None
    climate: ClimatizationInfo | None = None
    dashboard: DashboardStatus | None = None
    health: Health | None = None
    availability: Availability | None = None
    connectivity: ConnectivityInfo | None = None
    odometer: OdometerStatus | None = None
    precleaning: PreCleaningInfo | None = None
    weather: WeatherReport | None = None
    # Outside air quality and pollen where the car is (REST; hourly).
    air_quality: AirQualityReport | None = None
    software: CarSoftwareInfo | None = None
    ota_schedule: Scheduler | None = None
    target_soc: TargetSocResponse | None = None
    amp_limit: AmpLimitResponse | None = None
    charge_timer: ChargeTimerResponse | None = None
    charge_locations: list[ChargeLocation] | None = None
    current_charge_location: dict[str, Any] | None = None
    climate_timers: list[ParkingClimateTimer] = field(default_factory=list)
    climate_timer_settings: ParkingClimateTimerSettings | None = None
    charge_now: ChargeNowState | None = None
    # The last charging or climate timer error the car reported (live stream only; None until one happens).
    charging_error: ChronosErrors | None = None
    # The last command sent from Home Assistant and how the car answered (set here, never fetched).
    last_command: LastCommand | None = None


_FETCH_ATTRS: tuple[tuple[str, str], ...] = (
    ("battery", "get_battery"),
    ("exterior", "get_exterior"),
    ("location", "get_location"),
    ("parked_location", "get_parked_location"),
    ("odometer", "get_odometer"),
    ("climate", "get_climate"),
    ("dashboard", "get_dashboard"),
    ("health", "get_health"),
    ("availability", "get_availability"),
    ("connectivity", "get_connectivity"),
    ("precleaning", "get_precleaning"),
    ("weather", "get_weather"),
    ("air_quality", "get_air_quality"),
    ("software", "get_software_info"),
    ("ota_schedule", "get_ota_schedule"),
    ("target_soc", "get_target_soc"),
    ("amp_limit", "get_amp_limit"),
    ("charge_timer", "get_charge_timer"),
    ("charge_locations", "get_charge_locations"),
    ("current_charge_location", "is_at_charge_location"),
    ("climate_timers", "get_climate_timers"),
    ("climate_timer_settings", "get_climate_timer_settings"),
    ("charge_now", "get_charge_now_state"),
)
# Streams that are silent while all is well (the error stream): no data for hours is normal, not a dead stream.
_QUIET_STREAMS = frozenset({"charging_error"})
# Charging errors: listened for this long after plugging in and after a command (2 or 3 connections of about
# 2 minutes). The backend sends an error only at the moment a change fails and keeps no error state, so it can't be
# polled. Listening the whole time a car was plugged in cost a resubscribe every 2 minutes (24 December: 496 requests
# in 27 hours on an XC40, and no errors); an error after a change made in the app later in a charge shows in the app.
_ERRORS_LISTEN_SECONDS = 300.0
_ERRORS_RECHECK_SECONDS = 60.0  # a timer, not a request; plugging in or a command wakes it at once
# Re-read the car record (capabilities, limits, software install time) once a day, right after an OTA install
# completes, and when the Refresh button is pressed.
_CAR_RECORD_REFRESH_SECONDS = 24 * 3600
# Attrs that change slowly: the scheduled poll reads them at most this often (seconds). The Refresh button reads
# everything.
_SLOW_FETCH_SECONDS: dict[str, float] = {
    "software": 3600.0,
    "ota_schedule": 3600.0,
    "connectivity": 3600.0,
    "weather": 900.0,
    # The provider updates air quality and pollen about hourly; the app reads it when its card is opened.
    "air_quality": 3600.0,
    "health": 900.0,
    "dashboard": 900.0,
    "charge_locations": 900.0,
    # The parked position only changes after a trip: re-read 1 and 3 minutes after one (_POST_TRIP_PARKED_READS),
    # every 30 minutes otherwise. Not more often in use: during a drive it is still the previous spot.
    "parked_location": 1800.0,
    # Charge and timer settings only change when someone changes them (a command here re-reads its own at once):
    # every 30 minutes while parked, unplugged and quiet; every _SETTINGS_ACTIVE_SECONDS while in use or plugged in.
    "charge_timer": 1800.0,
    "climate_timers": 1800.0,
    "climate_timer_settings": 1800.0,
    "target_soc": 1800.0,
    "amp_limit": 1800.0,
}
_SETTINGS_ATTRS = frozenset({"charge_timer", "climate_timers", "climate_timer_settings", "target_soc", "amp_limit"})
_SETTINGS_ACTIVE_SECONDS = 300.0
# Charge now overriding the charge timer only matters while a charger is connected: every poll then, hourly otherwise.
_CHARGE_NOW_UNPLUGGED_SECONDS = 3600.0
# While someone is using the car, the climate runs, or a trip just ended (0 = every poll). Health every 5 minutes:
# reading it every poll was a quarter of the requests on a 29 Nov 2026 drive.
_IN_USE_FETCH_SECONDS: dict[str, float] = {"weather": 300.0, "health": 300.0, "dashboard": 0.0}
# After a trip ends the parked location is re-read at these delays (seconds): the backend may only update it a
# little after the car stops.
_POST_TRIP_PARKED_READS: tuple[int, ...] = (60, 180)
# An attr whose live stream is running and has delivered is polled only as a safety net, at most this often.
_STREAMED_POLL_SECONDS = 1800.0
# A car that has said it is unreachable (power saving, no internet) for this long is polled at
# _UNREACHABLE_FACTOR times the idle interval, at most every _UNREACHABLE_MAX_SECONDS. Streams still show it waking.
_UNREACHABLE_AFTER_SECONDS = 3600.0
_UNREACHABLE_FACTOR = 3
_UNREACHABLE_MAX_SECONDS = 1800.0
_FETCH_ATTR_LOOKUP = dict(_FETCH_ATTRS)
_ATTR_FIELDS = {spec.name: spec for spec in fields(PolestarVehicleData)}


_COMMAND_REFUSAL_REASONS = {
    "UNKNOWN_ERROR": "an unknown error",
    "CAR_OFFLINE": "the car is offline",
    "DELIVERY_TIMEOUT": "the car did not receive the command in time",
    "RESPONSE_TIMEOUT": "the car did not answer in time",
    "UNKNOWN_CAR_ERROR": "the car reported an unknown error",
    "NOT_ALLOWED_PRIVACY_ENABLED": "privacy mode is on in the car, which blocks remote commands",
    "NOT_ALLOWED_WRONG_USAGE_MODE": "the car is not in a state that allows this command (for example it is being driven)",
    "INVOCATION_SPECIFIC_ERROR": "the car rejected this particular command",
    "NOT_ALLOWED_CONFLICTING_INVOCATION": "another command is still in progress",
}


def _status_words(name: str) -> str:
    """A command status for a message; "undefined" means the car gave no reason."""
    reason = _COMMAND_REFUSAL_REASONS.get(name.upper())
    if reason is not None:
        return reason
    word = name.lower()
    return "the car gave no reason" if word in ("undefined", "unspecified") else word


def _attr_default(attr: str) -> Any:
    """Return the empty PolestarVehicleData value for an attribute."""
    spec = _ATTR_FIELDS[attr]
    if spec.default_factory is not MISSING:
        return spec.default_factory()
    return spec.default


def _unmapped_fields(value: Any, path: str = "") -> dict[str, Any]:
    """The fields in a reading, at any depth, that the library doesn't know, as {"<part>.unknown_<n>": raw value}."""
    if not is_dataclass(value) or isinstance(value, type):
        return {}
    out = {f"{path}unknown_{num}": raw for num, raw in (getattr(value, "_unknown", None) or {}).items()}
    for item in fields(value):
        out |= _unmapped_fields(getattr(value, item.name), f"{path}{item.name}.")
    return out


# Climate readings that move by themselves every minute while it runs.
_CLIMATE_COUNTDOWN = ("time_remaining", "ending_at", "current_temperature_celsius")


def _only_countdown_changed(before: Any, after: Any) -> bool:
    """The climate reading differs only in its countdown, which is not someone using the car."""
    if not isinstance(before, ClimatizationInfo) or not isinstance(after, ClimatizationInfo):
        return False
    return before != after and before == replace(after, **{name: getattr(before, name) for name in _CLIMATE_COUNTDOWN})


class PolestarCoordinator(DataUpdateCoordinator[PolestarVehicleData]):
    """Coordinator that polls all vehicle data concurrently."""

    # Set from the options in __init__; class defaults keep a coordinator built without it (tests) on the safe side.
    climate_timers: bool = False
    has_climate_timers: bool = True
    # The car has given a live position while driving, so it gets the Location tracker. Kept across restarts.
    live_location: bool = False
    address_lookup: bool = True
    _disabled_fetches: frozenset[str] = frozenset()

    def __init__(
        self,
        hass: HomeAssistant,
        vehicle: Vehicle,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"Polestar {vin_tail(vehicle.vin)}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
            ),
            config_entry=entry,
            always_update=False,
        )
        self.vehicle = vehicle
        # Idle poll interval from the options; the active one is never slower. See _adapt_poll_interval.
        self._idle_interval = float(entry.options.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL))
        self._active_interval = min(
            float(entry.options.get(CONF_ACTIVE_INTERVAL, DEFAULT_ACTIVE_INTERVAL)), self._idle_interval
        )
        # Live updates off: no streams, polling only (the active and idle intervals still apply).
        self._live_updates = bool(entry.options.get(CONF_LIVE_UPDATES, True))
        # Settings check interval: charge and timer settings while parked and unplugged.
        self._settings_seconds = 60.0 * float(entry.options.get(CONF_SETTINGS_INTERVAL, DEFAULT_SETTINGS_MINUTES))
        # Climate timers option (off by default): with it off the timers aren't read and their entities are hidden.
        self.climate_timers = bool(entry.options.get(CONF_CLIMATE_TIMERS, False))
        self.zone_only = bool(entry.options.get(CONF_ZONE_ONLY, False))
        self.address_lookup = bool(entry.options.get(CONF_ADDRESS_LOOKUP, True))
        self._disabled_fetches: frozenset[str] = frozenset() if self.climate_timers else _CLIMATE_TIMER_FETCHES
        self.one_off_timers = OneOffTimers()
        self._post_trip_until = 0.0
        self._was_driving = False
        self._car_record_read_at = time.monotonic()  # read at setup, before the coordinator exists
        self._last_software_state: SoftwareState | None = None
        self.climate_preferences = ClimateCommandPreferences()
        # Seeded from the car record; real OTA info replaces it when the backend has some.
        self._installed_version_cache: str | None = getattr(vehicle, "installed_software_version", None) or None
        self._stream_tasks: dict[str, asyncio.Task[None]] = {}
        self._availability_task: asyncio.Task[None] | None = None
        # Set by a stream showing activity; the availability loop waits on it while the car is parked.
        self._wake = asyncio.Event()
        self._awake_until = 0.0
        # Ends a parked resubscribe wait early (a command, activity, charging); see _resubscribe_pause.
        self._stream_wake = asyncio.Event()
        # The charging error listener's own wake (see _wait_until_errors_matter).
        self._errors_wake = asyncio.Event()
        self._last_command_at = float("-inf")  # not 0.0: the clock starts near 0 when the host boots
        # The last tailgate command: whether it asked to open, and the boot's open status when it was sent.
        self._tailgate_request: tuple[bool, OpenStatus | None] | None = None
        # The last 24 hours of stream, usage mode and poll events, for diagnostics (see events.py).
        self.events = EventHistory()
        # How long each stream's last subscription stayed open (seconds), for diagnostics.
        self.stream_last_session: dict[str, float] = {}
        self._unsupported_streams: set[str] = set()
        self._unsupported_commands: set[str] = set()
        self._unsupported_fetches: set[str] = set()
        # Attrs a live stream has delivered at least once; their value is kept
        # when the poll endpoint for them is unsupported (ericyew 0da9bc1).
        self._streamed_attrs: set[str] = set()
        self._invalid_argument_counts: dict[str, int] = {}
        # What the car says it lacks. Some names are data fetches that are no longer polled; the
        # others are capability names that entities use to say they need the feature.
        for flag, names in _CAPABILITY_FETCHES:
            if getattr(vehicle, flag, None) is False:
                _LOGGER.info("Vehicle %s does not support %s", vin_tail(vehicle.vin), ", ".join(names))
                self._unsupported_fetches.update(names)
        # Timer slots: as many as the car record allows (up to eight), three when it doesn't say (as before it
        # was read; Volvo C3 does the same). A car with no timers gets none of it, option or not, and isn't asked.
        max_timers = getattr(vehicle, "max_climate_timers", None)
        slots = max_timers if isinstance(max_timers, int) else _DEFAULT_CLIMATE_TIMER_SLOTS
        self.climate_timer_slots = max(slots, 0)
        self.has_climate_timers = slots > 0
        if not self.has_climate_timers:
            self.climate_timers = False
            self._disabled_fetches = _CLIMATE_TIMER_FETCHES
        self._unsupported_fetches.update(
            f"climate_timer_slot_{slot}" for slot in range(slots + 1, _CLIMATE_TIMER_SLOTS + 1)
        )
        # What the car record and options rule out; everything else in _unsupported_fetches was learned by asking.
        self._record_unsupported_fetches = frozenset(self._unsupported_fetches)
        self._climate_timer_lock = asyncio.Lock()
        self._pending_climate_timer: tuple[ParkingClimateTimer, float] | None = None
        self._empty_fetches: set[str] = set()
        # Attributes whose last fetch failed: warned about once, so a stalled sensor is not silent.
        self._failing_fetches: set[str] = set()
        self._no_data_fetches: set[str] = set()
        self._climate_started_at: float | None = None
        self._early_stop_at: float | None = None
        self._early_stop_seen_starting = False  # a stop was sent while the car reported it starting
        self._climate_start = ClimateStartWatch()
        self._last_started_values: dict[str, Any] = {}
        self._stream_last_data: dict[str, float] = {}
        # When each stream's open subscription started; a stream that is held or waiting to resubscribe isn't in it.
        self._stream_open_since: dict[str, float] = {}
        self._poll_count: int = 0
        # Polls, post-command refreshes and streams all write here concurrently;
        # a fetch claims a generation before it starts so a slow one can't land
        # after a faster one and resurrect pre-command state.
        self._generation: int = 0
        self._applied_generations: dict[str, int] = {}
        self._last_unsupported_probe: float | None = None
        # When each attr was last fetched successfully (monotonic), for the slow tiers above.
        self._fetched_at: dict[str, float] = {}
        self._force_full_poll = False
        self._unreachable_since: float | None = None
        self.rate_limit = RateLimit()
        self._command_failure_listeners: list[Callable[[], None]] = []
        add_listener = getattr(vehicle, "add_invocation_listener", None)
        self._remove_invocation_listener = add_listener(self._handle_invocation_result) if add_listener else None

    def async_add_command_failure_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call *listener* when a command that was accepted later fails; returns an unsubscribe."""
        self._command_failure_listeners.append(listener)

        def remove() -> None:
            if listener in self._command_failure_listeners:
                self._command_failure_listeners.remove(listener)

        return remove

    def _handle_invocation_result(self, method: str, response: Any) -> None:
        """React to the final outcome of a remote command (it returns before the car has acted)."""
        attrs = _INVOCATION_REFRESH_ATTRS.get(method, ())
        if response.status in _COMMAND_INVOCATION_SUCCESS:
            if attrs:
                self._schedule_background_refresh(*attrs)
            return

        reason = response.message or _status_words(response.status.name)
        request = getattr(self, "_tailgate_request", None)
        if method == "TailgateControl" and request is not None:
            # The boot may still move: wait and see before calling it a failure.
            self._tailgate_request = None
            if attrs:
                self._schedule_background_refresh(*attrs)
            self._start_background_task(
                self._async_report_tailgate_failure(reason, *request),
                name=f"polestar-{self.vehicle.vin}-tailgate-check",
            )
            return
        if method == "ClimatizationStart":
            self._start_watch().end()  # reported here
        self._report_command_failure(method, reason)
        if attrs:
            self._schedule_background_refresh(*attrs)

    def _report_command_failure(self, method: str, reason: str) -> None:
        """Warn, notify and let entities revert after a command the car did not complete."""
        last = getattr(getattr(self, "data", None), "last_command", None)
        if last is not None and last.result != "failed" and last.command in _INVOCATION_COMMANDS.get(method, ()):
            self._record_command(last.command, "failed", reason)  # still the last command, shown as sent until now
        _LOGGER.warning("Polestar %s command for %s failed: %s", method, vin_tail(self.vehicle.vin), reason)
        persistent_notification.async_create(
            self.hass,
            f"The {method} command was accepted but the car did not complete it: {reason}.",
            title="Polestar command failed",
            notification_id=f"polestar_command_failed_{self.vehicle.vin}_{method}",
        )
        for listener in list(self._command_failure_listeners):
            listener()

    def _tailgate_open_status(self) -> OpenStatus | None:
        """The boot's open status as last reported, or None when unknown."""
        exterior = self.data.exterior if self.data else None
        tailgate = exterior.tailgate if exterior is not None else None
        status = tailgate.status.open_status if tailgate is not None and tailgate.status is not None else None
        return None if status in (None, OpenStatus.UNSPECIFIED) else status

    def _tailgate_moved(self, want_open: bool, before: OpenStatus | None) -> bool:
        """Whether the boot has reached what the command asked for, from a different state than when it was sent."""
        now = self._tailgate_open_status()
        wanted = (now in (OpenStatus.OPEN, OpenStatus.AJAR)) if want_open else (now == OpenStatus.CLOSED)
        return now is not None and wanted and now != before

    async def _async_report_tailgate_failure(self, reason: str, want_open: bool, before: OpenStatus | None) -> None:
        """Report a failed tailgate command only if the boot doesn't move as asked within the settle time."""
        waited = 0.0
        while waited < _TAILGATE_SETTLE_SECONDS:
            if self._tailgate_moved(want_open, before):
                _LOGGER.debug(
                    "Polestar TailgateControl for %s came back failed (%s), but the boot %s",
                    vin_tail(self.vehicle.vin),
                    reason,
                    "opened" if want_open else "closed",
                )
                return
            await asyncio.sleep(_TAILGATE_CHECK_SECONDS)
            waited += _TAILGATE_CHECK_SECONDS
        if self._tailgate_moved(want_open, before):
            return
        self._report_command_failure("TailgateControl", reason)

    def _start_background_task(self, coro: Awaitable[Any], *, name: str) -> None:
        """Run *coro* in the background for as long as the config entry is loaded."""
        self.config_entry.async_create_background_task(self.hass, coro, name=name)

    @staticmethod
    def _command_succeeded(response: Any) -> bool:
        """Interpret common command response types."""
        # CarLockResponse carries its own failure code alongside a generic
        # invocation status that still reads as success — the car refusing to
        # lock because a door is ajar shows up only here.
        if getattr(response, "lock_error", 0):
            return False

        invocation = getattr(response, "response", None)
        if invocation is not None:
            return invocation.status in _COMMAND_INVOCATION_SUCCESS

        response_status = getattr(response, "response_status", None)
        if response_status is not None:
            return response_status.status in _COMMAND_RESPONSE_STATUS_SUCCESS

        if isinstance(response, int):
            try:
                status = ResponseStatusCode(response)
            except ValueError:
                return False
            return status in _COMMAND_RESPONSE_STATUS_SUCCESS

        return True

    @staticmethod
    def _command_error_message(response: Any, fallback: str) -> str:
        """Build a useful error message from the command response."""
        lock_error = getattr(response, "lock_error", 0)
        if lock_error:
            return f"{fallback} (lock error {lock_error})"

        invocation = getattr(response, "response", None)
        if invocation is not None:
            if invocation.message:
                return invocation.message
            return f"{fallback} ({_status_words(invocation.status.name)})"

        response_status = getattr(response, "response_status", None)
        if response_status is not None:
            return f"{fallback} ({_status_words(response_status.status.name)})"

        if isinstance(response, int):
            try:
                status = ResponseStatusCode(response)
            except ValueError:
                return f"{fallback} (status={response})"
            return f"{fallback} ({_status_words(status.name)})"

        return fallback

    async def async_run_command(
        self,
        command: Callable[[], Awaitable[Any]],
        *,
        error_message: str = "Command failed",
        timeout: int = 30,
        capability: str | None = None,
        require_online: bool = True,
        repeat_key: Any = None,
    ) -> Any:
        """Run a remote command and validate its response.

        If *capability* is set and the server returns FAILED_PRECONDITION or
        UNIMPLEMENTED, the capability is marked as unsupported so entities can
        become unavailable instead of repeatedly failing.

        Returns COMMAND_SKIPPED, sending nothing, while the same command is being sent or just after it worked.
        The command is told apart by *repeat_key* (give one for commands with values), else by *error_message*.
        """
        key = error_message if repeat_key is None else repeat_key
        if self._skip_repeat(key, error_message):
            return COMMAND_SKIPPED
        guard = self.command_guard
        guard.start(key)
        worked = False
        try:
            response = await self._async_run_command(
                command,
                error_message=error_message,
                timeout=timeout,
                capability=capability,
                require_online=require_online,
            )
            worked = True
            return response
        finally:
            guard.finish(key, worked)

    @property
    def command_guard(self) -> CommandGuard:
        guard = self.__dict__.get("_command_guard")
        if guard is None:
            guard = self._command_guard = CommandGuard()
        return guard

    def _skip_repeat(self, key: Any, error_message: str) -> bool:
        """True (and logged) when the command with *key* shouldn't be sent again yet."""
        reason = self.command_guard.skip_reason(key)
        if reason is None:
            return False
        _LOGGER.info("%s for %s not sent: %s", _command_name(error_message), vin_tail(self.vehicle.vin), reason)
        return True

    def undone_by(self, command: Any, *opposites: Any) -> bool:
        """Whether an opposite command was sent lately, after ``command`` was (see CommandGuard)."""
        return self.command_guard.undone_by(command, *opposites)

    def skip_in_state(self, error_message: str, state: str) -> Any:
        """Log a command not sent because the car is already in the state it asks for; returns COMMAND_SKIPPED."""
        _LOGGER.info("%s for %s not sent: the car is already %s", _command_name(error_message), vin_tail(self.vehicle.vin), state)
        return COMMAND_SKIPPED

    async def _async_run_command(
        self,
        command: Callable[[], Awaitable[Any]],
        *,
        error_message: str,
        timeout: int,
        capability: str | None,
        require_online: bool,
    ) -> Any:
        self._note_command()
        if require_online:
            blocker = command_blocker(
                self.data, lambda moment: dt_util.as_local(moment).strftime("%H:%M")
            )
            if blocker:
                self._record_command(error_message, "failed", blocker)
                raise HomeAssistantError(blocker)
        try:
            response = await asyncio.wait_for(command(), timeout=timeout)
        except TimeoutError:
            message = f"{error_message} (timed out after {timeout}s)"
            self._record_command(error_message, "failed", message)
            raise HomeAssistantError(message)
        except GRPCError as err:
            if capability and err.status in (GrpcStatus.UNIMPLEMENTED, GrpcStatus.FAILED_PRECONDITION):
                self._unsupported_commands.add(capability)
            message = self._command_error_message(err, error_message)
            self._record_command(error_message, "failed", message)
            raise HomeAssistantError(message)
        except Exception as err:  # a dropped connection, a sign-in that failed
            message = f"{error_message} ({_error_words(err)})"
            self._record_command(error_message, "failed", message)
            raise HomeAssistantError(message) from err
        self._check_command(response, error_message)
        return response

    def _check_command(self, response: Any, error_message: str) -> None:
        """Record the car's answer as the last command; raise when it failed."""
        if not self._command_succeeded(response):
            message = self._command_error_message(response, error_message)
            self._record_command(error_message, "failed", message)
            raise HomeAssistantError(message)
        invocation = getattr(response, "response", None)
        result = _INVOCATION_RESULTS.get(invocation.status, "success") if invocation is not None else "success"
        self._record_command(error_message, result)

    def _record_command(self, error_message: str, result: str, message: str = "") -> None:
        """Set the Last command sensor. Never raises: the command itself already went through (or failed)."""
        value = LastCommand(_command_name(error_message), result, message, datetime.now(timezone.utc))
        try:
            self._async_apply_values({"last_command": value}, self.next_fetch_generation())
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Couldn't record the last command: %s", err)

    def is_fetch_supported(self, attr: str) -> bool:
        """Return whether the car supports the data behind a coordinator attribute."""
        return (
            attr not in self._unsupported_fetches
            and attr not in self._no_data_fetches
            and attr not in self._disabled_fetches
        )

    def _record_no_data_fetches(self) -> None:
        """After the first poll, remember attributes the car answered with no data at all."""
        empty = {attr for attr in _DISABLE_WHEN_EMPTY if attr in self._empty_fetches}
        for attr in tuple(empty):
            empty.update(_HIDDEN_WITH.get(attr, ()))
        self._no_data_fetches = empty

    def is_command_supported(self, capability: str) -> bool:
        """Return whether a command capability is supported by the car."""
        return capability not in self._unsupported_commands

    def _schedule_background_refresh(self, *attrs: str) -> None:
        """Kick off a background refresh for the given attributes."""
        label = ",".join(attrs) if attrs else "full"
        self.config_entry.async_create_background_task(
            self.hass,
            self.async_refresh_after_command(*attrs),
            name=f"polestar-{self.vehicle.vin}-{label}-refresh",
        )

    def async_refresh_exterior_after_command(self) -> None:
        """Kick off a background exterior refresh (fallback for when the stream is slow)."""
        self._schedule_background_refresh("exterior")

    @property
    def installed_version_cache(self) -> str | None:
        """Return the best known installed OTA version."""
        return self._installed_version_cache

    @property
    def current_charge_location_details(self) -> ChargeLocation | None:
        """Return the currently active saved charge location, if any."""
        if self.data is None:
            return None
        location_id = (self.data.current_charge_location or {}).get("location_id")
        if not location_id:
            return None
        for location in self.data.charge_locations or ():
            if location.location_id == location_id:
                return location
        return None

    async def _async_fetch_values(
        self,
        attrs: Iterable[str],
        previous: PolestarVehicleData,
        *,
        probe_unsupported: bool = True,
    ) -> tuple[dict[str, Any], int]:
        """Fetch a subset of vehicle attributes concurrently."""
        requested = tuple(a for a in dict.fromkeys(attrs) if a not in self._disabled_fetches)
        values: dict[str, Any] = {}
        if probe_unsupported:
            attr_names = requested
        else:
            attr_names = tuple(a for a in requested if a not in self._unsupported_fetches)
            for attr in self._unsupported_fetches.intersection(requested):
                values[attr] = self._unsupported_value(attr, previous)

        coroutines = [
            asyncio.wait_for(getattr(self.vehicle, _FETCH_ATTR_LOOKUP[attr])(), timeout=15)
            for attr in attr_names
        ]
        results = await asyncio.gather(*coroutines, return_exceptions=True)

        successful_fetches = 0
        fetched_at = time.monotonic()
        for attr, result in zip(attr_names, results, strict=True):
            if isinstance(result, (AuthError, TokenExpiredError)):
                raise ConfigEntryAuthFailed(str(result)) from result
            if isinstance(result, GRPCError) and result.status is GrpcStatus.RESOURCE_EXHAUSTED:
                pause = self._rate_limit().hit()
                _LOGGER.warning("Polestar asked us to slow down (%s); pausing polls for %.0f s", attr, pause)
                values[attr] = getattr(previous, attr)
                continue
            if isinstance(result, BaseException):
                if self._fetch_is_unsupported(attr, result):
                    _LOGGER.info("%s is not supported by vehicle %s; it will not be polled", attr, vin_tail(self.vehicle.vin))
                    self._unsupported_fetches.add(attr)
                    # Clear rather than carry the last good value forward: an
                    # endpoint the backend has withdrawn would otherwise pin
                    # its sensors to a stale snapshot forever. Unless a live
                    # stream supplies it (see _unsupported_value).
                    values[attr] = self._unsupported_value(attr, previous)
                    continue
                if attr not in self._failing_fetches:
                    self._failing_fetches.add(attr)
                    _LOGGER.warning(
                        "Fetching %s for %s failed (%s: %s); keeping the last value until it recovers",
                        attr, vin_tail(self.vehicle.vin), type(result).__name__, result or "no detail",
                    )
                else:
                    _LOGGER.debug("Failed to fetch %s for %s: %s", attr, vin_tail(self.vehicle.vin), result)
                values[attr] = getattr(previous, attr)
                continue

            self._invalid_argument_counts.pop(attr, None)
            if attr in self._failing_fetches:
                self._failing_fetches.discard(attr)
                _LOGGER.info("Fetching %s for %s recovered", attr, vin_tail(self.vehicle.vin))
            if attr in self._unsupported_fetches:
                self._unsupported_fetches.discard(attr)
                _LOGGER.info("Fetch %s is supported again for %s", attr, vin_tail(self.vehicle.vin))

            if result is None or (isinstance(result, (list, tuple, dict)) and not result):
                self._empty_fetches.add(attr)
            else:
                self._empty_fetches.discard(attr)
            result = self._merge_partial_update(attr, getattr(previous, attr), result)
            values[attr] = getattr(previous, attr) if result is None else result
            successful_fetches += 1
            self._fetch_times()[attr] = fetched_at

        return values, successful_fetches

    def _unsupported_value(self, attr: str, previous: PolestarVehicleData) -> Any:
        """Value for an attr whose poll endpoint is unsupported.

        Cleared, unless a live stream has delivered it: then the poll has
        nothing to say about it and the streamed value is kept (for example an
        odometer that only arrives by stream).
        """
        if attr in self._streamed_attrs:
            return getattr(self.data or previous, attr)
        return _attr_default(attr)

    def _fetch_is_unsupported(self, attr: str, result: BaseException) -> bool:
        """Whether a failed fetch means the backend does not serve this endpoint."""
        if is_unsupported_feature_error(result):
            return True
        if not (isinstance(result, GRPCError) and result.status is GrpcStatus.INVALID_ARGUMENT):
            return False
        count = self._invalid_argument_counts.get(attr, 0) + 1
        self._invalid_argument_counts[attr] = count
        return count >= _INVALID_ARGUMENT_UNSUPPORTED_AFTER or attr in self._unsupported_fetches

    def next_fetch_generation(self) -> int:
        """Claim the next fetch sequence number.

        Callers take one *before* awaiting their fetch, so results are ordered
        by when they were asked for rather than by when they happened to come
        back. A poll, a post-command refresh and a stream can all finish in
        whatever order the network decides; without this, a poll that started
        before a command could land on top of that command's own refresh and
        resurrect pre-command state.
        """
        self._generation += 1
        return self._generation

    def learned_unsupported(self) -> dict[str, Any]:
        """What this car answered "not supported" to, to keep across restarts (see unsupported_store.py)."""
        learned: dict[str, Any] = {
            "fetches": sorted(self._unsupported_fetches - self._record_unsupported_fetches),
            "streams": sorted(self._unsupported_streams),
        }
        if self.live_location:
            learned["live_location"] = True
        return learned

    def restore_unsupported(self, saved: dict[str, Any] | None) -> None:
        """Start from what was learned before the restart, so the first poll doesn't ask again. The daily re-probe
        counts from when it was saved; the Refresh button re-probes at once."""
        if not saved:
            return
        self.live_location = bool(saved.get("live_location"))
        self._unsupported_fetches.update(saved.get("fetches") or ())
        self._unsupported_streams.update(saved.get("streams") or ())
        age = max(0.0, time.time() - float(saved.get("saved_at") or 0.0))
        if age < _UNSUPPORTED_REPROBE_INTERVAL:
            self._last_unsupported_probe = time.monotonic() - age

    def _claim_unsupported_probe(self) -> bool:
        """Whether this poll should re-probe endpoints that were UNIMPLEMENTED."""
        now = time.monotonic()
        last = self._last_unsupported_probe
        if last is not None and now - last < _UNSUPPORTED_REPROBE_INTERVAL:
            return False
        self._last_unsupported_probe = now
        return True

    def _watch_live_location(self, data: PolestarVehicleData, reading: Location | None) -> None:
        """Note when the car turns out to report a live position (see live_location.py)."""
        if self.live_location:
            return
        watch = self.__dict__.setdefault("_live_location_watch", LiveLocationWatch())
        driving = bool(in_use(data.availability))
        if watch.seen(time.monotonic(), driving=driving, location=reading, parked=data.parked_location):
            self.live_location = True
            self._event("live position seen while driving: adding the Location tracker")

    def _rate_limit(self) -> RateLimit:
        limit = self.__dict__.get("rate_limit")
        if limit is None:
            limit = self.rate_limit = RateLimit()
        return limit

    def _fetch_times(self) -> dict[str, float]:
        return self.__dict__.setdefault("_fetched_at", {})

    @property
    def slow_readers_in_use_mode(self) -> bool:
        """For diagnostics: whether slow reads follow their in-use rates now. Read from the current data, so it is
        known from the first poll (it used to be set only from the second)."""
        return self._slow_reads_in_use(getattr(self, "data", None))

    def _slow_reads_in_use(self, data: PolestarVehicleData | None) -> bool:
        """Someone is using the car, the climate runs, or a trip just ended: slow attrs follow their in-use cadence."""
        if data is None:
            return False
        climate = data.climate
        return (
            car_awake(data.availability)
            or bool(climate is not None and getattr(climate, "is_active", False))
            or time.monotonic() < getattr(self, "_post_trip_until", 0.0)
        )

    def _start_post_trip_parked_reads(self) -> None:
        """A trip ended: forget the parked spot read during the drive and re-read it 1 and 3 minutes from now."""
        getattr(self, "_fetched_at", {}).pop("parked_location", None)
        entry, hass = getattr(self, "config_entry", None), getattr(self, "hass", None)
        if entry is None or hass is None:
            return
        entry.async_create_background_task(
            hass, self._post_trip_parked_reads(), name=f"polestar-{self.vehicle.vin}-post-trip-parked-location"
        )

    async def _post_trip_parked_reads(self) -> None:
        waited = 0
        for delay in _POST_TRIP_PARKED_READS:
            await asyncio.sleep(delay - waited)
            waited = delay
            try:
                await self.async_request_attrs_refresh("parked_location")
            except Exception as err:  # noqa: BLE001 - a follow-up read must never raise into the event loop
                _LOGGER.debug("Post-trip parked location read failed for %s: %s", vin_tail(self.vehicle.vin), err)

    def _stream_delivering(self, attr: str) -> bool:
        """A live stream for this attr is running and has delivered at least once."""
        return attr in self._streamed_attrs and self._stream_running(attr)

    def _fetch_due_in(self, attr: str, in_use: bool, plugged_in: bool = False) -> float:
        """Seconds an attr may go without a poll read (0 = every poll)."""
        if attr == "charge_now":
            return 0.0 if plugged_in else _CHARGE_NOW_UNPLUGGED_SECONDS
        if attr in _SETTINGS_ATTRS and (in_use or plugged_in):
            ttl = _SETTINGS_ACTIVE_SECONDS
        elif attr in _SETTINGS_ATTRS:
            ttl = getattr(self, "_settings_seconds", _SLOW_FETCH_SECONDS[attr])
        else:
            ttl = _IN_USE_FETCH_SECONDS.get(attr) if in_use else None
        if ttl is None:
            ttl = _SLOW_FETCH_SECONDS.get(attr, 0.0)
        if self._stream_delivering(attr):
            ttl = max(ttl, _STREAMED_POLL_SECONDS)
        return ttl

    def _attrs_due(self, data: PolestarVehicleData | None) -> tuple[str, ...]:
        """The attrs this scheduled poll reads; everything on the first poll and after the Refresh button."""
        if data is None or getattr(self, "_force_full_poll", False):
            return tuple(_FETCH_ATTR_LOOKUP)
        now = time.monotonic()
        in_use = self._slow_reads_in_use(data)
        battery = data.battery
        plugged_in = battery is not None and (
            getattr(battery, "is_charging", False)
            or getattr(getattr(battery, "charger_connection_status", None), "name", "") == "CONNECTED"
        )
        fetched = self._fetch_times()
        grid = self.__dict__.setdefault("_poll_grid", PollGrid())
        grid.poll_started(now)
        due = []
        for attr in _FETCH_ATTR_LOOKUP:
            if attr == "current_charge_location" and not data.charge_locations:
                continue  # no saved charge locations: the car can't be at one (the Refresh button still asks)
            ttl = self._fetch_due_in(attr, in_use, plugged_in)
            last = max(fetched.get(attr, float("-inf")), self._stream_last_data.get(attr, float("-inf")))
            if ttl and grid.fresh(last, ttl, now):  # on the poll grid, see utils.PollGrid
                continue
            due.append(attr)
        return tuple(due)

    # When a poll last got an answer from Polestar. Kept apart from the data: with always_update=False a poll that finds
    # nothing new writes no entity, so the "Last successful update" sensor listens here instead.
    last_successful_update: datetime | None = None

    def async_add_poll_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` after every successful poll; returns the function that removes it."""
        listeners = self.__dict__.setdefault("_poll_listeners", set())
        listeners.add(listener)
        return lambda: listeners.discard(listener)

    def _note_successful_poll(self) -> None:
        self.last_successful_update = datetime.now(UTC)
        for listener in list(self.__dict__.get("_poll_listeners", ())):
            listener()

    async def async_full_refresh(self) -> None:
        """The Refresh button: read every attr now, re-probe unsupported endpoints and re-read the car record."""
        self._force_full_poll = True
        await self.async_request_refresh()

    async def _async_update_data(self) -> PolestarVehicleData:
        previous = self.data or PolestarVehicleData()
        limit = self._rate_limit()
        if limit.remaining() > 0 and self.data is not None:
            # Paused after "too many requests": keep what we have, try again when the pause ends.
            self.update_interval = timedelta(seconds=max(limit.remaining(), getattr(self, "_idle_interval", 0.0)))
            return self.data
        self._poll_count += 1
        force = getattr(self, "_force_full_poll", False)
        attrs = self._attrs_due(self.data)
        generation = self.next_fetch_generation()
        if force:
            self._last_unsupported_probe = None
        values, successful_fetches = await self._async_fetch_values(
            attrs,
            previous,
            probe_unsupported=self._claim_unsupported_probe(),
        )

        if successful_fetches == 0:
            if self.data is not None:
                if limit.remaining() > 0:
                    self.update_interval = timedelta(seconds=max(limit.remaining(), getattr(self, "_idle_interval", 0.0)))
                return self.data
            raise UpdateFailed("All API calls failed")
        limit.success()
        self._force_full_poll = False
        self._note_successful_poll()

        if self.data is None:
            self._record_no_data_fetches()

        # A faster post-command refresh or stream write may have landed for
        # some attrs while this (slower, full) poll was still in flight. Don't
        # let it resurrect what those newer writes already superseded.
        current = self.data
        for attr in values:
            if generation > self._applied_generations.get(attr, 0):
                self._applied_generations[attr] = generation
            elif current is not None:
                values[attr] = getattr(current, attr)

        if "exterior" in values and current is not None:
            self._record_exterior_changes(current.exterior, values["exterior"])

        # Start from the current data: an attr the poll did not return keeps its
        # value instead of being reset (ericyew 0da9bc1).
        data = replace(self.data or previous, **values)
        self._watch_live_location(data, values.get("location"))
        self._unsupported_commands.clear()
        self._adapt_poll_interval(data)
        await self._restart_dead_streams()
        # Re-read the car record first (daily, on Refresh, and right after an install completes), so the installed
        # version below is the one it now reports.
        await self._maybe_reread_car_record(data, force=force)
        self._update_installed_version_cache(data.software)
        return data

    async def _maybe_reread_car_record(self, data: PolestarVehicleData, *, force: bool = False) -> None:
        """Re-read the car record once a day, on the Refresh button, and right after an OTA install completes.

        The car record holds the software install time (shown on the update entity) and the car's limits. It used
        to be read only at setup.
        """
        state = data.software.state if data.software is not None else None
        just_installed = (
            state is SoftwareState.INSTALLATION_COMPLETED
            and getattr(self, "_last_software_state", None) not in (None, SoftwareState.INSTALLATION_COMPLETED)
        )
        if state is not None:
            self._last_software_state = state
        now = time.monotonic()
        if not (force or just_installed) and now - getattr(self, "_car_record_read_at", now) < _CAR_RECORD_REFRESH_SECONDS:
            return
        self._car_record_read_at = now
        load = getattr(self.vehicle, "async_load_car_information", None)
        if load is not None:
            await load()  # keeps the previous values when the read fails

    def _adapt_poll_interval(self, data: PolestarVehicleData | None) -> bool:
        """Poll faster while charging, driving or the climate runs, and for 5 minutes after a trip.

        Returns True when the interval changed. The idle interval is the one from the options.
        """
        idle = getattr(self, "_idle_interval", None)
        if idle is None or data is None:
            return False
        now = time.monotonic()
        availability = data.availability
        driving_now = bool(in_use(availability))
        trips = self.__dict__.setdefault("_trip_watch", TripWatch())
        odometer = getattr(getattr(data, "odometer", None), "odometer_meters", None) or None
        ended = False
        if driving_now and not self._was_driving:
            trips.started(now, odometer)
        elif self._was_driving and not driving_now:
            ended = trips.ended(now, odometer)
            if not ended:
                self._event("short trip, odometer not moved: not counted as a trip unless it moves")
                self._wake_streams("short trip ended")  # the held odometer stream shows whether it moved
        elif not driving_now:
            ended = trips.moved(now, odometer)
        if ended:
            self._post_trip_until = now + POST_TRIP_SECONDS
            self._start_post_trip_parked_reads()
            self._wake_streams("trip just ended")  # resubscribe the streams held while driving
        plugged_in = self._plugged_in_data(data)
        if plugged_in and not getattr(self, "_was_plugged_in", False):
            self._plugged_in_at = time.monotonic()
            self._wake_streams("plugged in")  # start listening for charging errors
        self._was_plugged_in = plugged_in
        self._was_driving = driving_now
        # A working battery stream pushes the charge level, so charging alone doesn't need the faster poll.
        battery_streamed = self._stream_delivering("battery") if hasattr(self, "_streamed_attrs") else False
        active = poll_is_active(data, charging_counts=not battery_streamed) or now < self._post_trip_until
        if unreachable(availability):
            self._unreachable_since = getattr(self, "_unreachable_since", None) or now
        else:
            self._unreachable_since = None
        seconds = self._active_interval if active else idle
        if not active and self._unreachable_since is not None and now - self._unreachable_since >= _UNREACHABLE_AFTER_SECONDS:
            seconds = max(idle, min(idle * _UNREACHABLE_FACTOR, _UNREACHABLE_MAX_SECONDS))
        seconds = max(seconds, self._rate_limit().remaining())
        wanted = timedelta(seconds=seconds)
        if self.update_interval == wanted:
            return False
        self._event("poll interval now %.0f s (%s)", wanted.total_seconds(), "active" if active else "idle")
        self.update_interval = wanted
        return True

    def _async_apply_values(self, values: dict[str, Any], generation: int) -> bool:
        """Merge fetched/streamed values into the snapshot and push, generation permitting.

        An attribute is only overwritten by a fetch newer than the one that
        last wrote it, so a slow write cannot resurrect pre-command state on
        top of a faster, newer one. Entities are only notified when a value
        actually changed: a stream replaying its snapshot on every resubscribe
        would otherwise rewrite every entity's state each time.
        """
        watched = "availability" in values
        current = getattr(self, "data", None)
        before = self._describe_availability(current.availability) if watched and current else None
        if self._apply_values(values, generation):
            if watched:
                current = getattr(self, "data", None)
                after = self._describe_availability(current.availability if current else None)
                if after != before:
                    self._event("usage mode changed: %s -> %s", before or "none", after)
            self.async_update_listeners()
            return True
        return False

    def _apply_values(self, values: dict[str, Any], generation: int) -> bool:
        """Merge values into the snapshot; return whether anything changed.

        Sets ``self.data`` directly rather than via ``async_set_updated_data``,
        which would reschedule the next full poll. Streams push roughly every
        minute, so using it here meant the periodic poll never ran and
        poll-only values (target SOC, amp limit, charge timers) went stale.
        """
        if not values:
            return False
        fresh = {
            attr: value
            for attr, value in values.items()
            if generation > self._applied_generations.get(attr, 0)
        }
        if not fresh:
            return False
        for attr in fresh:
            self._applied_generations[attr] = generation

        previous = self.data or PolestarVehicleData()
        self._watch_live_location(replace(previous, **fresh), fresh.get("location"))
        changed = {attr: value for attr, value in fresh.items() if getattr(previous, attr) != value}
        # Fields nobody has mapped yet don't count towards equality: record their changes and keep the latest reading,
        # so diagnostics don't show an old value.
        watch = self.__dict__.setdefault("_field_watch", FieldWatch())
        unmapped = {}
        for attr, value in fresh.items():
            if value is not None:
                fields_now = _unmapped_fields(value)
                if fields_now != _unmapped_fields(getattr(previous, attr)):
                    unmapped[attr] = value
                for line in watch.changes(attr, fields_now):
                    self._event("%s", line)
        if not changed:
            if unmapped and self.data is not None:
                self.data = replace(previous, **unmapped)
            return False

        data = replace(previous, **unmapped, **{a: v for a, v in changed.items() if a not in unmapped})
        if "exterior" in changed:
            self._record_exterior_changes(previous.exterior, data.exterior)
        if "software" in changed:
            self._update_installed_version_cache(data.software)
        self.data = data
        if "climate" in changed:
            if self._start_watch().waiting and _climate_starting_or_running(data.climate):
                self._start_watch().end()
            self._check_early_stop(data.climate)
            self._reread_timers_after_timer_climate(previous, data)
        self.last_update_success = True
        # Resubscribe parked streams now: something is happening. Not for charging alone: the battery changes every few
        # seconds then, and only _CHARGING_STREAMS need to stay live (plugging in wakes the rest once).
        if poll_is_active(data, charging_counts=False) or car_awake(data.availability):
            self._wake_streams("car active")
        if self._adapt_poll_interval(data) and hasattr(self, "_schedule_refresh"):
            self._schedule_refresh()  # start the new interval now, not after the next poll
        return True

    async def async_request_attrs_refresh(self, *attrs: str) -> None:
        """Refresh only the requested coordinator attributes."""
        if not attrs:
            await self.async_request_refresh()
            return

        if self._rate_limit().remaining() > 0:
            # Paused after "too many requests".
            self._event("skipped reading %s: paused %.0f s after too many requests", ", ".join(attrs),
                        self._rate_limit().remaining())
            return
        generation = self.next_fetch_generation()
        previous = self.data or PolestarVehicleData()
        # Each command schedules several follow-up refreshes; probing would
        # otherwise call an UNIMPLEMENTED endpoint that many extra times.
        # Re-probing is left to the scheduled once-a-day probe.
        values, successful_fetches = await self._async_fetch_values(
            attrs, previous, probe_unsupported=False
        )
        if successful_fetches == 0:
            return

        self._async_apply_values(values, generation)

    _STREAMS: dict[str, str] = {
        "battery": "stream_battery",
        # Live position while driving. The parked location is polled (and re-read after a trip): its stream pushed
        # about twice a day while each resubscribe was a request.
        "location": "stream_location",
        "climate": "stream_climate",
        "exterior": "stream_exterior",
        "precleaning": "stream_precleaning",
        "odometer": "stream_odometer",
        "charging_error": "stream_charging_errors",
        # Usage mode: shows the car going in use (and back) as the car reports it. Before 0.7.2b2 it was polled, and
        # the "In use" state showed up to 10 minutes late (18 Dec 2026: in use at 14:51:36, shown at 14:56:47).
        "availability": "stream_availability",
    }

    async def async_start_streams(self) -> None:
        """Start the live streams the first poll hasn't started already, and the availability loop."""
        for attr, method_name in (self._STREAMS.items() if getattr(self, "_live_updates", True) else ()):
            method = getattr(self.vehicle, method_name, None)
            if method is not None and attr not in self._stream_tasks:
                self._stream_tasks[attr] = asyncio.create_task(
                    self._async_run_stream(attr, method),
                    name=f"polestar-{self.vehicle.vin}-{attr}-stream",
                )

        if self._availability_task is None:
            self._availability_task = asyncio.create_task(
                self._async_availability_loop(),
                name=f"polestar-{self.vehicle.vin}-availability-refresh",
            )

    async def _async_availability_loop(self, interval: float = _AVAILABILITY_REFRESH_SECONDS) -> None:
        """Read usage mode every minute while the car is in use and its stream isn't delivering.

        On the 10 minute poll a whole trip could pass unseen while that stream is down. While the car is parked this
        reads nothing: it only checks again every ``interval``, or at once when a stream shows activity (unlocked, a
        door, the climate, the car moving).
        """
        while True:
            if not self._availability_watch_wanted(time.monotonic()):
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=interval)
                except TimeoutError:
                    pass
                continue
            if not self._stream_delivering("availability"):
                self._event("availability loop: reading usage mode")
                try:
                    await self.async_request_attrs_refresh("availability")
                except Exception as err:  # noqa: BLE001
                    self._event("availability loop: read failed: %s", type(err).__name__)
            await asyncio.sleep(interval)

    def _availability_watch_wanted(self, now: float) -> bool:
        """Watch usage mode every minute: someone is using the car, or a stream just showed activity."""
        if now < self._awake_until:
            return True
        return car_awake(self.data.availability if self.data else None)

    def _stream_log(self) -> StreamLog:
        return self.__dict__.setdefault("_stream_log_state", StreamLog())

    def _event(self, line: str, *args: Any, keep: bool = True) -> None:
        """Add to the diagnostics event history (unless ``keep`` is False), and to the debug log. No identifiers or
        positions in ``line``."""
        text = line % args if args else line
        if not keep:
            _LOGGER.debug("%s: %s", vin_tail(getattr(getattr(self, "vehicle", None), "vin", None)), text)
            return
        history = self.__dict__.get("events")
        if history is None:
            history = self.events = EventHistory()
        history.add(text)
        _LOGGER.debug("%s: %s", vin_tail(getattr(getattr(self, "vehicle", None), "vin", None)), text)

    @staticmethod
    def _describe_availability(availability: Any) -> str:
        if availability is None:
            return "none"
        mode = getattr(getattr(availability, "usage_mode", None), "name", "?")
        status = getattr(getattr(availability, "availability_status", None), "name", "?")
        reason = getattr(getattr(availability, "unavailable_reason", None), "name", "?")
        return f"usage mode {mode}, {status}" + ("" if status == "AVAILABLE" else f" ({reason})")

    def _record_exterior_changes(self, previous: Any, current: Any) -> None:
        """Add each door, window, lock and alarm change to the event history. The first reading is no change."""
        if previous is None or current is None:
            return
        for change in status_changes(previous, current, "exterior"):
            self._event("lookout change: %s", change)

    def _note_activity(self, attr: str) -> None:
        """A stream changed in a way that suggests the car is being used: start watching usage mode."""
        if attr not in _WAKE_STREAMS:
            return
        self._awake_until = time.monotonic() + _AWAKE_AFTER_ACTIVITY_SECONDS
        self._event("activity on %s stream: watching usage mode for %.0f s", attr, _AWAKE_AFTER_ACTIVITY_SECONDS)
        self._wake.set()
        self._wake_streams(f"activity on {attr}")

    def _note_command(self) -> None:
        self._last_command_at = time.monotonic()
        self._wake_streams("command")

    def _wake_streams(self, reason: str = "other") -> None:
        if (errors_wake := self.__dict__.get("_errors_wake")) is not None:
            errors_wake.set()
        wake = self.__dict__.get("_stream_wake")
        if wake is None:
            return
        # Count and log only what cuts a wait short: nearly every reading while the car is active calls this.
        if not wake.is_set() and self.__dict__.get("_streams_waiting", 0) > 0:
            self._event("waking parked streams: %s", reason)
            wakes = self.__dict__.setdefault("_wakes", {})
            wakes[reason] = wakes.get(reason, 0) + 1
            self._last_wake = (reason, time.time())
        wake.set()

    async def _wait_for_wake(self, wake: asyncio.Event, timeout: float) -> None:
        """Wait for something to happen, at most ``timeout`` seconds (then TimeoutError), counted as a waiting stream."""
        self._streams_waiting = self.__dict__.get("_streams_waiting", 0) + 1
        try:
            await asyncio.wait_for(wake.wait(), timeout=timeout)
        finally:
            self._streams_waiting -= 1

    def _note_reconnect(self, how: str) -> None:
        counts = self.__dict__.setdefault("_reconnects", {})
        counts[how] = counts.get(how, 0) + 1

    def _lively_reason(self, attr: str = "") -> str | None:
        """Why closed streams resubscribe at once now, or None while parked and quiet (see _streams_lively)."""
        now = time.monotonic()
        if now - getattr(self, "_last_command_at", float("-inf")) < STREAM_PARKED_RESUBSCRIBE_SECONDS:
            return "command in the last 5 min"
        if now < getattr(self, "_post_trip_until", 0.0):
            return "trip ended in the last 5 min"
        if now < getattr(self, "_awake_until", 0.0):
            return "activity in the last 3 min"
        data = self.data
        if data is None:
            return "no data yet"
        if car_awake(data.availability):
            return "car awake"
        if poll_is_active(data, charging_counts=False):
            return "climate or driving"
        if (not attr or attr in _CHARGING_STREAMS) and poll_is_active(data):
            return "charging"
        return None

    def stream_pacing(self) -> dict[str, Any]:
        """For diagnostics, as Volvo C3 reports it: why streams resubscribe when they do. ``reconnects`` counts each
        decision after the server closed a stream; ``wakes`` counts what cut a parked wait short."""
        last = getattr(self, "_last_wake", None)
        return {
            "lively_now": self._lively_reason(),
            "reconnects": dict(sorted(getattr(self, "_reconnects", {}).items())),
            "wakes": dict(sorted(getattr(self, "_wakes", {}).items())),
            "last_wake": (
                {"reason": last[0], "at": datetime.fromtimestamp(last[1], tz=timezone.utc).isoformat()}
                if last else None
            ),
        }

    def _streams_lively(self, attr: str = "") -> bool:
        """Resubscribe closed streams at once: climate or driving, the car in use or just active, a trip just
        ended, or a command in the last STREAM_PARKED_RESUBSCRIBE_SECONDS. Charging alone only for the battery,
        charging error and climate streams (_CHARGING_STREAMS)."""
        now = time.monotonic()
        if now - getattr(self, "_last_command_at", float("-inf")) < STREAM_PARKED_RESUBSCRIBE_SECONDS:
            return True
        if now < getattr(self, "_awake_until", 0.0) or now < getattr(self, "_post_trip_until", 0.0):
            return True
        data = self.data
        if data is None or poll_is_active(data, charging_counts=False) or car_awake(data.availability):
            return True
        return (not attr or attr in _CHARGING_STREAMS) and poll_is_active(data)

    def _driving(self) -> bool:
        return bool(in_use(getattr(self.data, "availability", None)))

    async def _wait_until_trip_ends(self) -> None:
        """Hold a _DRIVING_PAUSED_STREAMS stream while the car is driven; the trip ending wakes it."""
        while self._driving():
            wake = self.__dict__.get("_stream_wake")
            if wake is None:
                wake = self._stream_wake = asyncio.Event()
            wake.clear()  # while driving every stream resubscribes at once, so no parked wait is cut short here
            try:
                # Not _wait_for_wake: nearly every reading while driving ends this wait, and the stream is held, not
                # parked, so it isn't a wake to count or log.
                await asyncio.wait_for(wake.wait(), timeout=_DRIVING_RECHECK_SECONDS)
            except TimeoutError:
                pass
            await asyncio.sleep(0)

    async def _tracked_error_stream(self, stream_factory: Callable[[], Any]):
        """The charging error stream, noting while it is open (for diagnostics)."""
        self._errors_connected = True
        try:
            async for value in stream_factory():
                yield value
        finally:
            self._errors_connected = False

    def charging_error_listener(self) -> dict[str, Any]:
        """For diagnostics: is the charging error stream open, and why (see _errors_matter)."""
        if time.monotonic() - getattr(self, "_last_command_at", float("-inf")) < _ERRORS_LISTEN_SECONDS:
            reason = "after a command"
        elif self._errors_matter():
            reason = "just plugged in"
        else:
            reason = "waiting: no plug-in or command in the last 5 min"
        return {"listening": bool(getattr(self, "_errors_connected", False)), "reason": reason}

    @staticmethod
    def _plugged_in_data(data: Any) -> bool:
        battery = getattr(data, "battery", None)
        return battery is not None and (
            bool(getattr(battery, "is_charging", False))
            or getattr(getattr(battery, "charger_connection_status", None), "name", "") == "CONNECTED"
        )

    def _errors_matter(self) -> bool:
        """Listen for charging errors only just after plugging in or a command."""
        if time.monotonic() - getattr(self, "_last_command_at", float("-inf")) < _ERRORS_LISTEN_SECONDS:
            return True
        return time.monotonic() - getattr(self, "_plugged_in_at", float("-inf")) < _ERRORS_LISTEN_SECONDS

    async def _wait_until_errors_matter(self) -> None:
        """Wait until charging errors matter, re-checked on every wake and every _ERRORS_RECHECK_SECONDS.

        It has its own event, cleared before each wait. The streams' shared one stays set until a stream next
        resubscribes, up to 2 minutes, and waiting on an event that is already set returns at once: until 0.7.3b4 this
        loop then kept a processor core busy, mostly in the 5 minutes after a trip.
        """
        wake = self.__dict__.setdefault("_errors_wake", asyncio.Event())
        while True:
            wake.clear()  # before the check, so a wake after it isn't lost
            if self._errors_matter():
                return
            try:
                await asyncio.wait_for(wake.wait(), timeout=_ERRORS_RECHECK_SECONDS)
            except TimeoutError:
                pass

    async def _resubscribe_pause(self, wait: float, attr: str = "") -> None:
        """Wait before resubscribing a stream the server closed: ``wait`` while something is happening; while
        parked, the lookout (doors and locks) after STREAM_LOOKOUT_RESUBSCRIBE_SECONDS and the rest up to their
        _PARKED_WAITS (cut short as soon as something happens). Charging counts as parked for all but
        _CHARGING_STREAMS."""
        wake = self.__dict__.get("_stream_wake")
        if wake is None:
            wake = self._stream_wake = asyncio.Event()
        if attr in _DRIVING_PAUSED_STREAMS and self._driving():
            self._note_reconnect("held while driving")
            await self._wait_until_trip_ends()
            return
        wake.clear()
        if self._streams_lively(attr):
            self._note_reconnect(f"at once: {self._lively_reason(attr) or 'active'}")
            if wait > 0:
                await asyncio.sleep(wait)
            return
        if attr in _LOOKOUT_STREAMS:
            self._note_reconnect("lookout wait")
            await asyncio.sleep(max(wait, STREAM_LOOKOUT_RESUBSCRIBE_SECONDS))
            return
        parked = _PARKED_WAITS.get(attr, STREAM_PARKED_RESUBSCRIBE_SECONDS)
        try:
            await self._wait_for_wake(wake, max(wait, parked))
        except TimeoutError:
            self._note_reconnect(f"parked wait ({f'{parked / 60:.0f} min' if parked >= 60 else f'{parked:.0f} s'})")
        else:
            last = getattr(self, "_last_wake", None)
            self._note_reconnect(f"parked wait cut short: {last[0] if last else '?'}")

    def _stream_running(self, attr: str) -> bool:
        task = self._stream_tasks.get(attr)
        return task is not None and not task.done()

    async def _restart_dead_streams(self) -> None:
        """Restart streams that gave up or went silent, after a poll proves connectivity."""
        if not getattr(self, "_live_updates", True):
            return
        stale_after = (
            self._idle_interval * _STREAM_STALE_POLL_INTERVALS  # the idle interval, not the shortened one
            if getattr(self, "_idle_interval", None)
            else None
        )
        now = time.monotonic()
        for attr, method_name in self._STREAMS.items():
            if attr in self._unsupported_streams:
                continue
            task = self._stream_tasks.get(attr)
            if task is not None and not task.done():
                last_data = self._stream_last_data.get(attr)
                open_since = self.__dict__.get("_stream_open_since", {}).get(attr)
                # Held while driving or waiting to resubscribe: nothing is open, so silence is expected.
                if open_since is None:
                    continue
                # A task that has never yielded may just be a slow first message;
                # only resubscribe when a previously working stream went quiet.
                if attr in _QUIET_STREAMS or stale_after is None or last_data is None:
                    continue
                if now - max(last_data, open_since) < stale_after:  # a stream just reopened gets its own time
                    continue
                _LOGGER.warning(
                    "Live %s stream for %s delivered nothing for %.0fs, resubscribing",
                    attr, vin_tail(self.vehicle.vin), now - last_data,
                )
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                self._stream_last_data.pop(attr, None)
            method = getattr(self.vehicle, method_name, None)
            if method is None:
                continue
            self._stream_tasks[attr] = asyncio.create_task(
                self._async_run_stream(attr, method),
                name=f"polestar-{self.vehicle.vin}-{attr}-stream",
            )

    async def async_shutdown(self) -> None:
        """Cancel any running stream tasks."""
        if self._remove_invocation_listener is not None:
            self._remove_invocation_listener()
            self._remove_invocation_listener = None
        cancel_follow_ups = getattr(self.vehicle, "cancel_invocation_follow_ups", None)
        if cancel_follow_ups is not None:
            await cancel_follow_ups()
        if self._availability_task is not None:
            self._availability_task.cancel()
            await asyncio.gather(self._availability_task, return_exceptions=True)
            self._availability_task = None
        for task in self._stream_tasks.values():
            task.cancel()
        if self._stream_tasks:
            await asyncio.gather(*self._stream_tasks.values(), return_exceptions=True)
        self._stream_tasks.clear()
        self._stream_last_data.clear()
        self._unsupported_streams.clear()
        await super().async_shutdown()

    async def _async_run_stream(
        self,
        attr: str,
        stream_factory: Callable[[], Awaitable[Any] | Any],
    ) -> None:
        """Run a single long-lived stream and merge updates into coordinator state."""
        consecutive_failures = 0
        while True:
            if attr == "charging_error":
                await self._wait_until_errors_matter()
            subscribed_at = time.monotonic()
            self._event("%s stream: subscribing", attr, keep=self._stream_log().opened(attr))
            open_since = self.__dict__.setdefault("_stream_open_since", {})
            open_since[attr] = subscribed_at
            try:
                received = False
                in_this_subscription = 0
                async for value in (
                    self._tracked_error_stream(stream_factory) if attr == "charging_error" else stream_factory()
                ):
                    received = True
                    in_this_subscription += 1
                    counts = self.__dict__.setdefault("stream_counts", {})
                    attr_counts = counts.setdefault(attr, {"readings": 0, "pushed_updates": 0})
                    attr_counts["readings"] += 1
                    if in_this_subscription >= 2:  # the first is the current state; later ones are pushes
                        attr_counts["pushed_updates"] += 1
                    consecutive_failures = 0
                    self._stream_last_data[attr] = time.monotonic()
                    self.__dict__.setdefault("stream_last_data_at", {})[attr] = time.time()
                    current = self.data or PolestarVehicleData()
                    merged_value = self._merge_partial_update(attr, getattr(current, attr), value)
                    self._streamed_attrs.add(attr)
                    changed = self._async_apply_values({attr: merged_value}, self.next_fetch_generation())
                    if attr == "availability":
                        # The first is only the state on subscribing; a change is recorded as "usage mode changed".
                        self._event("%s stream: %s%s", attr, self._describe_availability(value),
                                    "" if in_this_subscription == 1 else " (pushed)", keep=in_this_subscription >= 2)
                    elif changed or in_this_subscription >= 2:
                        # A push that changes nothing only goes to the debug log; ``pushed_updates`` counts it.
                        self._event("%s stream: %s", attr,
                                    ("pushed a change" if changed else "pushed, no change")
                                    if in_this_subscription >= 2 else "current state changed", keep=changed)
                    if changed and not (attr == "climate" and _only_countdown_changed(current.climate, merged_value)):
                        self._note_activity(attr)
                open_since.pop(attr, None)  # closed; the waits below aren't silence
                self.__dict__.setdefault("stream_last_session", {})[attr] = time.monotonic() - subscribed_at
                self.__dict__.setdefault("stream_subscriptions", {})[attr] = (
                    self.__dict__.get("stream_subscriptions", {}).get(attr, 0) + 1
                )
                lasted = time.monotonic() - subscribed_at
                self._event("%s stream: closed after %.0f s, %d message(s)", attr, lasted, in_this_subscription,
                            keep=self._stream_log().closed(attr, lasted))
                if received:
                    # Server closed a subscription after delivering data (normal
                    # GOAWAY behaviour, about every 2 minutes) — resubscribe, but never sooner than the
                    # floor after the last subscribe, so a server that closes
                    # after every message cannot turn this into a request loop.
                    # While the car is parked, wait longer (_resubscribe_pause).
                    wait = STREAM_MIN_RESUBSCRIBE_INTERVAL - (time.monotonic() - subscribed_at)
                    await self._resubscribe_pause(max(0.0, wait), attr)
                    continue
                if attr in _QUIET_STREAMS and time.monotonic() - subscribed_at >= STREAM_MIN_RESUBSCRIBE_INTERVAL:
                    # A silent stream the server closed after a while: nothing went wrong, resubscribe.
                    consecutive_failures = 0
                    if attr != "charging_error":  # that one resubscribes at once while errors matter
                        await self._resubscribe_pause(0.0, attr)
                    continue
                # Ended without an error and without a single message: back off,
                # otherwise this becomes an unbounded reconnect loop.
                consecutive_failures += 1
                delay = self._stream_retry_delay(
                    attr, consecutive_failures, RuntimeError("stream closed without data")
                )
                if delay is None:
                    return
                await asyncio.sleep(delay)
            except asyncio.CancelledError:
                open_since.pop(attr, None)
                raise
            except (AuthError, AuthUnavailableError) as err:
                open_since.pop(attr, None)
                _LOGGER.warning("Live %s stream auth failure for %s: %s", attr, vin_tail(self.vehicle.vin), err)
                await asyncio.sleep(STREAM_RETRY_DELAY)
            except GRPCError as err:
                open_since.pop(attr, None)
                if err.status == GrpcStatus.UNIMPLEMENTED:
                    self._event("%s stream: not supported, stopping", attr)
                    self._unsupported_streams.add(attr)
                    return
                if err.status == GrpcStatus.RESOURCE_EXHAUSTED:
                    # "Too many requests": pause everything, and don't count it towards giving up on the stream.
                    self._rate_limit().hit()
                    self._stream_log().failed(attr)
                    pause = max(self._rate_limit().remaining(), STREAM_RETRY_DELAY)
                    self._event("%s stream: too many requests, waiting %.0f s", attr, pause)
                    await asyncio.sleep(pause)
                    continue
                consecutive_failures += 1
                delay = self._stream_retry_delay(attr, consecutive_failures, err)
                if delay is None:
                    return
                await asyncio.sleep(delay)
            except Exception as err:  # noqa: BLE001
                open_since.pop(attr, None)
                consecutive_failures += 1
                delay = self._stream_retry_delay(attr, consecutive_failures, err)
                if delay is None:
                    return
                await asyncio.sleep(delay)

    def _stream_retry_delay(self, attr: str, failures: int, err: Exception) -> float | None:
        """Return the backoff delay in seconds, or None to stop retrying."""
        status = getattr(getattr(err, "status", None), "name", None)
        self._stream_log().failed(attr)
        self._event("%s stream: failed (%s), attempt %d", attr, status or type(err).__name__, failures)
        if failures >= STREAM_MAX_RETRIES:
            _LOGGER.warning(
                "Live %s stream for %s failed %d times in a row, giving up — "
                "data will still update via polling. "
                "Reload the integration to restart streams",
                attr, vin_tail(self.vehicle.vin), failures,
            )
            return None
        delay = min(STREAM_RETRY_DELAY * (2 ** (failures - 1)), 600)
        _LOGGER.debug("Live %s stream failed for %s (attempt %d): %s — retrying in %ds",
                       attr, vin_tail(self.vehicle.vin), failures, err, delay)
        return delay

    @staticmethod
    def _merge_partial_update(attr: str, previous: Any, result: Any) -> Any:
        """Merge backend partial updates for attrs that are not full snapshots."""
        if result is None:
            return None
        if attr == "exterior" and previous is not None:
            return result.merge(previous)
        if attr == "odometer" and previous is not None:
            # odometer_meters is TOTAL_INCREASING; an out-of-order snapshot from the poll
            # racing the stream would otherwise read as a counter reset in HA statistics.
            # Compare the reading itself rather than a timestamp: a single skewed
            # backend clock would pin the odometer forever, a lower reading cannot.
            if result.odometer_meters < previous.odometer_meters:
                return previous
        return result

    async def async_refresh_after_command(self, *attrs: str) -> None:
        """Refresh after a command, allowing backend state to settle first.

        Stops as soon as any of the attributes differs from what it was when
        the command was issued — the car has reported back, by this refresh or
        by a stream in the meantime. If nothing changes, the whole schedule
        runs as the fallback. A new timestamp alone is not a difference.
        """
        refresh_attrs = tuple(dict.fromkeys(attrs))
        previous = self.data or PolestarVehicleData()
        before = {attr: getattr(previous, attr) for attr in refresh_attrs}

        def _confirmed() -> bool:
            current = self.data or PolestarVehicleData()
            return any(
                _without_timestamp(getattr(current, attr)) != _without_timestamp(value) for attr, value in before.items()
            )

        if refresh_attrs and all(self._stream_running(attr) for attr in refresh_attrs):
            delays = _STREAMED_POST_COMMAND_REFRESH_DELAYS
        else:
            delays = _POST_COMMAND_REFRESH_DELAYS
        for delay in delays:
            await asyncio.sleep(delay)
            if _confirmed():
                return
            try:
                if refresh_attrs:
                    await self.async_request_attrs_refresh(*refresh_attrs)
                else:
                    await self.async_request_refresh()
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug(
                    "Delayed refresh failed after command for %s (%s): %s",
                    vin_tail(self.vehicle.vin),
                    ",".join(refresh_attrs) if refresh_attrs else "full",
                    err,
                )
            if _confirmed():
                return

    async def async_start_climate(
        self,
        *,
        temperature: float | None = None,
        front_left_seat: HeatingIntensity | None = None,
        front_right_seat: HeatingIntensity | None = None,
        rear_left_seat: HeatingIntensity | None = None,
        rear_right_seat: HeatingIntensity | None = None,
        steering_wheel: HeatingIntensity | None = None,
        only_if_off: bool = False,
    ) -> Any:
        """Start climate using command preferences unless explicit values are provided.

        With *only_if_off* (the climate switch) nothing is sent while the car reports the climate starting or
        running. Returns COMMAND_SKIPPED when nothing was sent.
        """
        running = self.is_climate_running or _climate_starting_or_running(self._climate())
        if only_if_off and running and not self.undone_by("start_climate", "stop_climate"):
            return self.skip_in_state("Start climate command failed", "running the climate")
        prefs = self.climate_preferences
        values = {
            "temperature": prefs.target_temperature if temperature is None else temperature,
            "front_left_seat": prefs.front_left_seat if front_left_seat is None else front_left_seat,
            "front_right_seat": prefs.front_right_seat if front_right_seat is None else front_right_seat,
            "rear_left_seat": prefs.rear_left_seat if rear_left_seat is None else rear_left_seat,
            "rear_right_seat": prefs.rear_right_seat if rear_right_seat is None else rear_right_seat,
            "steering_wheel": prefs.steering_wheel if steering_wheel is None else steering_wheel,
        }
        if self._skip_repeat(_start_climate_key(values), "Start climate command failed"):
            return COMMAND_SKIPPED
        flight = self._starts_in_flight()
        stops = flight.stops
        response = await self._async_send_climate_start(values)
        if flight.stops != stops:  # a stop was asked for while this was being sent: it stands
            self._schedule_background_refresh("climate")
            return response
        self._climate_started_at = time.monotonic()
        self._early_stop_at = None  # a new start overrides an earlier stop
        self._last_started_values = values
        self._schedule_background_refresh("climate")
        # Just after a stop, "running" may be the reading from before it, and the car can drop a start sent this soon.
        if _climate_starting_or_running(self._climate()) and not self.command_guard.sent_lately("stop_climate"):
            self._start_watch().end()  # new settings for a running climate: nothing to wait for
        else:
            self._follow_climate_start(values)
        return response

    async def _async_send_climate_start(self, values: dict[str, Any]) -> Any:
        """Send the start command, raising when it is refused."""
        key = _start_climate_key(values)
        self.command_guard.start(key)
        worked = False
        try:
            with self._starts_in_flight().sending():
                response = await self._async_run_command(
                    lambda: self.vehicle.start_climate(**values),
                    error_message="Start climate command failed",
                    timeout=30,
                    capability=None,
                    require_online=True,
                )
            worked = True
        finally:
            self.command_guard.finish(key, worked)
        return response

    def _starts_in_flight(self) -> StartsInFlight:
        return self.__dict__.setdefault("_starts", StartsInFlight())

    def _start_watch(self) -> ClimateStartWatch:
        return self.__dict__.setdefault("_climate_start", ClimateStartWatch())

    def _follow_climate_start(self, values: dict[str, Any]) -> None:
        """Send the start once more if the car doesn't begin it, and report it if that doesn't help."""
        watch = self._start_watch()
        start = watch.begin()

        async def resend() -> bool:
            self._event("climate start not acted on: sending it again")
            _LOGGER.info("Polestar %s took the climate start but didn't begin; sending it again", vin_tail(self.vehicle.vin))
            try:
                await self._async_send_climate_start(values)
            except Exception as err:  # noqa: BLE001 - Last command shows why
                _LOGGER.warning("Polestar %s: sending the climate start again failed: %s", vin_tail(self.vehicle.vin), err)
                return False
            if watch.following(start):  # not stopped, or begun, while it was being sent
                self._climate_started_at = time.monotonic()
                self._schedule_background_refresh("climate")
            return True

        def failed() -> None:
            self._event("climate start not acted on after a second try")
            self._climate_started_at = None
            errors = [str(getattr(e, "name", e)).lower() for e in getattr(self._climate(), "errors", None) or ()]
            self._report_command_failure("ClimatizationStart", never_started_reason(errors))

        self._start_background_task(
            watch.follow(start, still_off=self._async_climate_still_off, resend=resend, failed=failed),
            name=f"polestar-{self.vehicle.vin}-climate-start-check",
        )

    async def _async_climate_still_off(self) -> bool:
        """Read the climate now: True only when that reading says off and nobody is using the car."""
        before = self._fetch_times().get("climate")
        try:
            await self.async_request_attrs_refresh("climate")
        except Exception as err:  # noqa: BLE001 - the next poll reports it
            _LOGGER.debug("Reading the climate after a start failed: %s", err)
            return False
        if self._fetch_times().get("climate") == before:
            return False
        return _climate_known_off(self._climate()) and not car_awake(getattr(self.data, "availability", None))

    @property
    def is_climate_running(self) -> bool:
        """True while the climate is running, or a start was just sent and the car has not reported it yet."""
        climate = self.data.climate if self.data else None
        if climate is not None and climate.is_active:
            return True
        return self._climate_started_at is not None and time.monotonic() - self._climate_started_at < _CLIMATE_START_LAG

    async def async_update_running_climate(self, changed: str) -> None:
        """Apply a changed seat, steering wheel or temperature setting to a running climate.

        Like the Polestar app, this re-sends the start command, which also restarts the
        car's 30 minute timer. Only the setting named by *changed* takes its value from
        the stored preferences; everything else keeps what the car reports (or, just
        after a start the car has not reported yet, what that start sent), so settings
        made in the app are not undone. Does nothing when the climate is not running.
        """
        if not self.is_climate_running:
            return
        prefs = self.climate_preferences
        values: dict[str, Any] = {
            "temperature": prefs.target_temperature,
            "front_left_seat": prefs.front_left_seat,
            "front_right_seat": prefs.front_right_seat,
            "rear_left_seat": prefs.rear_left_seat,
            "rear_right_seat": prefs.rear_right_seat,
            "steering_wheel": prefs.steering_wheel,
        }
        climate = self.data.climate if self.data else None
        if climate is not None and climate.is_active:
            current = {
                "temperature": climate.target_temperature_celsius,
                "front_left_seat": climate.front_left_seat,
                "front_right_seat": climate.front_right_seat,
                "rear_left_seat": climate.rear_left_seat,
                "rear_right_seat": climate.rear_right_seat,
                "steering_wheel": climate.steering_wheel,
            }
            current = {key: value for key, value in current.items() if value is not None}
        else:
            current = dict(self._last_started_values)
        for key, value in current.items():
            if key != changed:
                values[key] = value
        await self.async_start_climate(**values)

    async def async_stop_climate(self, *, only_if_on: bool = False, repeat_ok: bool = False) -> Any:
        """Stop climate and refresh state.

        A stop that lands before the car has begun a start sent moments ago, or while it is starting, is remembered
        and sent again if the climate goes on to start or run (see ``_EARLY_STOP_WATCH``).

        With *only_if_on* (the climate switch) nothing is sent while the car reports the climate off and no start
        was sent in the last _CLIMATE_START_LAG. *repeat_ok* sends it even just after another stop (the re-send
        above). Returns COMMAND_SKIPPED when nothing was sent.
        """
        self._start_watch().end()
        if not repeat_ok:
            flight = self._starts_in_flight()
            flight.stops += 1
            if flight.pending:  # not answered yet: count it as sent, so this stop goes out and is watched
                self._climate_started_at = time.monotonic()
        climate = self._climate()
        if only_if_on and _climate_known_off(climate) and not self.is_climate_running:
            return self.skip_in_state("Stop climate command failed", "off")
        key = "stop_climate"
        if not repeat_ok and self._skip_repeat(key, "Stop climate command failed"):
            return COMMAND_SKIPPED
        starting = _climate_starting(climate)
        early = starting or self._climate_start_not_begun()
        flight = self._starts_in_flight()
        starts = flight.starts
        self.command_guard.start(key)
        worked = False
        try:
            response = await self._async_run_command(
                self.vehicle.stop_climate,
                error_message="Stop climate command failed",
                timeout=30,
                capability=None,
                require_online=True,
            )
            worked = True
        finally:
            self.command_guard.finish(key, worked)
        if flight.starts != starts:  # a start was asked for while this was being sent: it stands
            self._schedule_background_refresh("climate")
            return response
        self._climate_started_at = None
        if not repeat_ok:  # a stop sent again leaves the watch as _check_early_stop set it
            self._early_stop_at = time.monotonic() if early else None
            self._early_stop_seen_starting = starting
            self._check_early_stop(self._climate())  # the car may have reported while the stop was being sent
        self._schedule_background_refresh("climate")
        return response

    def _climate(self) -> ClimatizationInfo | None:
        return self.data.climate if self.data else None

    def _climate_start_not_begun(self) -> bool:
        """A start was sent within the start lag and the car has not yet reported it starting or running."""
        started = self._climate_started_at
        if started is None or time.monotonic() - started >= _CLIMATE_START_LAG:
            return False
        climate = self.data.climate if self.data else None
        return not _climate_starting_or_running(climate)

    def _reread_timers_after_timer_climate(self, before: PolestarVehicleData, after: PolestarVehicleData) -> bool:
        """Read the climate timers again when a climate a timer started has ended, while a one-off timer is on.

        The car switches a one-off timer off once it has run; without this its switch and calendar showed it on
        until the next timer read (up to 30 minutes). Returns whether a read was scheduled.
        """
        if not self.climate_timers:
            return False
        was, now = before.climate, after.climate
        if was is None or now is None or not was.is_active or now.is_active:
            return False
        if was.request_type != ClimatizationRequestType.TIMER:
            return False
        if not any(timer.activated and not timer.repeat for timer in after.climate_timers or ()):
            return False
        self._schedule_background_refresh("climate_timers")
        return True

    def _check_early_stop(self, climate: ClimatizationInfo | None) -> bool:
        """After an early stop: send it again when the car reports the climate starting, and again when it reports
        it running (once each). Returns whether it was re-sent."""
        at = self.__dict__.get("_early_stop_at")
        if at is None:
            return False
        if time.monotonic() - at > _EARLY_STOP_WATCH:
            self._early_stop_at = None
            return False
        seen_starting = self.__dict__.get("_early_stop_seen_starting", False)
        if not _climate_starting_or_running(climate):
            if seen_starting and _climate_known_off(climate):
                self._early_stop_at = None  # the stop worked: a later start is someone else's
            return False
        if _climate_starting(climate):
            if seen_starting:
                return False
            self._early_stop_seen_starting = True
        else:
            self._early_stop_at = None
        _LOGGER.info(
            "Polestar %s started climate after it was asked to stop; sending the stop again", vin_tail(self.vehicle.vin)
        )
        self._schedule_resend_stop()
        return True

    def _schedule_resend_stop(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self._async_resend_stop(), name=f"polestar-{self.vehicle.vin}-climate-stop-again"
        )

    async def _async_resend_stop(self) -> None:
        try:
            await self.async_stop_climate(repeat_ok=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Polestar %s: sending the climate stop again failed: %s", vin_tail(self.vehicle.vin), err)

    @property
    def target_soc_setting_type(self) -> ChargeTargetLevelSettingType | None:
        """The car's currently active target SoC mode, or None if unknown."""
        if self.data is None or self.data.target_soc is None:
            return None
        setting_type = self.data.target_soc.setting_type
        if setting_type == ChargeTargetLevelSettingType.UNSPECIFIED:
            return None
        return setting_type

    async def async_set_target_soc(self, level: int) -> TargetSocResponse:
        """Set the target SoC level, keeping the car's current mode.

        Never switches mode implicitly — in DAILY/LONG_TRIP the car ignores the
        level and keeps its preset, so this won't override the app's config.
        Use async_set_target_soc_mode to switch mode explicitly.
        """
        mode = self.target_soc_setting_type or ChargeTargetLevelSettingType.CUSTOM
        if mode != ChargeTargetLevelSettingType.CUSTOM:
            # The car ignores a custom level in daily/long-trip mode (it charges to
            # a fixed preset). Tell the user instead of silently snapping back.
            raise HomeAssistantError(
                f"Target SoC is in {mode.name.lower().replace('_', ' ')} mode, which "
                "charges to a fixed preset and ignores a specific level. Set the "
                "'Target SOC mode' select to Custom to choose a specific level."
            )
        response = await self.async_run_command(
            lambda: self.vehicle.set_target_soc(level, mode),
            error_message="Set target SOC command failed",
            repeat_key=("set_target_soc", level, mode),
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("target_soc")
        return response

    async def async_set_target_soc_mode(
        self, mode: ChargeTargetLevelSettingType
    ) -> TargetSocResponse:
        """Explicitly switch the car's target SoC mode (daily/long_trip/custom)."""
        level = (
            self.data.target_soc.target_level
            if self.data and self.data.target_soc
            else 0
        )
        response = await self.async_run_command(
            lambda: self.vehicle.set_target_soc(level, mode),
            error_message="Set target SOC mode command failed",
            repeat_key=("set_target_soc", level, mode),
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("target_soc")
        return response

    async def async_set_amp_limit(self, amperage: int) -> AmpLimitResponse:
        """Set the charging amperage limit."""
        response = await self.async_run_command(
            lambda: self.vehicle.set_amp_limit(amperage),
            error_message="Set amp limit command failed",
            repeat_key=("set_amp_limit", amperage),
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("amp_limit")
        return response

    async def async_lock_reduced_alarm(self) -> None:
        """Lock the car with the reduced alarm level (the cabin sensors stay off, for example with a pet inside)."""
        response = await self.async_run_command(
            lambda: self.vehicle.lock(alarm_level=LockAlarmLevel.REDUCED),
            error_message="Lock with reduced alarm failed",
            capability="lock_reduced_alarm",
        )
        if response is not COMMAND_SKIPPED:
            self.async_refresh_exterior_after_command()

    async def async_start_precleaning(self) -> None:
        """Start air purification (the backend calls it pre-cleaning)."""
        response = await self.async_run_command(
            self.vehicle.start_precleaning,
            error_message="Start air purification command failed",
            capability="precleaning",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("precleaning")

    async def async_stop_precleaning(self) -> None:
        """Stop air purification (the backend calls it pre-cleaning)."""
        response = await self.async_run_command(
            self.vehicle.stop_precleaning,
            error_message="Stop air purification command failed",
            capability="precleaning",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("precleaning")

    async def async_start_battery_preconditioning(self) -> None:
        """Start manual battery preconditioning for fast charging."""
        response = await self.async_run_command(
            self.vehicle.start_battery_preconditioning,
            error_message="Start battery preconditioning command failed",
            capability="battery_preconditioning",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("battery")

    async def async_stop_battery_preconditioning(self) -> None:
        response = await self.async_run_command(
            self.vehicle.stop_battery_preconditioning,
            error_message="Stop battery preconditioning command failed",
            capability="battery_preconditioning",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("battery")

    async def async_start_charging(self) -> int:
        """Start immediate charging."""
        battery = self.data.battery if self.data else None
        if battery is not None and not battery.is_plugged_in:
            raise HomeAssistantError("The car is not plugged in, so it cannot start charging. Nothing was sent.")
        if battery is not None and battery.is_charging and not self.undone_by(
            "Start charging command failed", "Stop charging command failed"
        ):
            return self.skip_in_state("Start charging command failed", "charging")
        response = await self.async_run_command(
            self.vehicle.start_charging,
            error_message="Start charging command failed",
            capability="charging",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("battery", "charge_now")
        return response

    async def async_stop_charging(self) -> int:
        """Stop charging. Nothing is sent while the car is unplugged."""
        battery = self.data.battery if self.data else None
        if battery is not None and _known_unplugged(battery):
            return self.skip_in_state("Stop charging command failed", "unplugged")
        response = await self.async_run_command(
            self.vehicle.stop_charging,
            error_message="Stop charging command failed",
            capability="charging",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("battery", "charge_now")
        return response

    async def async_open_windows(self) -> Any:
        """Open all windows."""
        response = await self.async_run_command(
            self.vehicle.open_windows,
            error_message="Open windows command failed",
            capability="open_windows",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("exterior")
        return response

    async def async_close_windows(self) -> Any:
        """Close all windows."""
        response = await self.async_run_command(
            self.vehicle.close_windows,
            error_message="Close windows command failed",
            capability="close_windows",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("exterior")
        return response

    async def async_open_tailgate(self) -> Any:
        """Open a power tailgate."""
        self._tailgate_request = (True, self._tailgate_open_status())
        response = await self.async_run_command(
            self.vehicle.open_tailgate,
            error_message="Open tailgate command failed",
            capability="tailgate_control",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("exterior")
        return response

    async def async_close_tailgate(self) -> Any:
        """Close a power tailgate."""
        self._tailgate_request = (False, self._tailgate_open_status())
        response = await self.async_run_command(
            self.vehicle.close_tailgate,
            error_message="Close tailgate command failed",
            capability="tailgate_control",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("exterior")
        return response

    async def async_unlock_trunk(self) -> Any:
        """Unlock the trunk."""
        response = await self.async_run_command(
            self.vehicle.unlock_trunk,
            error_message="Unlock trunk command failed",
            capability="unlock_trunk",
        )
        if response is not COMMAND_SKIPPED:
            self._schedule_background_refresh("exterior")
        return response

    def restore_installed_version_cache(self, version: str) -> None:
        """Restore the installed OTA version cache from HA state."""
        self._installed_version_cache = version

    async def async_set_charge_timer(
        self,
        *,
        start: dt_time | None = None,
        stop: dt_time | None = None,
        activated: bool | None = None,
    ) -> ChargeTimerResponse:
        """Set the global charge timer while preserving unspecified fields.

        The command carries the whole schedule, so until the car's own has been read both times must be given.
        """
        def _daily(t: dt_time) -> DailyTime:
            return DailyTime(
                hour=t.hour,
                minute=t.minute,
                time_zone=TimeZoneOffset(offset_minutes=local_utc_offset_minutes()),
            )

        sent = sent_setting(self, "charge_timer", _schedule_key)
        async with sent.lock:
            reading = self.data.charge_timer.timer if self.data and self.data.charge_timer else None
            current_timer = sent.latest(reading)
            if current_timer is None:
                if start is None or stop is None:
                    raise HomeAssistantError(_CHARGE_TIMER_NOT_READ)
                current_timer = BatteryChargeTimer(activated=True)

            timer = BatteryChargeTimer(
                start=current_timer.start if start is None else _daily(start),
                stop=current_timer.stop if stop is None else _daily(stop),
                activated=current_timer.activated if activated is None else activated,
            )
            response = await self._async_run_command(
                lambda: self.vehicle.set_charge_timer(timer),
                error_message="Set charge timer command failed",
                timeout=30,
                capability=None,
                require_online=True,
            )
            sent.sent(timer, reading)
        self._schedule_background_refresh("charge_timer")
        return response

    async def async_clear_charge_timer(self) -> ChargeTimerResponse:
        """Disable the global charge timer."""
        return await self.async_set_charge_timer(activated=False)

    def _require_saved_charge_locations(self, location_id: str | None = None) -> None:
        """Refuse the charge location actions until the car has a saved location, and an id it doesn't have.

        The car record has no flag for charge locations (a Polestar 2's says 20 may be saved, but the app offers
        none), so a car that has given at least one saved location is the only sign it really supports them.
        Save the first one in the app.
        """
        saved = list(getattr(self.data, "charge_locations", None) or ()) if self.data is not None else []
        if not saved:
            raise HomeAssistantError(
                "This car has no saved charge locations. Save one in the Polestar app first; until then the car "
                "may not support them."
            )
        if location_id is not None and not any(loc.location_id == location_id for loc in saved):
            names = ", ".join(f"{loc.location_alias or '?'} ({loc.location_id})" for loc in saved)
            raise HomeAssistantError(f"This car has no saved charge location with id {location_id}. Saved: {names}.")

    async def async_create_charge_location(
        self,
        *,
        alias: str,
        amp_limit: int = 0,
        minimum_soc: int = 0,
        optimised_charging: bool = False,
    ) -> ChargeLocation | None:
        """Create a saved charge location at the car's current location."""
        self._require_saved_charge_locations()
        location = await self._async_change_charge_location(
            "Create charge location",
            lambda: self.vehicle.create_charge_location(
                alias=alias,
                amp_limit=amp_limit,
                minimum_soc=minimum_soc,
                optimised_charging=optimised_charging,
            ),
        )
        self._schedule_background_refresh("charge_locations", "current_charge_location")
        return location

    async def async_update_charge_location(
        self,
        *,
        location_id: str,
        alias: str | None = None,
        amp_limit: int | None = None,
        minimum_soc: int | None = None,
        optimised_charging: bool | None = None,
    ) -> None:
        """Update one or more charge location properties."""
        self._require_saved_charge_locations(location_id)
        changes = (
            (self.vehicle.update_charge_location_alias, alias),
            (self.vehicle.update_charge_location_amp_limit, amp_limit),
            (self.vehicle.update_charge_location_min_soc, minimum_soc),
            (self.vehicle.update_charge_location_optimised, optimised_charging),
        )
        try:
            for change, value in changes:
                if value is not None:
                    await self._async_change_charge_location(
                        "Update charge location", lambda change=change, value=value: change(location_id, value)
                    )
        finally:  # an earlier change may have been made before one was refused
            self._schedule_background_refresh("charge_locations", "current_charge_location")

    async def _async_change_charge_location(self, name: str, change: Callable[[], Awaitable[Any]]) -> Any:
        """Send one change to the saved charge locations; raises when it is refused. They are kept on the server, so
        the car needn't be online."""
        result: list[Any] = []

        async def send() -> None:
            result.append(await change())

        await self._async_run_command(
            send, error_message=f"{name} failed", timeout=30, capability=None, require_online=False
        )
        return result[0]

    async def async_delete_charge_location(self, location_id: str) -> None:
        """Delete a saved charge location."""
        self._require_saved_charge_locations(location_id)
        await self._async_change_charge_location(
            "Delete charge location", lambda: self.vehicle.delete_charge_location(location_id)
        )
        self._schedule_background_refresh("charge_locations", "current_charge_location")

    async def async_schedule_ota(self, relative_time: int = 0) -> Scheduler | None:
        """Schedule an OTA update using the currently advertised software id."""
        software_id = self._require_software_id()
        return await self._async_ota_command(
            "Schedule update", self.vehicle.schedule_ota(software_id, relative_time=relative_time)
        )

    async def async_install_ota_now(self) -> Scheduler | None:
        """Install the current OTA update immediately."""
        software_id = self._require_software_id()
        return await self._async_ota_command("Install update", self.vehicle.install_ota_now(software_id))

    async def async_cancel_ota(self) -> Scheduler | None:
        """Cancel any scheduled OTA update."""
        software_id = self._require_software_id()
        return await self._async_ota_command("Cancel scheduled update", self.vehicle.cancel_ota(software_id))

    async def _async_ota_command(self, name: str, command: Awaitable[Scheduler | None]) -> Scheduler | None:
        """Send a software update command and record it as the last command. A failure raises a readable error."""
        try:
            scheduler = await asyncio.wait_for(command, timeout=30)
        except Exception as err:
            message = f"{name} failed ({_error_words(err)})"
            self._record_command(name, "failed", message)
            if isinstance(err, TimeoutError):  # it may have worked all the same
                self._schedule_background_refresh("software", "ota_schedule")
            raise HomeAssistantError(message) from err
        self._record_command(name, "success")
        self._schedule_background_refresh("software", "ota_schedule")
        return scheduler

    async def async_delete_climate_timer(self, timer_id: str) -> None:
        """Delete a parking climate timer."""
        self._require_climate_timers("change")
        await self._record_timer_change("Delete climate timer", self.vehicle.delete_climate_timer(timer_id))
        self._pending_climate_timer = None
        self._schedule_background_refresh("climate_timers")

    async def _record_timer_change(self, name: str, change: Awaitable[int]) -> int:
        """Send a climate timer change and record it as the last command, as Volvo C3 does.

        The car answers a timer change with a status, not an invocation; a refusal raises.
        """
        try:
            status = await change
        except Exception as err:
            message = f"{name} failed ({_error_words(err)})"
            self._record_command(name, "failed", message)
            if isinstance(err, (NetworkError, TimeoutError)):  # it may have worked all the same
                self._schedule_background_refresh("climate_timers", "climate_timer_settings")
            raise HomeAssistantError(message) from err
        self._record_command(name, "success")
        return status

    def finished_climate_timers(self) -> frozenset[str]:
        """One-off timers that have run but still say they are on, until the car switches them off."""
        now = dt_util.now().astimezone(dt_util.DEFAULT_TIME_ZONE)
        self.one_off_timers.update(
            (
                OneOff(t.timer_id, t.ready_at_hour, t.ready_at_minute, frozenset(int(d) - 1 for d in t.weekdays if d))
                for t in (self.data.climate_timers if self.data else ())
                if t.activated and not t.repeat
            ),
            now,
        )
        return self.one_off_timers.finished(now)

    def has_read(self, attr: str) -> bool:
        """Whether ``attr`` has been read from the car since the integration started."""
        return attr in self._fetch_times()

    def climate_timer_in_slot(self, slot: int) -> ParkingClimateTimer | None:
        """The timer whose index is ``slot`` (0-based), if any.

        On a car with one timer this includes a change just sent that the timers read back don't show yet, so
        that the next change is made on top of it.
        """
        stored = climate_timer_in_slot(self.data, slot)
        pending = getattr(self, "_pending_climate_timer", None)
        if slot != 0 or pending is None:
            return stored
        timer, deadline = pending
        if time.monotonic() >= deadline or (stored is not None and same_climate_timer(stored, timer)):
            self._pending_climate_timer = None
            return stored
        if stored is not None and stored.timer_id:
            return replace(timer, timer_id=stored.timer_id)
        return timer

    def first_free_climate_timer_slot(self) -> int | None:
        """The first empty timer slot (0-based), where the car puts a new timer; None when all are in use."""
        for slot in range(getattr(self, "climate_timer_slots", _DEFAULT_CLIMATE_TIMER_SLOTS)):
            if self.climate_timer_in_slot(slot) is None:
                return slot
        return None

    def check_can_add_climate_timer(self) -> None:
        """Raise when this car can't take a new timer from Home Assistant (no timers, or the option is off)."""
        self._require_climate_timers("set")

    def _require_climate_timers(self, verb: str) -> None:
        if not self.has_climate_timers:
            raise HomeAssistantError("This car has no parking climate timers")
        if not self.climate_timers:
            raise HomeAssistantError(f"Turn on the Climate timers option (Configure) to {verb} climate timers")

    def check_climate_timer_allowed(self, timer: ParkingClimateTimer) -> None:
        """Raise when the car's record says it can't hold this timer (unknown = allowed)."""
        if not timer.weekdays:
            raise HomeAssistantError("A climate timer needs at least one day")
        if timer.repeat and getattr(self.vehicle, "supports_repeated_climate_timers", None) is False:
            raise HomeAssistantError("This car doesn't allow repeating climate timers")
        if not timer.repeat and getattr(self.vehicle, "supports_one_off_climate_timers", None) is False:
            raise HomeAssistantError("This car only allows repeating climate timers")

    async def async_set_climate_timer(self, timer: ParkingClimateTimer, *, name: str = "Set climate timer") -> int:
        """Create or update a parking climate timer (``name`` is what Last command shows)."""
        self._require_climate_timers("set")
        self.check_climate_timer_allowed(timer)
        status = await self._record_timer_change(name, self.vehicle.set_climate_timer(timer))
        if timer.activated:
            self.one_off_timers.forget(timer.timer_id)
        if getattr(self, "climate_timer_slots", None) == 1:
            sent = replace(timer, index=0, sync_status="pending")
            self._pending_climate_timer = (sent, time.monotonic() + _CLIMATE_TIMER_PENDING_TTL)
            self.async_update_listeners()
        self._schedule_background_refresh("climate_timers")
        return status

    async def async_edit_climate_timer(self, now: datetime, **changes: Any) -> None:
        """Change one thing about the timer of a car with one timer (see ``edited_climate_timer``).

        One at a time, so that quick successive changes (several days) don't overwrite each other.
        """
        async with self._climate_timer_lock:
            current = self.climate_timer_in_slot(0)
            one_off = getattr(self.vehicle, "supports_one_off_climate_timers", None)
            try:
                timer = edited_climate_timer(current, now, new_repeats=one_off is False, **changes)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            await self.async_set_climate_timer(
                timer, name="Set climate timer" if current is None else "Change climate timer"
            )

    async def async_change_climate_timer_settings(
        self, change: Callable[[ParkingClimateTimerSettings], ParkingClimateTimerSettings],
    ) -> int | None:
        """Change the settings every parking climate timer uses; does nothing until they have been read.

        The command carries all of them, so ``change`` is given the latest and returns them with its own change.
        """
        sent = sent_setting(self, "climate_timer_settings")
        async with sent.lock:
            reading = self.data.climate_timer_settings if self.data else None
            current = sent.latest(reading)
            if current is None:
                return None
            settings = change(current)
            # The timeout is there so that the next change doesn't wait for this one for ever.
            change_sent = asyncio.wait_for(self.vehicle.set_climate_timer_settings(settings), timeout=30)
            status = await self._record_timer_change("Set climate timer settings", change_sent)
            sent.sent(settings, reading)
        self._schedule_background_refresh("climate_timer_settings")
        return status

    def _require_software_id(self) -> str:
        """Return the software id from current state or raise a service-friendly error."""
        software = self.data.software if self.data else None
        if software and software.software_id:
            return software.software_id
        raise HomeAssistantError("No OTA software id is available for this vehicle")

    def _update_installed_version_cache(self, software: CarSoftwareInfo | None) -> None:
        """Track the best known installed version for OTA entity state.

        The car record (MyCars) reports what is installed, as the app's Garage screen does, so it comes first.
        OTA discovery's ``new_sw_version`` is the *offered* update; it is used only when the car record has no
        version and the install is reported done. (Kildahl e96711e, fixing upstream #43.)
        """
        installed = getattr(self.vehicle, "installed_software_version", None)
        if installed:
            self._installed_version_cache = installed
            return
        if software is None or not software.new_sw_version:
            return
        if software.state in {
            SoftwareState.UNKNOWN,
            SoftwareState.INSTALLATION_COMPLETED,
            SoftwareState.INSTALLATION_UNKNOWN,
        }:
            self._installed_version_cache = software.new_sw_version


def _schedule_key(timer: BatteryChargeTimer | None) -> tuple | None:
    """What makes two charging schedules the same: the times and on or off, not the sync status or time zone."""
    if timer is None:
        return None
    return (*((t.hour, t.minute) if t is not None else None for t in (timer.start, timer.stop)), timer.activated)


def _known_unplugged(battery: Battery) -> bool:
    """The car reports no charging cable (not an unknown connection status)."""
    return getattr(getattr(battery, "charger_connection_status", None), "name", "") == "DISCONNECTED"


def _without_timestamp(value: Any) -> Any:
    """A reading without the time it was made, which is new in every reply (battery, air purification)."""
    if is_dataclass(value) and getattr(value, "timestamp", None) is not None:
        return replace(value, timestamp=None)
    return value


def _start_climate_key(values: dict[str, Any]) -> tuple[Any, ...]:
    """What makes two climate starts the same command (see command_guard)."""
    return ("start_climate", tuple(sorted(values.items())))


def _climate_known_off(climate: ClimatizationInfo | None) -> bool:
    """The car reports the climate off: not starting or running, and the running status is known."""
    if climate is None or _climate_starting_or_running(climate):
        return False
    status = getattr(climate, "running_status", None)
    return status is not None and getattr(status, "name", "") not in ("UNDEFINED", "UNSPECIFIED")


def _climate_starting(climate: ClimatizationInfo | None) -> bool:
    """The car reports the climate starting ("start attempt"), not running yet."""
    if climate is None or climate.is_active:
        return False
    return getattr(climate, "running_status", None) == ClimatizationRunningStatus.START_ATTEMPT


def _climate_starting_or_running(climate: ClimatizationInfo | None) -> bool:
    """The car reports the climate starting ("start attempt") or running."""
    return climate is not None and (climate.is_active or _climate_starting(climate))
