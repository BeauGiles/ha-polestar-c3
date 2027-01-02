"""Charging models — target SoC, amp limit, charge timer, charge now, stop/resume."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from ..wire import ProtoMessage
from .common import ResponseStatus


# -- Target SoC --


class ChargeTargetLevelSettingType(IntEnum):
    UNSPECIFIED = 0
    DAILY = 1
    LONG_TRIP = 2
    CUSTOM = 3


@dataclass(frozen=True)
class SetTargetSocRequest(ProtoMessage, schema={
    1: "target_level",
    2: "setting_type",
}):
    target_level: int = 0
    setting_type: ChargeTargetLevelSettingType = ChargeTargetLevelSettingType.UNSPECIFIED


@dataclass(frozen=True)
class TargetSocResponse(ProtoMessage, schema={
    1: "response_status",
    2: "target_level",
}):
    response_status: ResponseStatus | None = None
    target_level: int = 0
    # The car's active mode, populated from GetTargetSoc (not on the wire here).
    setting_type: ChargeTargetLevelSettingType = ChargeTargetLevelSettingType.UNSPECIFIED
    updated_at: int = 0  # epoch ms the backend last changed it, from GetTargetSoc (not on the wire here)
    source: str = ""  # who made that change: "RCS" (the app or Home Assistant) or "car", from GetTargetSoc
    pending_level: int | None = None  # a new target the car hasn't confirmed yet, from GetTargetSoc


# -- Amp Limit --


@dataclass(frozen=True)
class SetAmpLimitRequest(ProtoMessage, schema={1: "amperage_limit"}):
    amperage_limit: int = 0


@dataclass(frozen=True)
class AmpLimitResponse(ProtoMessage, schema={
    1: "response_status",
    2: "amperage_limit",
}):
    response_status: ResponseStatus | None = None
    amperage_limit: int = 0
    updated_at: int = 0  # epoch ms the backend last changed it, from GetAmpLimit (not on the wire here)
    source: str = ""  # who made that change, from GetAmpLimit


# -- Charge Timer --


@dataclass(frozen=True)
class TimeZoneOffset(ProtoMessage, schema={1: "offset_minutes"}):
    """chronos common.v1.TimeZone — UTC offset in minutes."""
    offset_minutes: int = 0


@dataclass(frozen=True)
class DailyTime(ProtoMessage, schema={1: "hour", 2: "minute", 3: "time_zone"}):
    """chronos common.v1.DailyTime — a wall-clock time with timezone."""
    hour: int = 0
    minute: int = 0
    time_zone: TimeZoneOffset | None = None


class SyncState(IntEnum):
    """chronos common.v1 Status: whether a schedule change has reached the car."""
    UNKNOWN = 0
    SYNCING = 1
    SYNCED = 2
    RETRYING = 3
    RETRYING_CAR_OFFLINE = 4
    ERROR = 5


@dataclass(frozen=True)
class SyncStatus(ProtoMessage, schema={1: "status", 2: "message"}):
    status: SyncState = SyncState.UNKNOWN
    message: str = ""


@dataclass(frozen=True)
class ChronosMetadata(ProtoMessage, schema={2: "updated_at", 3: "source", 4: "sync_status"}):
    """chronos common.v1 Metadata, set by the backend (never sent by us)."""
    updated_at: int = 0  # epoch milliseconds
    source: str = ""  # who made the last change: "RCS" (the app or Home Assistant) or "car"
    sync_status: SyncStatus | None = None


@dataclass(frozen=True)
class BatteryChargeTimer(ProtoMessage, schema={
    1: "start",
    2: "stop",
    3: "activated",
    4: "metadata",
}):
    # v2 globalchargetimer.GlobalChargeTimer: start/stop are DailyTime messages.
    start: DailyTime | None = None
    stop: DailyTime | None = None
    activated: bool = False
    # Backend metadata in replies (sync status). The setter builds a new timer without it.
    metadata: ChronosMetadata | None = None


@dataclass(frozen=True)
class SetChargeTimerRequest(ProtoMessage, schema={1: "timer"}):
    timer: BatteryChargeTimer | None = None


@dataclass(frozen=True)
class ChargeTimerResponse(ProtoMessage, schema={
    1: "response_status",
    2: "timer",
}):
    response_status: ResponseStatus | None = None
    timer: BatteryChargeTimer | None = None


# -- Charge Now --


class ChargeNowOptions(IntEnum):
    UNSPECIFIED = 0
    CHARGE_NOW = 1
    OVERRIDE = 2
    NOT_APPLICABLE = 3


@dataclass(frozen=True)
class ChargeNowRequest(ProtoMessage, schema={1: "charge_now"}):
    charge_now: bool = False


@dataclass(frozen=True)
class ChargeNowResponse(ProtoMessage, schema={1: "response_status"}):
    response_status: ResponseStatus | None = None


# -- Stop / Resume Charging --


class StopResumeChargingCommand(IntEnum):
    UNSPECIFIED = 0
    STOP_CHARGING = 1
    RESUME_CHARGING = 2


@dataclass(frozen=True)
class StopResumeChargingRequest(ProtoMessage, schema={1: "command"}):
    command: StopResumeChargingCommand = StopResumeChargingCommand.UNSPECIFIED


@dataclass(frozen=True)
class StopResumeChargingResponse(ProtoMessage, schema={1: "response_status"}):
    response_status: ResponseStatus | None = None
