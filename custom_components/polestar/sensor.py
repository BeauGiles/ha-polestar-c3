"""Sensor platform for Polestar integration."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    MATCH_ALL,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfEnergyDistance,
    UnitOfLength,
    UnitOfPower,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from polestar_api.models.availability import UnavailableReason, UsageMode
from polestar_api.models.battery import (
    ManualPreconditioningStatus,
    ChargerConnectionStatus,
    ColdBatteryStatus,
    ChargerPowerStatus,
    ChargingType,
)
from polestar_api.models.climatization import HeatingIntensity
from polestar_api.models.ota import SoftwareState

from . import air_quality as aq
from .const import CONF_REGISTRATION_PLATE, DOMAIN
from .coordinator import LAST_COMMAND_RESULTS, PolestarVehicleData
from .entity import PolestarEntity, async_filter_supported_entities, async_remove_registered_entities
from . import geocode
from .live_location import MOVED_METRES
from .zone_only import AWAY, without_position
from .utils import (
    driving,
    CHARGING_BLIP_HOLD_SECONDS,
    hold_charging,
    CHARGING_STATUS_OPTIONS,
    air_purification_attributes,
    battery_preconditioning_attributes,
    charging_phases,
    charging_status,
    connection_attributes,
    connection_text,
    service_plan_attributes,
    car_image_attributes,
    car_image_picture,
    flatten_attributes,
    weather_attributes,
    weather_condition,
    WEATHER_CONDITION_OPTIONS,
    low_voltage_battery_level,
    reports_cold_battery,
    reports_low_voltage_battery_level,
    reports_discharge_info,
    unavailable_reason_state,
    climate_minutes_remaining,
    CLIMATE_ACTION_OPTIONS,
    CLIMATE_REQUEST_TYPE_OPTIONS,
    CLIMATE_RUNNING_STATUS_OPTIONS,
    climate_action_state,
    climate_request_type,
    climate_running_status,
    enum_name,
    enum_options,
    serialize_charge_location,
    next_climate_timer,
    serialize_parking_climate_timer,
)

_LOGGER = logging.getLogger(__name__)

# The service plan rarely changes: read it at startup and then every few days.
_SERVICE_PLAN_REFRESH = timedelta(days=3)
# The car's pictures change only with a respray or new wheels: read them at startup and then once a day.
_CAR_IMAGES_REFRESH = timedelta(days=1)

PARALLEL_UPDATES = 0


def _safe(fn: Callable[[PolestarVehicleData], Any], data: PolestarVehicleData) -> Any:
    try:
        return fn(data)
    except (AttributeError, TypeError, ValueError):
        return None


def _heating_intensity_name(value: HeatingIntensity | None) -> str | None:
    if value is None:
        return None
    if value in (HeatingIntensity.UNSPECIFIED, HeatingIntensity.OFF):
        return "off"
    return value.name.lower()


def _location_reports_motion(data: PolestarVehicleData) -> bool:
    location = data.location
    return location is None or any((location.heading, location.speed, location.altitude))


def _timestamp_or_none(seconds: float | None):
    return dt_util.utc_from_timestamp(seconds) if seconds is not None else None


# Usable capacity, kWh. The API never reports this, so approximate per model
# (matched against Vehicle.model_name, e.g. "Polestar 4") and fall back to the
# Polestar 4 figure, the only model exercised against this repo's live tests.
BATTERY_CAPACITY_KWH_BY_MODEL: dict[str, float] = {
    "polestar 2": 79.0,
    "polestar 3": 105.0,
    "polestar 4": 94.0,
}
DEFAULT_BATTERY_CAPACITY_KWH = 94.0

def _battery_capacity_kwh(model_name: str | None) -> float:
    if model_name:
        name = model_name.casefold()
        for key, capacity in BATTERY_CAPACITY_KWH_BY_MODEL.items():
            if key in name:
                return capacity
    return DEFAULT_BATTERY_CAPACITY_KWH


def _vehicle_capacity_kwh(vehicle) -> float:
    """The car's own battery capacity from C3 when it reports one, else the per-model table."""
    reported = getattr(vehicle, "battery_capacity_kwh", None)
    return reported if reported else _battery_capacity_kwh(vehicle.model_name)


def _build_week(structure_week: str | None) -> str | None:
    """``202611`` -> ``2026-W11`` (the production structure week); anything else is returned as is."""
    if structure_week and len(structure_week) == 6 and structure_week.isdigit():
        return f"{structure_week[:4]}-W{structure_week[4:]}"
    return structure_week


def _current_charge_location_state(data: PolestarVehicleData) -> str | None:
    location_id = (data.current_charge_location or {}).get("location_id")
    if not location_id:
        return None
    for location in data.charge_locations or ():
        if location.location_id == location_id:
            return location.location_alias or location.location_id
    return location_id


def _current_charge_location_attrs(data: PolestarVehicleData) -> dict[str, Any]:
    current = data.current_charge_location or {}
    location_id = current.get("location_id")
    if not location_id:
        return {}
    attrs: dict[str, Any] = {
        "location_id": location_id,
        "arrived_at": current.get("arrived_at"),
    }
    for location in data.charge_locations or ():
        if location.location_id == location_id:
            attrs.update(serialize_charge_location(location))
            break
    return attrs


