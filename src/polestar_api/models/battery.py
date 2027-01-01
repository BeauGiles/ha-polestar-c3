"""Battery and charging status models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Annotated

from ..wire import Float32, ProtoMessage
from .common import Timestamp

class ColdBatteryStatus(IntEnum):
    """C3 Battery.ColdBatteryStatus: whether the battery is, or is predicted to be, cold.

    Field 30, found by ericyew by comparing Polestar app 5.13.0 and 5.15.1.
    """

    UNSPECIFIED = 0
    NORMAL = 1
    COLD_PREDICTED = 2
    COLD_AND_LOW_SOC_PREDICTED = 3
    COLD = 4
    COLD_AND_LOW_SOC = 5


class ChargerConnectionStatus(IntEnum):
    """C3 Battery.ChargerConnectionStatus."""
    UNSPECIFIED = 0
    CONNECTED = 1
    DISCONNECTED = 2
    FAULT = 3


class ChargingStatus(IntEnum):
    """C3 Battery.ChargingStatus."""
    UNSPECIFIED = 0
    CHARGING = 1
    IDLE = 2
    SCHEDULED = 3
    DISCHARGING = 4
    ERROR = 5
    SMART_CHARGING = 6
    DONE = 7
    SMART_CHARGING_PAUSED = 8


class ChargingStatusV2(IntEnum):
    """C3 Battery.ChargingStatusV2 (field 28): the detailed status the apps show.

    Adds states the older ChargingStatus lacks, such as a schedule that won't finish in time and V2H/V2L
    discharging. A Polestar 2 and an XC40 both send it (29 Nov 2026).
    """

    UNSPECIFIED = 0
    CHARGING = 1
    CHARGE_LEVEL_IS_GOOD_TO_GO = 2
    CHARGING_IS_EN_ROUTE = 3
    CHARGING_TOWARDS_MIN_SOC = 4
    IDLE = 5
    SCHEDULED = 6
    SCHEDULED_CHARGING_CANNOT_COMPLETE = 7
    SCHEDULED_CHARGING_WILL_COMPLETE = 8
    DISCHARGING = 9
    DISCHARGING_V2H = 10
    DISCHARGING_V2L = 11
    SMART_CHARGING = 12
    SMART_CHARGING_PAUSED = 13
    SMART_CHARGING_WILL_NOT_FINISH = 14
    ERROR = 15
    DONE = 16


_CHARGING_V2 = (
    ChargingStatusV2.CHARGING,
    ChargingStatusV2.CHARGING_TOWARDS_MIN_SOC,
    ChargingStatusV2.SMART_CHARGING,
)


class ChargingType(IntEnum):
    """C3 Battery.ChargingType."""
    UNSPECIFIED = 0
    NONE = 1
    AC = 2
    DC = 3
    WIRELESS = 4


class ChargerPowerStatus(IntEnum):
    UNSPECIFIED = 0
    NO_POWER = 1
    INITIALIZING = 2
    AVAILABLE_BUT_INACTIVE = 3
    PROVIDING_POWER = 4
    FAULT = 5


class ManualPreconditioningStatus(IntEnum):
    """C3 Battery.ManualPreconditioningStatus: preconditioning the driver starts by hand before fast charging."""

    UNSPECIFIED = 0
    OFF = 1
    PRECONDITIONING_FINISHED = 2
    ON = 3
    BATTERY_TEMPERATURE_OPTIMAL = 4
    UNAVAILABLE = 5


class ManualPreconditioningUnavailableReason(IntEnum):
    UNSPECIFIED = 0
    STATUS_FAULT = 1
    CHARGING_IN_PROGRESS = 2
    LOW_ENERGY = 3
    PRECONDITIONING_PLANNED = 4
    PRECONDITIONING_IN_PROGRESS = 5


@dataclass(frozen=True)
class ManualPreconditioning(ProtoMessage, schema={
    1: "status",
    2: "unavailable_reason",
    3: "ending_at",
    4: "started_at",
}):
    """C3 Battery.ManualPreconditioning (battery field 29). From the apps' descriptors; not yet seen from a car."""

    status: ManualPreconditioningStatus = ManualPreconditioningStatus.UNSPECIFIED
    unavailable_reason: ManualPreconditioningUnavailableReason = ManualPreconditioningUnavailableReason.UNSPECIFIED
    ending_at: Timestamp | None = None
    started_at: Timestamp | None = None


