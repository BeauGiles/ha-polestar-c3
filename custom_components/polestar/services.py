"""Service registration for the Polestar integration."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er

from .const import (
    ATTR_ENTITY_ID,
    ATTR_LOCATION_ID,
    ATTR_TIMER_ID,
    ATTR_VIN,
    DOMAIN,
    SERVICE_CANCEL_OTA,
    SERVICE_CLEAR_CHARGE_TIMER,
    SERVICE_CREATE_CHARGE_LOCATION,
    SERVICE_DELETE_CHARGE_LOCATION,
    SERVICE_DELETE_CLIMATE_TIMER,
    SERVICE_SCHEDULE_OTA,
    SERVICE_SET_CHARGE_TIMER,
    SERVICE_CHANGE_CLIMATE_TIMER,
    SERVICE_SET_CLIMATE_TIMER,
    SERVICE_START_CLIMATE,
    SERVICE_UPDATE_CHARGE_LOCATION,
)
from .coordinator import PolestarCoordinator
from polestar_api.models.climatization import HeatingIntensity
from polestar_api.models.parking_climate_timer import ParkingClimateTimer
from .utils import parse_weekdays

# Home Assistant sends an action's target as lists: entity_id: [...], or device_id: [...] when the car is picked.
_TARGET_SCHEMA = {
    vol.Exclusive(ATTR_VIN, "target"): cv.string,
    vol.Exclusive(ATTR_ENTITY_ID, "target"): cv.entity_ids,
    vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string]),
}

_HEATING_OPTIONS = {
    "unspecified": HeatingIntensity.UNSPECIFIED,
    "off": HeatingIntensity.OFF,
    "level1": HeatingIntensity.LEVEL1,
    "level2": HeatingIntensity.LEVEL2,
    "level3": HeatingIntensity.LEVEL3,
}


SERVICE_SCHEMAS: dict[str, vol.Schema] = {
    SERVICE_START_CLIMATE: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Optional("temperature"): vol.Coerce(float),
            vol.Optional("front_left_seat"): vol.In(list(_HEATING_OPTIONS)),
            vol.Optional("front_right_seat"): vol.In(list(_HEATING_OPTIONS)),
            vol.Optional("rear_left_seat"): vol.In(list(_HEATING_OPTIONS)),
            vol.Optional("rear_right_seat"): vol.In(list(_HEATING_OPTIONS)),
            vol.Optional("steering_wheel"): vol.In(list(_HEATING_OPTIONS)),
        }
    ),
    SERVICE_SET_CHARGE_TIMER: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Optional("start_time"): cv.time,
            vol.Optional("stop_time"): cv.time,
            vol.Optional("enabled"): cv.boolean,
        }
    ),
    SERVICE_CLEAR_CHARGE_TIMER: vol.Schema(_TARGET_SCHEMA),
    SERVICE_CREATE_CHARGE_LOCATION: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Required("alias"): cv.string,
            vol.Optional("amp_limit", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=80)),
            vol.Optional("minimum_soc", default=0): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
            vol.Optional("optimised_charging", default=False): cv.boolean,
        }
    ),
    SERVICE_UPDATE_CHARGE_LOCATION: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Required(ATTR_LOCATION_ID): cv.string,
            vol.Optional("alias"): cv.string,
            vol.Optional("amp_limit"): vol.All(vol.Coerce(int), vol.Range(min=0, max=80)),
            vol.Optional("minimum_soc"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
            vol.Optional("optimised_charging"): cv.boolean,
        }
    ),
    SERVICE_DELETE_CHARGE_LOCATION: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Required(ATTR_LOCATION_ID): cv.string,
        }
    ),
    SERVICE_SCHEDULE_OTA: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Optional("delay_minutes", default=0): vol.All(vol.Coerce(int), vol.Range(min=0)),
        }
    ),
    SERVICE_CANCEL_OTA: vol.Schema(_TARGET_SCHEMA),
    SERVICE_DELETE_CLIMATE_TIMER: vol.Schema(
        {
            **_TARGET_SCHEMA,
            vol.Optional(ATTR_TIMER_ID): cv.string,
        }
    ),
    SERVICE_SET_CLIMATE_TIMER: vol.Schema(
        {
            vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
            vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional(ATTR_VIN): cv.string,
            vol.Required("ready_at"): cv.time,
            vol.Required("weekdays"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("repeat", default=False): cv.boolean,
            vol.Optional("activated", default=True): cv.boolean,
        }
    ),
    SERVICE_CHANGE_CLIMATE_TIMER: vol.Schema(
        {
            vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
            vol.Optional("ready_at"): cv.time,
            vol.Optional("weekdays"): vol.All(cv.ensure_list, [cv.string]),
            vol.Optional("repeat"): cv.boolean,
            vol.Optional("activated"): cv.boolean,
        }
    ),
}


def async_register_services(hass: HomeAssistant) -> None:
    """Register Polestar services."""
    if hass.services.has_service(DOMAIN, SERVICE_START_CLIMATE):
        return

    def bind(handler):
        async def _wrapped(call: ServiceCall) -> None:
            await handler(hass, call)

        return _wrapped

    hass.services.async_register(
        DOMAIN,
        SERVICE_START_CLIMATE,
        bind(_async_handle_start_climate),
        schema=SERVICE_SCHEMAS[SERVICE_START_CLIMATE],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_CHARGE_TIMER,
        bind(_async_handle_set_charge_timer),
        schema=SERVICE_SCHEMAS[SERVICE_SET_CHARGE_TIMER],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CLEAR_CHARGE_TIMER,
        bind(_async_handle_clear_charge_timer),
        schema=SERVICE_SCHEMAS[SERVICE_CLEAR_CHARGE_TIMER],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CREATE_CHARGE_LOCATION,
        bind(_async_handle_create_charge_location),
        schema=SERVICE_SCHEMAS[SERVICE_CREATE_CHARGE_LOCATION],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_CHARGE_LOCATION,
        bind(_async_handle_update_charge_location),
        schema=SERVICE_SCHEMAS[SERVICE_UPDATE_CHARGE_LOCATION],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_CHARGE_LOCATION,
        bind(_async_handle_delete_charge_location),
        schema=SERVICE_SCHEMAS[SERVICE_DELETE_CHARGE_LOCATION],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SCHEDULE_OTA,
        bind(_async_handle_schedule_ota),
        schema=SERVICE_SCHEMAS[SERVICE_SCHEDULE_OTA],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_OTA,
        bind(_async_handle_cancel_ota),
        schema=SERVICE_SCHEMAS[SERVICE_CANCEL_OTA],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_CLIMATE_TIMER,
        bind(_async_handle_delete_climate_timer),
        schema=SERVICE_SCHEMAS[SERVICE_DELETE_CLIMATE_TIMER],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_CLIMATE_TIMER,
        bind(_async_handle_set_climate_timer),
        schema=SERVICE_SCHEMAS[SERVICE_SET_CLIMATE_TIMER],
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CHANGE_CLIMATE_TIMER,
        bind(_async_handle_change_climate_timer),
        schema=SERVICE_SCHEMAS[SERVICE_CHANGE_CLIMATE_TIMER],
    )


def async_unregister_services(hass: HomeAssistant) -> None:
    """Unregister Polestar services when the last entry unloads."""
    for service_name in SERVICE_SCHEMAS:
        if hass.services.has_service(DOMAIN, service_name):
            hass.services.async_remove(DOMAIN, service_name)


def _iter_coordinators(hass: HomeAssistant) -> list[PolestarCoordinator]:
    """Return all active coordinators."""
    coordinators: list[PolestarCoordinator] = []
    for value in hass.data.get(DOMAIN, {}).values():
        if not isinstance(value, dict):
            continue
        coordinators.extend(value.get("coordinators", {}).values())
    return coordinators


def _normalise_service_data(call: ServiceCall) -> dict[str, Any]:
    """Return service data with entity target merged in when present."""
    data = dict(call.data)
    target = getattr(call, "target", None) or {}
    entity_id = target.get("entity_id")
    if entity_id is not None and ATTR_ENTITY_ID not in data:
        data[ATTR_ENTITY_ID] = entity_id
    return data


def _resolve_entity_id(value: Any) -> str | None:
    """Extract a single entity id from a service payload value."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple, set)):
        if len(value) != 1:
            raise ServiceValidationError("Exactly one entity_id must be provided")
        first = next(iter(value))
        if not isinstance(first, str):
            raise ServiceValidationError("entity_id must be a string")
        return first
    raise ServiceValidationError("entity_id must be a string or a single-item list")