@dataclass(frozen=True, kw_only=True)
class PolestarSensorDescription(SensorEntityDescription):
    """Sensor entity description with value extractor."""

    value_fn: Callable[[PolestarVehicleData], StateType | None]
    attrs_fn: Callable[[PolestarVehicleData], dict[str, Any]] | None = None
    # Attributes from the car record (loaded once at sign-in) rather than the polled data.
    vehicle_attrs_fn: Callable[[Any], dict[str, Any]] | None = None
    fetch_attr: str | None = None
    required_data: Callable[[PolestarVehicleData], bool] | None = None
    requires_combustion_engine: bool = False
    # True for the average electric consumption sensors: unknown while the car record says the value is wrong.
    volvo_can_flag_wrong: bool = False


def _charging_error_attributes(errors: Any) -> dict[str, Any]:
    """What failed and why, e.g. {"setting": "charge_now", "error": "car", "action": "start_override_charge_timer"}."""
    detail = errors.detail if errors is not None else None
    if detail is None:
        return {}
    attrs = {"setting": errors.domain, "error": detail.error.name.lower()}
    action = getattr(detail, "action", None)
    if action is not None and int(action):
        attrs["action"] = action.name.lower()
    return attrs


def _discharge_value(data: PolestarVehicleData, field: str) -> float | None:
    """A value from the battery's discharge info (field 27), or None while the car sends none."""
    info = getattr(data.battery, "discharge_info", None) if data.battery else None
    return round(float(getattr(info, field)), 2) if info is not None else None


def _dashboard_value(data: PolestarVehicleData, field: str) -> float | None:
    """A reading from the dashboard record, or None when the car sends none (zero means "not sent")."""
    dash = data.dashboard.dashboard_data if data.dashboard else None
    value = getattr(dash, field, 0) if dash else 0
    return value or None


def _avg_speed(data: PolestarVehicleData, dashboard_field: str, odometer_field: str) -> float | None:
    """Average speed from the dashboard record, else the odometer record (Polestar removed the dashboard)."""
    value = _dashboard_value(data, dashboard_field)
    if value is None and data.odometer is not None:
        value = getattr(data.odometer, odometer_field, 0) or None
    return value