@dataclass(frozen=True)
class DischargeInfo(ProtoMessage, schema={
    1: "energy_available_kwh",
    2: "energy_available_increase_kwh",
    3: "power_limit_kw",
}):
    """C3 Battery.DischargeInfo (battery field 27): what a cold battery can give now.

    The energy the battery can deliver now, how much more it will once it has warmed up, and the
    discharge power limit. Three floats, as in the Polestar and Volvo apps' Battery classes; thanks to
    Hisingen (NicolasKheirallah/Hisingen) for the units and for confirming it on real messages.
    """

    energy_available_kwh: Annotated[float, Float32] = 0.0
    energy_available_increase_kwh: Annotated[float, Float32] = 0.0
    power_limit_kw: Annotated[float, Float32] = 0.0


@dataclass(frozen=True)
class Battery(ProtoMessage, schema={
    1: "timestamp",
    2: "charge_level",
    3: "avg_consumption",
    4: "range_km",
    5: "time_to_full",
    6: "charger_connection_status",
    7: "charging_status",
    8: "range_miles",
    9: "time_to_target",
    10: "power_watts",
    11: "current_amps",
    12: "avg_consumption_auto",
    13: "avg_consumption_since_charge",
    14: "total_consumption_wh",
    15: "total_consumption_wh_auto",
    16: "total_consumption_wh_since_charge",
    17: "charging_type",
    18: "voltage_volts",
    19: "time_to_min_soc",
    20: "consumption_wh_manual",
    21: "consumption_wh_auto",
    22: "consumption_wh_since_charge",
    23: "consumption_pct_manual",
    24: "consumption_pct_auto",
    25: "consumption_pct_since_charge",
    26: "charger_power_status",
    27: "discharge_info",
    28: "charging_status_v2",
    29: "manual_preconditioning",
    30: "cold_battery_status",
}):
    timestamp: Timestamp | None = None
    charge_level: float = 0.0
    avg_consumption: float = 0.0
    range_km: float = 0.0
    time_to_full: int = 0
    charger_connection_status: ChargerConnectionStatus = ChargerConnectionStatus.UNSPECIFIED
    charging_status: ChargingStatus = ChargingStatus.UNSPECIFIED
    range_miles: float = 0.0
    time_to_target: int = 0
    power_watts: int = 0
    current_amps: int = 0
    avg_consumption_auto: float = 0.0
    avg_consumption_since_charge: float = 0.0
    total_consumption_wh: float = 0.0
    total_consumption_wh_auto: float = 0.0
    total_consumption_wh_since_charge: float = 0.0
    charging_type: ChargingType = ChargingType.UNSPECIFIED
    voltage_volts: int = 0
    time_to_min_soc: int = 0
    consumption_wh_manual: float = 0.0
    consumption_wh_auto: float = 0.0
    consumption_wh_since_charge: float = 0.0
    consumption_pct_manual: float = 0.0
    consumption_pct_auto: float = 0.0
    consumption_pct_since_charge: float = 0.0
    charger_power_status: ChargerPowerStatus = ChargerPowerStatus.UNSPECIFIED
    discharge_info: DischargeInfo | None = None
    charging_status_v2: ChargingStatusV2 = ChargingStatusV2.UNSPECIFIED
    cold_battery_status: ColdBatteryStatus = ColdBatteryStatus.UNSPECIFIED
    manual_preconditioning: ManualPreconditioning | None = None

    @property
    def is_charging(self) -> bool:
        """The car is taking charge, smart charging included. The detailed status decides only without the older one."""
        if self.charging_status == ChargingStatus.UNSPECIFIED:
            return self.charging_status_v2 in _CHARGING_V2
        return self.charging_status in (ChargingStatus.CHARGING, ChargingStatus.SMART_CHARGING)

    @property
    def is_plugged_in(self) -> bool:
        return self.charger_connection_status == ChargerConnectionStatus.CONNECTED



@dataclass(frozen=True)
class GetBatteryResponse(ProtoMessage, schema={1: "id", 2: "vin", 3: "battery"}):
    id: str = ""
    vin: str = ""
    battery: Battery | None = None