def _resolve_coordinator(hass: HomeAssistant, data: dict[str, Any]) -> PolestarCoordinator:
    """The one car an action is for: by VIN, entity or device."""
    if device_ids := data.get(ATTR_DEVICE_ID):
        if data.get(ATTR_VIN) or data.get(ATTR_ENTITY_ID):
            raise ServiceValidationError("Target either the car or one of its entities, not both")
        if len(device_ids) != 1:
            raise ServiceValidationError("Target exactly one car")
        device = dr.async_get(hass).async_get(device_ids[0])
        vins = {ident for domain, ident in (device.identifiers if device else ()) if domain == DOMAIN}
        for coordinator in _iter_coordinators(hass):
            if coordinator.vehicle.vin in vins:
                return coordinator
        raise ServiceValidationError(f"Device {device_ids[0]} is not a Polestar car")

    vin = data.get(ATTR_VIN)
    entity_id = _resolve_entity_id(data.get(ATTR_ENTITY_ID))

    if vin:
        for coordinator in _iter_coordinators(hass):
            if coordinator.vehicle.vin == vin:
                return coordinator
        raise ServiceValidationError(f"Unknown Polestar VIN: {vin}")

    if entity_id:
        entity_entry = er.async_get(hass).async_get(entity_id)
        if entity_entry is None:
            raise ServiceValidationError(f"Unknown entity_id: {entity_id}")

        for coordinator in _iter_coordinators(hass):
            if entity_entry.unique_id.startswith(f"{coordinator.vehicle.vin}_"):
                return coordinator

        raise ServiceValidationError(f"Entity {entity_id} is not managed by the Polestar integration")

    raise ServiceValidationError("Target a Polestar car or one of its entities, or give its VIN")