SENSORS: tuple[PolestarSensorDescription, ...] = (
    PolestarSensorDescription(
        key="battery_level",
        translation_key="battery_level",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery.charge_level if d.battery else None,
    ),
    PolestarSensorDescription(
        key="range",
        translation_key="range",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery.range_km if d.battery else None,
    ),
    PolestarSensorDescription(
        key="charging_power",
        translation_key="charging_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.battery.power_watts if d.battery else None,
    ),
    PolestarSensorDescription(
        key="charging_current",
        translation_key="charging_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery.current_amps if d.battery else None,
        attrs_fn=lambda d: {"phases": charging_phases(d.battery)},  # the current is per phase
    ),
    PolestarSensorDescription(
        key="charging_voltage",
        translation_key="charging_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery.voltage_volts if d.battery else None,
    ),
    PolestarSensorDescription(
        key="time_to_full",
        translation_key="time_to_full",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery.time_to_full if d.battery else None,
    ),
    PolestarSensorDescription(
        key="time_to_target",
        translation_key="time_to_target",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        # 0 means no trip needs a charge (seen on every charge so far), so it shows as unknown.
        value_fn=lambda d: (d.battery.time_to_target or None) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="time_to_min_soc",
        translation_key="time_to_min_soc",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        # 0 means nothing is charging towards a minimum SoC, so it shows as unknown.
        value_fn=lambda d: (d.battery.time_to_min_soc or None) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="charging_status",
        icon="mdi:power-plug-battery",
        translation_key="charging_status",
        device_class=SensorDeviceClass.ENUM,
        options=list(CHARGING_STATUS_OPTIONS),
        value_fn=lambda d: charging_status(d.battery),
    ),
    PolestarSensorDescription(
        key="charger_connection",
        icon="mdi:ev-plug-type2",
        translation_key="charger_connection",
        device_class=SensorDeviceClass.ENUM,
        options=enum_options(ChargerConnectionStatus),
        value_fn=lambda d: enum_name(d.battery.charger_connection_status) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="cold_battery_status",
        icon="mdi:snowflake-thermometer",
        translation_key="cold_battery_status",
        required_data=lambda d: reports_cold_battery(d.battery),
        device_class=SensorDeviceClass.ENUM,
        options=enum_options(ColdBatteryStatus),
        value_fn=lambda d: enum_name(d.battery.cold_battery_status) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="battery_preconditioning_status",
        fetch_attr="battery_preconditioning",
        icon="mdi:battery-heart-variant",
        translation_key="battery_preconditioning_status",
        device_class=SensorDeviceClass.ENUM,
        options=enum_options(ManualPreconditioningStatus),
        value_fn=lambda d: (
            enum_name(d.battery.manual_preconditioning.status)
            if d.battery and d.battery.manual_preconditioning
            else None
        ),
        attrs_fn=lambda d: battery_preconditioning_attributes(d.battery),
    ),
    # Battery field 27: what a cold battery can give now. Only on cars that send it (see reports_discharge_info).
    PolestarSensorDescription(
        key="discharge_energy_available",
        icon="mdi:battery-snowflake",
        translation_key="discharge_energy_available",
        required_data=lambda d: reports_discharge_info(d.battery),
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: _discharge_value(d, "energy_available_kwh"),
    ),
    PolestarSensorDescription(
        key="discharge_energy_increase",
        icon="mdi:battery-plus-variant",
        translation_key="discharge_energy_increase",
        required_data=lambda d: reports_discharge_info(d.battery),
        device_class=SensorDeviceClass.ENERGY_STORAGE,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda d: _discharge_value(d, "energy_available_increase_kwh"),
    ),
    PolestarSensorDescription(
        key="discharge_power_limit",
        icon="mdi:speedometer-slow",
        translation_key="discharge_power_limit",
        required_data=lambda d: reports_discharge_info(d.battery),
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: _discharge_value(d, "power_limit_kw"),
    ),
    PolestarSensorDescription(
        key="charging_type",
        translation_key="charging_type",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=enum_options(ChargingType),
        value_fn=lambda d: enum_name(d.battery.charging_type) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="charger_power_status",
        translation_key="charger_power_status",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=enum_options(ChargerPowerStatus),
        value_fn=lambda d: enum_name(d.battery.charger_power_status) if d.battery else None,
    ),
    PolestarSensorDescription(
        key="avg_consumption",
        fetch_attr="avg_consumption",
        volvo_can_flag_wrong=True,
        translation_key="avg_consumption",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        icon="mdi:lightning-bolt",
        value_fn=lambda d: d.battery.avg_consumption if d.battery else None,
    ),
    PolestarSensorDescription(
        key="avg_consumption_auto",
        fetch_attr="avg_consumption_auto",
        volvo_can_flag_wrong=True,
        translation_key="avg_consumption_auto",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:lightning-bolt",
        value_fn=lambda d: d.battery.avg_consumption_auto if d.battery else None,
    ),
    PolestarSensorDescription(
        key="avg_consumption_since_charge",
        fetch_attr="avg_consumption_since_charge",
        volvo_can_flag_wrong=True,
        translation_key="avg_consumption_since_charge",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:lightning-bolt",
        value_fn=lambda d: d.battery.avg_consumption_since_charge if d.battery else None,
    ),
    PolestarSensorDescription(
        key="avg_speed",
        translation_key="avg_speed",
        # Hidden when neither the dashboard nor the odometer record carries an average speed.
        required_data=lambda d: _avg_speed(d, "avg_speed_manual", "average_speed_km_per_hour") is not None,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=0,
        value_fn=lambda d: _avg_speed(d, "avg_speed_manual", "average_speed_km_per_hour"),
    ),
    PolestarSensorDescription(
        key="avg_speed_auto",
        translation_key="avg_speed_auto",
        required_data=lambda d: _avg_speed(d, "avg_speed_auto", "average_speed_km_per_hour_automatic") is not None,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=0,
        value_fn=lambda d: _avg_speed(d, "avg_speed_auto", "average_speed_km_per_hour_automatic"),
    ),
    PolestarSensorDescription(
        key="odometer",
        translation_key="odometer",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        value_fn=lambda d: d.odometer.odometer_km if d.odometer else None,
    ),
    PolestarSensorDescription(
        key="trip_meter_manual",
        translation_key="trip_meter_manual",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        value_fn=lambda d: (d.dashboard.dashboard_data.trip_meter_manual_km if d.dashboard and d.dashboard.dashboard_data else None) or (d.odometer.trip_meter_manual_km if d.odometer and d.odometer.trip_meter_manual_km else None),
    ),
    PolestarSensorDescription(
        key="trip_meter_auto",
        translation_key="trip_meter_auto",
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        value_fn=lambda d: (d.dashboard.dashboard_data.trip_meter_auto_km if d.dashboard and d.dashboard.dashboard_data else None) or (d.odometer.trip_meter_automatic_km if d.odometer and d.odometer.trip_meter_automatic_km is not None else None),
    ),
    PolestarSensorDescription(
        key="heading",
        # The C3 location service sends only a position, so these stay 0 on it.
        required_data=_location_reports_motion,
        translation_key="heading",
        native_unit_of_measurement="°",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.location.heading if d.location else None,
    ),
    PolestarSensorDescription(
        key="speed",
        # The C3 location service sends only a position, so these stay 0 on it.
        required_data=_location_reports_motion,
        translation_key="speed",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.location.speed if d.location else None,
    ),
    PolestarSensorDescription(
        key="altitude",
        # The C3 location service sends only a position, so these stay 0 on it.
        required_data=_location_reports_motion,
        translation_key="altitude",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.METERS,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.location.altitude if d.location else None,
    ),
    PolestarSensorDescription(
        key="distance_to_service",
        translation_key="distance_to_service",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        icon="mdi:wrench-clock",
        value_fn=lambda d: d.health.distance_to_service_km if d.health else None,
    ),
    PolestarSensorDescription(
        key="low_voltage_battery_level",
        translation_key="low_voltage_battery_level",
        required_data=lambda d: reports_low_voltage_battery_level(d.health),
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: low_voltage_battery_level(d.health),
    ),
    PolestarSensorDescription(
        key="days_to_service",
        translation_key="days_to_service",
        native_unit_of_measurement="d",
        icon="mdi:wrench-clock",
        value_fn=lambda d: d.health.days_to_service if d.health else None,
    ),
    PolestarSensorDescription(
        key="engine_hours_to_service",
        translation_key="engine_hours_to_service",
        requires_combustion_engine=True,
        native_unit_of_measurement="h",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:engine",
        value_fn=lambda d: d.health.engine_hours_to_service if d.health else None,
    ),
    PolestarSensorDescription(
        key="outside_temperature",
        translation_key="outside_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda d: d.weather.temperature_celsius if d.weather else None,
        attrs_fn=lambda d: weather_attributes(d.weather),
    ),
    PolestarSensorDescription(
        key="weather_condition",
        translation_key="weather_condition",
        device_class=SensorDeviceClass.ENUM,
        options=list(WEATHER_CONDITION_OPTIONS.values()),
        value_fn=lambda d: weather_condition(d.weather),
        # Outside air quality and pollen (read hourly) ride along here rather than as a dozen sensors.
        attrs_fn=lambda d: aq.air_quality_attributes(d.air_quality),
    ),
    PolestarSensorDescription(
        key="fl_tyre_pressure",
        fetch_attr="tyre_pressure",
        icon="mdi:tire",
        translation_key="fl_tyre_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_unit_of_measurement=UnitOfPressure.PSI,
        suggested_display_precision=0,
        value_fn=lambda d: d.health.front_left_tyre_pressure_kpa if d.health else None,
    ),
    PolestarSensorDescription(
        key="fr_tyre_pressure",
        fetch_attr="tyre_pressure",
        icon="mdi:tire",
        translation_key="fr_tyre_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_unit_of_measurement=UnitOfPressure.PSI,
        suggested_display_precision=0,
        value_fn=lambda d: d.health.front_right_tyre_pressure_kpa if d.health else None,
    ),
    PolestarSensorDescription(
        key="rl_tyre_pressure",
        fetch_attr="tyre_pressure",
        icon="mdi:tire",
        translation_key="rl_tyre_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_unit_of_measurement=UnitOfPressure.PSI,
        suggested_display_precision=0,
        value_fn=lambda d: d.health.rear_left_tyre_pressure_kpa if d.health else None,
    ),
    PolestarSensorDescription(
        key="rr_tyre_pressure",
        fetch_attr="tyre_pressure",
        icon="mdi:tire",
        translation_key="rr_tyre_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPressure.KPA,
        suggested_unit_of_measurement=UnitOfPressure.PSI,
        suggested_display_precision=0,
        value_fn=lambda d: d.health.rear_right_tyre_pressure_kpa if d.health else None,
    ),
    PolestarSensorDescription(
        key="charging_error",
        translation_key="charging_error",
        icon="mdi:ev-plug-type2",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TIMESTAMP,
        # Live only: the error stream is silent until the car can't apply a charging or climate timer change.
        value_fn=lambda d: _timestamp_or_none(
            d.charging_error.error_time.seconds
            if d.charging_error and d.charging_error.error_time and d.charging_error.error_time.seconds
            else None
        ),
        attrs_fn=lambda d: _charging_error_attributes(d.charging_error),
    ),
    PolestarSensorDescription(
        key="last_command",
        translation_key="last_command",
        icon="mdi:remote",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=list(LAST_COMMAND_RESULTS),
        # Set by commands sent from Home Assistant (not the Polestar app); unknown until the first one.
        value_fn=lambda d: d.last_command.result if d.last_command else None,
        attrs_fn=lambda d: (
            {
                "command": d.last_command.command,
                "message": d.last_command.message or None,
                "at": d.last_command.at.isoformat(),
            }
            if d.last_command
            else {}
        ),
    ),
    PolestarSensorDescription(
        key="air_purification_last_cycle",
        fetch_attr="precleaning",
        translation_key="air_purification_last_cycle",
        icon="mdi:air-purifier",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _timestamp_or_none(
            d.precleaning.last_cycle_completed.seconds
            if d.precleaning and d.precleaning.last_cycle_completed and d.precleaning.last_cycle_completed.seconds
            else None
        ),
        attrs_fn=lambda d: air_purification_attributes(d.precleaning),
    ),
    PolestarSensorDescription(
        key="air_quality_index",
        fetch_attr="precleaning",
        translation_key="air_quality_index",
        device_class=SensorDeviceClass.PM25,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="µg/m³",
        value_fn=lambda d: d.precleaning.measured_particulate_matter_2_5 if d.precleaning else None,
    ),
    PolestarSensorDescription(
        key="software_version",
        translation_key="software_version",
        icon="mdi:update",
        entity_category=EntityCategory.DIAGNOSTIC,
        # The installed version: the car record's, from the coordinator (see native_value). OTA discovery's
        # new_sw_version is the offered update, so it is only a fallback once that install is done.
        value_fn=lambda d: (
            d.software.new_sw_version or None
            if d.software and d.software.state == SoftwareState.INSTALLATION_COMPLETED
            else None
        ),
    ),
    PolestarSensorDescription(
        key="software_state",
        translation_key="software_state",
        icon="mdi:progress-download",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=enum_options(SoftwareState, exclude_unspecified=False),
        value_fn=lambda d: enum_name(d.software.state, allow_unspecified=True) if d.software else None,
    ),
    PolestarSensorDescription(
        key="climate_running_status",
        icon="mdi:air-conditioner",
        translation_key="climate_running_status",
        device_class=SensorDeviceClass.ENUM,
        options=list(CLIMATE_RUNNING_STATUS_OPTIONS),
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: climate_running_status(d.climate),
    ),
    PolestarSensorDescription(
        key="climate_request_type",
        translation_key="climate_request_type",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=list(CLIMATE_REQUEST_TYPE_OPTIONS),
        value_fn=lambda d: climate_request_type(d.climate),
    ),
    PolestarSensorDescription(
        # A sensor as well as the Climate switch's action attribute, so History shows it.
        key="climate_action",
        translation_key="climate_action",
        device_class=SensorDeviceClass.ENUM,
        options=list(CLIMATE_ACTION_OPTIONS),
        value_fn=lambda d: climate_action_state(d.climate),
    ),
    PolestarSensorDescription(
        key="climate_time_remaining",
        translation_key="climate_time_remaining",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        value_fn=lambda d: climate_minutes_remaining(d.climate, dt_util.utcnow().timestamp()),
        vehicle_attrs_fn=lambda v: (
            {"max_runtime_minutes": v.climate_max_runtime_minutes} if getattr(v, "climate_max_runtime_minutes", None) else {}
        ),
    ),
    PolestarSensorDescription(
        key="connection",
        translation_key="connection",
        entity_category=EntityCategory.DIAGNOSTIC,
        icon="mdi:car-connected",
        value_fn=lambda d: connection_text(d)[:255],
        attrs_fn=connection_attributes,
    ),
    PolestarSensorDescription(
        key="availability_unavailable_reason",
        translation_key="availability_unavailable_reason",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=["none", *enum_options(UnavailableReason)],
        value_fn=lambda d: unavailable_reason_state(d.availability),
    ),
    PolestarSensorDescription(
        key="availability_usage_mode",
        translation_key="availability_usage_mode",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=enum_options(UsageMode),
        value_fn=lambda d: enum_name(d.availability.usage_mode) if d.availability else None,
    ),
    PolestarSensorDescription(
        key="charge_locations",
        fetch_attr="charge_locations",
        translation_key="charge_locations",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: len(d.charge_locations) if d.charge_locations is not None else None,
        attrs_fn=lambda d: {"locations": [serialize_charge_location(location) for location in d.charge_locations or ()]},
    ),
    PolestarSensorDescription(
        key="current_charge_location",
        fetch_attr="current_charge_location",
        translation_key="current_charge_location",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_current_charge_location_state,
        attrs_fn=_current_charge_location_attrs,
    ),
)


# Sensors replaced by other entities or attributes (19 Nov 2026); their registry entries are removed at setup.
REMOVED_SENSOR_KEYS = (
    "last_seen",  # it changed every few seconds while charging and filled the activity log; Connection has offline_since
    "pm25",  # merged into Cabin PM2.5, which shows PM2.5 in µg/m³
    "target_soc",  # the Target SOC number shows it
    "precleaning_runtime_left",  # attributes of the Air Purification switch
    "precleaning_start_reason",
    "precleaning_error",
    "climate_ends_at",  # attributes of the Climate switch
    "climate_current_temperature",
    "climate_target_temperature",  # the Climate target temperature number shows it
    "climate_front_left_seat",  # the heat selects show the choice
    "climate_front_right_seat",
    "climate_rear_left_seat",
    "climate_rear_right_seat",
    "climate_steering_wheel",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Polestar sensors."""
    data = hass.data[DOMAIN][entry.entry_id]
    for coordinator in data["coordinators"].values():
        async_remove_registered_entities(
            hass, "sensor", [f"{coordinator.vehicle.vin}_{key}" for key in REMOVED_SENSOR_KEYS]
        )
        entities = [_sensor_for(coordinator, desc) for desc in SENSORS]
        async_add_entities(async_filter_supported_entities(hass, coordinator, "sensor", entities))
        info_entities: list[SensorEntity] = [
            PolestarVinSensor(coordinator),
            PolestarVehicleInfoSensor(coordinator),
            PolestarSoftwareInstalledSensor(coordinator),
        ]
        vehicle = coordinator.vehicle
        if getattr(vehicle, "battery_capacity_kwh", None):
            info_entities.append(PolestarBatteryCapacitySensor(coordinator))
        if getattr(vehicle, "internet_activation", None):
            info_entities.append(PolestarInternetActivationSensor(coordinator))
        if getattr(vehicle, "service_plan", None):
            info_entities.append(PolestarServicePlanSensor(coordinator, data.get("api")))
        if getattr(vehicle, "car_images", None):
            info_entities.append(PolestarCarImagesSensor(coordinator, data.get("api")))
        async_add_entities(info_entities)
        async_add_entities([PolestarLocationAddress(coordinator), PolestarLastUpdateSensor(coordinator)])
        async_add_entities(
            async_filter_supported_entities(hass, coordinator, "sensor", [PolestarNextClimateTimerSensor(coordinator)])
        )
        _remove_air_quality_sensors(hass, entry, coordinator.vehicle.vin)
        _enable_vehicle_info(hass, coordinator.vehicle.vin)



def _enable_vehicle_info(hass: HomeAssistant, vin: str) -> None:
    """Vehicle info was off by default before 0.7.2: turn it on where the integration had turned it off.

    One the user turned off themselves (disabled_by USER) stays off.
    """
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{vin}_vehicle_info")
    entry = registry.async_get(entity_id) if entity_id else None
    if entry is not None and entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION:
        registry.async_update_entity(entity_id, disabled_by=None)


def _remove_air_quality_sensors(hass: HomeAssistant, entry: ConfigEntry, vin: str) -> None:
    """0.6.11b8 had a sensor per pollutant and pollen type; they are attributes of Weather condition now."""
    registry = er.async_get(hass)
    prefix = f"{vin}_"
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            reg.domain == "sensor"
            and reg.unique_id.startswith(prefix)
            and aq.removed_unique_id_suffix(reg.unique_id.removeprefix(prefix))
        ):
            registry.async_remove(reg.entity_id)


class PolestarSensor(PolestarEntity, SensorEntity):
    """Polestar sensor entity."""

    entity_description: PolestarSensorDescription

    def __init__(self, coordinator, description: PolestarSensorDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self.required_fetch = description.fetch_attr
        self.required_data = description.required_data
        self.requires_combustion_engine = description.requires_combustion_engine
        self._attr_unique_id = f"{self._vehicle.vin}_{description.key}"

    @property
    def native_value(self) -> StateType | None:
        if self.coordinator.data is None:
            return None
        if self.entity_description.key == "software_version" and self.coordinator.installed_version_cache:
            return self.coordinator.installed_version_cache  # the installed version, from the car record
        if self._flagged_wrong():
            return None
        return _safe(self.entity_description.value_fn, self.coordinator.data)

    def _flagged_wrong(self) -> bool:
        """Volvo flags this car's average electric consumption as wrong (car record restricted, field 12)."""
        return self.entity_description.volvo_can_flag_wrong and getattr(self._vehicle, "avg_consumption_bug", False) is True

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs: dict[str, Any] = {}
        if self.entity_description.vehicle_attrs_fn is not None:
            attrs.update(self.entity_description.vehicle_attrs_fn(self._vehicle))
        if self.coordinator.data is not None and self.entity_description.attrs_fn is not None:
            attrs.update(self.entity_description.attrs_fn(self.coordinator.data))
        if getattr(self.coordinator, "zone_only", False):
            attrs = without_position(attrs)
        if self._flagged_wrong():
            attrs["volvo_reports_wrong_value"] = True
        return attrs


def _sensor_for(coordinator, description: PolestarSensorDescription) -> PolestarSensor:
    if description.key == "charging_status":
        return PolestarChargingStatusSensor(coordinator, description)
    return PolestarSensor(coordinator, description)


class PolestarChargingStatusSensor(PolestarSensor):
    """Charging status that rides out the car's brief mid-charge "idle" reports (see CHARGING_BLIP_HOLD_SECONDS)."""

    def __init__(self, coordinator, description: PolestarSensorDescription) -> None:
        super().__init__(coordinator, description)
        self._shown: StateType | None = None
        self._cancel_hold: Callable[[], None] | None = None

    def _latest(self) -> StateType | None:
        return super().native_value

    @property
    def native_value(self) -> StateType | None:
        return self._shown

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._shown = self._latest()
        self.async_on_remove(self._stop_hold)

    def _stop_hold(self) -> None:
        if self._cancel_hold is not None:
            self._cancel_hold()
            self._cancel_hold = None

    @callback
    def _handle_coordinator_update(self) -> None:
        raw = self._latest()
        battery = getattr(self.coordinator.data, "battery", None)
        if hold_charging(self._shown, raw, battery):
            if self._cancel_hold is None:
                self._cancel_hold = async_call_later(self.hass, CHARGING_BLIP_HOLD_SECONDS, self._hold_over)
            return
        self._stop_hold()
        self._shown = raw
        super()._handle_coordinator_update()

    @callback
    def _hold_over(self, _now: Any) -> None:
        self._cancel_hold = None
        self._shown = self._latest()
        self.async_write_ha_state()


class PolestarVinSensor(PolestarEntity, SensorEntity):
    """The VIN, with the registration plate (if known) as an attribute."""

    _attr_translation_key = "vin"
    _attr_icon = "mdi:card-account-details-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_vin"

    @property
    def native_value(self) -> str:
        return self._vehicle.vin

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        v = self._vehicle
        plate = self.coordinator.config_entry.options.get(CONF_REGISTRATION_PLATE) or v.registration_no
        attrs: dict[str, Any] = {
            "model": v.model_name,
            "model_year": str(v.model_year) if v.model_year else None,  # text, so no thousands separator
            "structure_week": v.structure_week,
            "build_week": _build_week(v.structure_week),
            "powertrain": v.engine_type,
            "drivetrain": v.drivetrain_type,
            # The type code from the car record: 534 = Polestar 2, 536 = XC40 / EX40.
            "vehicle_type_code": getattr(v, "vehicle_type_code", None),
        }
        if plate:
            attrs["registration_plate"] = plate
        return {k: val for k, val in attrs.items() if val}


class PolestarBatteryCapacitySensor(PolestarEntity, SensorEntity):
    """Battery capacity as the car reports it (gross, from the C3 car-information service)."""

    _attr_translation_key = "battery_capacity"
    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_battery_capacity"

    @property
    def native_value(self) -> float | None:
        return getattr(self._vehicle, "battery_capacity_kwh", None)


class PolestarInternetActivationSensor(PolestarEntity, SensorEntity):
    """The car's mobile-network activation status (``acceptance_not_needed``, ...), read when the entry loads."""

    _attr_translation_key = "internet_activation"
    _attr_icon = "mdi:sim"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_internet_activation"

    @property
    def native_value(self) -> str | None:
        info = getattr(self._vehicle, "internet_activation", None) or {}
        status = info.get("status")
        return status.lower() if status else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        info = getattr(self._vehicle, "internet_activation", None) or {}
        return {"as_of": info["timestamp"]} if info.get("timestamp") else {}


class PolestarServicePlanSensor(PolestarEntity, SensorEntity):
    """The car's service plan (prepaid service contract) from the Polestar app's Service screen.

    Only created when Polestar returns a plan for the car; read when the entry loads and again every 3 days.
    """

    _attr_translation_key = "service_plan"
    _attr_icon = "mdi:wrench-clock"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, api: Any) -> None:
        super().__init__(coordinator)
        self._api = api
        self._attr_unique_id = f"{self._vehicle.vin}_service_plan"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._api is not None and hasattr(self._api, "async_refresh_service_plan"):
            self.async_on_remove(async_track_time_interval(self.hass, self._async_refresh, _SERVICE_PLAN_REFRESH))

    async def _async_refresh(self, _now: Any = None) -> None:
        try:
            await self._api.async_refresh_service_plan(self._vehicle)
        except Exception as err:  # noqa: BLE001 - a failed daily read keeps the last plan
            _LOGGER.debug("Service plan refresh failed: %s", err)
            return
        self.async_write_ha_state()

    @property
    def native_value(self) -> str | None:
        plan = getattr(self._vehicle, "service_plan", None) or {}
        name = plan.get("name")
        return name[:255] if name else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return service_plan_attributes(getattr(self._vehicle, "service_plan", None))