def _slot_from_entity_id(hass: HomeAssistant, coordinator: PolestarCoordinator, entity_id: str) -> int | None:
    """The 0-based timer slot of a Climate timer switch or Parking climate timer calendar."""
    entity_entry = er.async_get(hass).async_get(entity_id)
    if entity_entry is None:
        return None
    suffix = entity_entry.unique_id.removeprefix(f"{coordinator.vehicle.vin}_")
    if not suffix.startswith(("parking_climate_timer_", "climate_timer_")):
        return None
    try:
        return int(suffix.rsplit("_", 1)[1]) - 1
    except ValueError:
        return None


def _timer_id_from_entity_id(hass: HomeAssistant, coordinator: PolestarCoordinator, entity_id: str) -> str | None:
    """Resolve a parking climate timer id from a Climate timer switch or a timer calendar."""
    slot = _slot_from_entity_id(hass, coordinator, entity_id)
    if slot is None:
        return None

    timers = sorted(coordinator.data.climate_timers if coordinator.data else [], key=lambda timer: timer.index)
    for timer in timers:
        if timer.index == slot:
            return timer.timer_id
    return None


async def _async_handle_start_climate(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    await coordinator.async_start_climate(
        temperature=data.get("temperature"),
        front_left_seat=_HEATING_OPTIONS.get(data.get("front_left_seat")),
        front_right_seat=_HEATING_OPTIONS.get(data.get("front_right_seat")),
        rear_left_seat=_HEATING_OPTIONS.get(data.get("rear_left_seat")),
        rear_right_seat=_HEATING_OPTIONS.get(data.get("rear_right_seat")),
        steering_wheel=_HEATING_OPTIONS.get(data.get("steering_wheel")),
    )


async def _async_handle_set_charge_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    if not any(key in data for key in ("start_time", "stop_time", "enabled")):
        raise ServiceValidationError("At least one of start_time, stop_time, or enabled must be provided")
    await coordinator.async_set_charge_timer(
        start=data.get("start_time"),
        stop=data.get("stop_time"),
        activated=data.get("enabled"),
    )


async def _async_handle_clear_charge_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    coordinator = _resolve_coordinator(hass, _normalise_service_data(call))
    await coordinator.async_clear_charge_timer()


def _check_amp_limit(coordinator: PolestarCoordinator, amps: int | None) -> None:
    """Refuse an amp limit above what the car's record allows (0 means "no limit")."""
    high = getattr(coordinator.vehicle, "amp_limit_max", None)
    if amps and high and amps > high:
        raise ServiceValidationError(f"amp_limit {amps} A is above this car's maximum of {high} A")


async def _async_handle_create_charge_location(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    _check_amp_limit(coordinator, data["amp_limit"])
    await coordinator.async_create_charge_location(
        alias=data["alias"],
        amp_limit=data["amp_limit"],
        minimum_soc=data["minimum_soc"],
        optimised_charging=data["optimised_charging"],
    )


async def _async_handle_update_charge_location(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    _check_amp_limit(coordinator, data.get("amp_limit"))
    await coordinator.async_update_charge_location(
        location_id=data[ATTR_LOCATION_ID],
        alias=data.get("alias"),
        amp_limit=data.get("amp_limit"),
        minimum_soc=data.get("minimum_soc"),
        optimised_charging=data.get("optimised_charging"),
    )


async def _async_handle_delete_charge_location(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    await coordinator.async_delete_charge_location(data[ATTR_LOCATION_ID])


async def _async_handle_schedule_ota(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    await coordinator.async_schedule_ota(relative_time=data["delay_minutes"] * 60)


async def _async_handle_cancel_ota(hass: HomeAssistant, call: ServiceCall) -> None:
    coordinator = _resolve_coordinator(hass, _normalise_service_data(call))
    await coordinator.async_cancel_ota()


async def _async_handle_delete_climate_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    timer_id = data.get(ATTR_TIMER_ID)
    entity_id = _resolve_entity_id(data.get(ATTR_ENTITY_ID))
    if timer_id is None and entity_id is not None:
        timer_id = _timer_id_from_entity_id(hass, coordinator, entity_id)
    if timer_id is None:
        raise HomeAssistantError(
            "timer_id is required unless entity_id targets a Polestar Climate timer switch or timer calendar"
        )
    await coordinator.async_delete_climate_timer(timer_id)


async def _async_handle_set_climate_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    """Add a new timer in the car's first empty slot.

    The target only says which car: the car itself or any of its entities (a Climate timer switch, say). It
    always adds; to change a timer, edit it in its calendar or switch it on or off. The car itself puts a new
    timer in its first free slot whatever slot it is sent, so a target can't choose one either.
    """
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    coordinator.check_can_add_climate_timer()
    try:
        weekdays = parse_weekdays(data["weekdays"])
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err
    slot = coordinator.first_free_climate_timer_slot()
    if slot is None:
        raise ServiceValidationError(
            f"All {coordinator.climate_timer_slots} climate timer slots are in use: delete one first "
            "(delete_climate_timer, or delete it in its calendar)"
        )
    ready_at = data["ready_at"]
    await coordinator.async_set_climate_timer(
        ParkingClimateTimer(
            timer_id="",
            index=slot,
            ready_at_hour=ready_at.hour,
            ready_at_minute=ready_at.minute,
            activated=data["activated"],
            repeat=data["repeat"],
            weekdays=weekdays,
        )
    )


async def _async_handle_change_climate_timer(hass: HomeAssistant, call: ServiceCall) -> None:
    """Change the timer of the targeted Climate timer switch or timer calendar, in place.

    Only the fields given change; the rest stay as they are. On a car with one timer slot (a Polestar 4) this
    is how its timer changes, since set_climate_timer only adds.
    """
    data = _normalise_service_data(call)
    coordinator = _resolve_coordinator(hass, data)
    entity_id = _resolve_entity_id(data.get(ATTR_ENTITY_ID))
    slot = _slot_from_entity_id(hass, coordinator, entity_id) if entity_id else None
    if slot is None:
        raise ServiceValidationError("Target a Polestar Climate timer switch or timer calendar")
    current = coordinator.climate_timer_in_slot(slot)
    if current is None:
        raise ServiceValidationError(f"Climate timer slot {slot + 1} is empty: add a timer with set_climate_timer")
    changes: dict[str, Any] = {}
    if (ready_at := data.get("ready_at")) is not None:
        changes.update(ready_at_hour=ready_at.hour, ready_at_minute=ready_at.minute)
    if (days := data.get("weekdays")) is not None:
        try:
            changes["weekdays"] = parse_weekdays(days)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
    for field in ("repeat", "activated"):
        if data.get(field) is not None:
            changes[field] = data[field]
    if not changes:
        raise ServiceValidationError("Give at least one of ready_at, weekdays, repeat or activated to change")
    await coordinator.async_set_climate_timer(replace(current, **changes), name="Change climate timer")