class PolestarCarImagesSensor(PolestarEntity, SensorEntity):
    """The studio pictures of the car the Polestar app shows, each as an attribute; the state is how many.

    Only created when Polestar returns pictures for the car; read when the entry loads and again once a day.
    """

    _attr_translation_key = "car_images"
    _attr_icon = "mdi:image-multiple"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({MATCH_ALL})  # long links that only change with the car: keep them out

    def __init__(self, coordinator, api: Any) -> None:
        super().__init__(coordinator)
        self._api = api
        self._attr_unique_id = f"{self._vehicle.vin}_car_images"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self._api is not None and hasattr(self._api, "async_refresh_car_images"):
            self.async_on_remove(async_track_time_interval(self.hass, self._async_refresh, _CAR_IMAGES_REFRESH))

    async def _async_refresh(self, _now: Any = None) -> None:
        try:
            await self._api.async_refresh_car_images(self._vehicle)
        except Exception as err:  # noqa: BLE001 - a failed daily read keeps the last pictures
            _LOGGER.debug("Car images refresh failed: %s", err)
            return
        self.async_write_ha_state()

    @property
    def native_value(self) -> int:
        return len(getattr(self._vehicle, "car_images", None) or {})

    @property
    def entity_picture(self) -> str | None:
        return car_image_picture(getattr(self._vehicle, "car_images", None))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return car_image_attributes(getattr(self._vehicle, "car_images", None))


class PolestarVehicleInfoSensor(PolestarEntity, SensorEntity):
    """Everything the app and C3 report about the car, as attributes. On by default since 0.7.2.

    For testing on other cars and markets (for example whether the performance software
    upgrade is applied). The VIN, prices, order numbers and addresses are not included.
    """

    _attr_translation_key = "vehicle_info"
    _attr_icon = "mdi:text-box-search-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({MATCH_ALL})  # one attribute per field: keep them out of the database

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_vehicle_info"

    @property
    def native_value(self) -> str:
        return "ok"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        v = self._vehicle
        return {
            "powertrain": v.engine_type,
            "drivetrain": v.drivetrain_type,
            "digital_key_type": v.digital_key_type,
            "has_performance_software_upgrade": v.has_performance_software_upgrade,
            "supports_engine_start": v.supports_engine_start,
            # From the car record (has a Plug & Charge contract ID). Can't be switched on or off remotely.
            "plug_and_charge_ready": getattr(v, "supports_plug_and_charge", None),
            "plug_and_charge_pcid": getattr(v, "plug_and_charge_pcid", None),  # as the app shows it
            **flatten_attributes(
                {
                    "app": {
                        "slug": v.slug,
                        "pno34": v.pno34,
                        "structure_week": v.structure_week,
                        "is_primary_driver": v.is_primary_driver,
                        "is_bst_edition": v.is_bst_edition,
                        "internet_activation": getattr(v, "internet_activation", None),
                    },
                    "order": getattr(v, "order_specification", None),
                    "c3": getattr(v, "car_capabilities", None) or {},
                }
            ),
        }




class PolestarSoftwareInstalledSensor(PolestarEntity, SensorEntity):
    """When the car's current software was installed: the car record's car_software_updated_at (field 92).

    Unknown on a car that hasn't had an over-the-air update yet. Also the ``installed_at`` attribute of Software update.
    """

    _attr_translation_key = "software_installed"
    _attr_icon = "mdi:update"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_software_installed"

    @property
    def native_value(self) -> datetime | None:
        seconds = getattr(self._vehicle, "software_installed_at", None)
        return datetime.fromtimestamp(seconds, tz=UTC) if isinstance(seconds, int) and seconds > 0 else None


class PolestarLocationAddress(PolestarEntity, SensorEntity):
    """Street address of the car's position (OpenStreetMap Nominatim); a Home Assistant zone it is inside wins."""

    _attr_translation_key = "location_address"
    _attr_icon = "mdi:map-marker"
    _MIN_SECONDS_BETWEEN_LOOKUPS = 60  # Nominatim asks for few requests: failed lookups count too

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_location_address"
        self._last_key: tuple[float, float] | None = None
        self._last_lookup: float | None = None
        self._cached: str | None = None
        self._cached_attrs: dict[str, Any] = {}

    @property
    def native_value(self) -> str | None:
        return self._cached

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        since = self._parked_since()
        return {**self._cached_attrs, "parked_since": since} if since else self._cached_attrs

    def _parked_since(self) -> str | None:
        """When the car parked where the address is. None while it is driven, or the address is of somewhere else."""
        data = self.coordinator.data
        parked = getattr(data, "parked_location", None)
        coord = getattr(parked, "coordinate", None)
        seconds = getattr(getattr(parked, "timestamp", None), "seconds", None)
        position = self._position()
        if not seconds or coord is None or position is None:
            return None
        if driving(getattr(data.availability, "usage_mode", None)):
            return None
        # Just after a trip the parked spot can still be the one from before it.
        if geocode.distance_m(*position, coord.latitude, coord.longitude) > MOVED_METRES:
            return None
        return datetime.fromtimestamp(seconds, tz=UTC).isoformat()

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        await self._maybe_geocode()

    @callback
    def _handle_coordinator_update(self) -> None:
        self.hass.async_create_background_task(self._maybe_geocode(), name="polestar-geocode")
        super()._handle_coordinator_update()

    def _position(self) -> tuple[float, float] | None:
        data = self.coordinator.data
        for attr in ("location", "parked_location"):
            coord = getattr(getattr(data, attr, None), "coordinate", None)
            lat, lon = getattr(coord, "latitude", None), getattr(coord, "longitude", None)
            if lat is not None and lon is not None and (lat or lon):
                return lat, lon
        return None

    def _zones(self) -> list[dict[str, Any]]:
        zones = []
        for state in self.hass.states.async_all("zone"):
            attrs = state.attributes
            zones.append({
                "name": attrs.get("friendly_name") or state.name,
                "latitude": attrs.get("latitude"), "longitude": attrs.get("longitude"),
                "radius": attrs.get("radius"), "passive": attrs.get("passive"),
                "is_home": state.entity_id == "zone.home",
            })
        return zones

    async def _maybe_geocode(self) -> None:
        position = self._position()
        if position is None:
            return
        lat, lon = position
        coordinator = getattr(self, "coordinator", None)
        # Zones are matched here, so with no lookup the zone or Away is all there is to say.
        if getattr(coordinator, "zone_only", False) or not getattr(coordinator, "address_lookup", True):
            zone = geocode.zone_name(lat, lon, self._zones())
            self._cached, self._cached_attrs = zone or AWAY, {"zone": zone} if zone else {}
            self.async_write_ha_state()
            return
        key = (round(lat, 4), round(lon, 4))  # about 10 m: ignore GPS jitter
        if key == self._last_key and self._cached is not None:
            return
        zone = geocode.zone_name(lat, lon, self._zones())
        if zone is not None:
            self._last_key, self._cached, self._cached_attrs = key, zone, {"zone": zone}
            self.async_write_ha_state()
            return
        now = time.monotonic()
        if self._last_lookup is not None and now - self._last_lookup < self._MIN_SECONDS_BETWEEN_LOOKUPS:
            return
        self._last_lookup = now
        params = {"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}", "zoom": "18", "addressdetails": "1"}
        try:
            async with async_get_clientsession(self.hass).get(
                geocode.NOMINATIM_URL, params=params, headers={"User-Agent": "polestar-ha-integration/1.0"}, timeout=15
            ) as resp:
                if resp.status != 200:
                    return
                reply = await resp.json()
        except Exception:  # noqa: BLE001 - an address is a nicety; never let it break the sensor
            return
        text, details = geocode.pretty_address(reply)
        self._last_key, self._cached = key, text
        self._cached_attrs = {**details, "display_name": reply.get("display_name")}
        self.async_write_ha_state()


class PolestarLastUpdateSensor(PolestarEntity, SensorEntity):
    """When a poll last got an answer. Moves on every successful poll, even when nothing changed."""

    _attr_translation_key = "last_successful_update"
    # Off by default: a change on every poll fills the logbook.
    _attr_entity_registry_enabled_default = False
    _attr_icon = "mdi:cloud-check-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_last_successful_update"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_poll_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        """Stays readable while polls fail: that is when its age matters."""
        return self.coordinator.last_successful_update is not None

    @property
    def native_value(self):
        return self.coordinator.last_successful_update


class PolestarNextClimateTimerSensor(PolestarEntity, SensorEntity):
    """When a switched-on climate timer next has the car ready, as the app's climate tile shows. Unknown when none is.

    Worked out at each update, so it moves on to the following timer within a poll of one passing. Only with the
    Climate timers option on.
    """

    _attr_translation_key = "next_climate_timer"
    _attr_icon = "mdi:timer-outline"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    required_fetch = "climate_timers"

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_next_climate_timer"

    def _next(self):
        timers = self.coordinator.data.climate_timers if self.coordinator.data else []
        return next_climate_timer(
            timers, dt_util.now(), dt_util.DEFAULT_TIME_ZONE, self.coordinator.finished_climate_timers()
        )

    @property
    def native_value(self):
        found = self._next()
        return found[0] if found else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self._next()
        if found is None:
            return {}
        return {"slot": found[1].index + 1, **serialize_parking_climate_timer(found[1])}

