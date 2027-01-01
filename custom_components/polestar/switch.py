"""Switch platform for Polestar integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from polestar_api.models.battery import ManualPreconditioningStatus
from polestar_api.models.charge_location import OptimisedChargingType
from polestar_api.models.common import Weekday

from dataclasses import replace

from .charge_location_entity import ChargeLocationEntity, async_add_charge_location_entities
from .const import DOMAIN
from .coordinator import PolestarCoordinator, PolestarVehicleData
from .entity import OptimisticStateMixin, PolestarEntity, async_filter_supported_entities
from .timer_slot import ClimateTimerSlotEntity
from .utils import (
    battery_preconditioning_attributes,
    charge_timer_active,
    climate_timer_label,
    climate_timer_name,
    climate_attributes,
    precleaning_attributes,
    serialize_parking_climate_timer,
    sync_attributes,
)

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class PolestarSwitchDescription(SwitchEntityDescription):
    """Switch description with on/off callables and state extractor."""

    is_on_fn: Callable[[PolestarVehicleData], bool | None]
    turn_on_fn: Callable[[PolestarCoordinator], Awaitable[Any]]
    turn_off_fn: Callable[[PolestarCoordinator], Awaitable[Any]]
    capability: str | None = None
    fetch_attr: str | None = None
    attrs_fn: Callable[[PolestarVehicleData], dict[str, Any]] | None = None


SWITCHES: tuple[PolestarSwitchDescription, ...] = (
    PolestarSwitchDescription(
        key="climate",
        translation_key="climate",
        icon="mdi:air-conditioner",
        is_on_fn=lambda d: d.climate.is_active if d.climate else None,
        turn_on_fn=lambda c: c.async_start_climate(only_if_off=True),
        turn_off_fn=lambda c: c.async_stop_climate(only_if_on=True),
        capability="climate",
        attrs_fn=lambda d: climate_attributes(d.climate),
    ),
    PolestarSwitchDescription(
        # The backend calls this "pre-cleaning" (invocation.InvocationService/PreCleaning); the app
        # and Volvo call it Air Purification. One switch, under the app's name. The separate
        # "Pre-cleaning" switch it used to duplicate was removed on 18 Nov 2026.
        key="air_purification",
        fetch_attr="precleaning",
        translation_key="air_purification",
        icon="mdi:air-purifier",
        is_on_fn=lambda d: d.precleaning.is_running if d.precleaning else None,
        turn_on_fn=lambda c: c.async_start_precleaning(),
        turn_off_fn=lambda c: c.async_stop_precleaning(),
        capability="precleaning",
        attrs_fn=lambda d: precleaning_attributes(d.precleaning),
    ),
    PolestarSwitchDescription(
        key="battery_preconditioning",
        fetch_attr="battery_preconditioning",
        translation_key="battery_preconditioning",
        icon="mdi:battery-heart-variant",
        is_on_fn=lambda d: (
            d.battery.manual_preconditioning.status == ManualPreconditioningStatus.ON
            if d.battery and d.battery.manual_preconditioning
            else None
        ),
        turn_on_fn=lambda c: c.async_start_battery_preconditioning(),
        turn_off_fn=lambda c: c.async_stop_battery_preconditioning(),
        capability="battery_preconditioning",
        attrs_fn=lambda d: battery_preconditioning_attributes(d.battery),
    ),
    PolestarSwitchDescription(
        key="charging",
        translation_key="charging",
        icon="mdi:ev-station",
        is_on_fn=lambda d: d.battery.is_charging if d.battery else None,
        turn_on_fn=lambda c: c.async_start_charging(),
        turn_off_fn=lambda c: c.async_stop_charging(),
        capability="charging",
    ),
    PolestarSwitchDescription(
        key="charge_timer",
        translation_key="charge_timer",
        icon="mdi:clock-outline",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda d: charge_timer_active(d.charge_timer),
        attrs_fn=lambda d: sync_attributes(getattr(getattr(d.charge_timer, "timer", None), "metadata", None)),
        turn_on_fn=lambda c: c.async_set_charge_timer(activated=True),
        turn_off_fn=lambda c: c.async_set_charge_timer(activated=False),
        capability="charge_timer",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Polestar switches."""
    data = hass.data[DOMAIN][entry.entry_id]
    for coordinator in data["coordinators"].values():
        entities: list[PolestarEntity] = [PolestarSwitch(coordinator, desc) for desc in SWITCHES]
        # One per timer slot; slots past what the car allows, and all with the Climate timers option off, are hidden.
        entities.extend(PolestarClimateTimerSwitch(coordinator, slot) for slot in range(8))
        if getattr(coordinator.vehicle, "max_climate_timers", None) == 1:
            entities.extend(_single_timer_switches(coordinator))
        async_add_entities(async_filter_supported_entities(hass, coordinator, "switch", entities))
        async_add_charge_location_entities(
            entry,
            coordinator,
            async_add_entities,
            lambda location, coordinator=coordinator: (
                (PolestarChargeLocationOptimisedSwitch(coordinator, location),)
                if location.available_optimised_charging != OptimisedChargingType.UNAVAILABLE
                else ()
            ),
        )


class PolestarSwitch(OptimisticStateMixin, PolestarEntity, SwitchEntity):
    """Polestar switch entity."""

    entity_description: PolestarSwitchDescription

    # Climatisation and pre-cleaning starts routinely take longer than a
    # minute to be reported back, so hold the shown value across the whole
    # post-command refresh window (see _POST_COMMAND_REFRESH_DELAYS) rather
    # than falling back to the pre-command snapshot partway through it.
    _OPTIMISTIC_TTL = 130.0

    def __init__(self, coordinator, description: PolestarSwitchDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self.required_fetch = description.fetch_attr
        self._attr_unique_id = f"{self._vehicle.vin}_{description.key}"
        self._hold_through_old_readings = description.key == "climate"

    @property
    def available(self) -> bool:
        """Return False if the car doesn't support this command."""
        cap = self.entity_description.capability
        if cap and not self.coordinator.is_command_supported(cap):
            return False
        return super().available

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        if fn is None or self.coordinator.data is None:
            return None
        return fn(self.coordinator.data) or None

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        try:
            real_value = self.entity_description.is_on_fn(self.coordinator.data)
        except (AttributeError, TypeError):
            return None
        return self._resolve_optimistic(real_value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._set_optimistic(True)
        try:
            await self.entity_description.turn_on_fn(self.coordinator)
        except Exception:
            self._clear_optimistic()
            raise

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._set_optimistic(False)
        try:
            await self.entity_description.turn_off_fn(self.coordinator)
        except Exception:
            self._clear_optimistic()
            raise


class PolestarClimateTimerSwitch(ClimateTimerSlotEntity, PolestarEntity, SwitchEntity):
    """One parking climate timer slot: on while its timer is switched on, as in the app's timer list.

    Named after its timer ("Climate 07:00 Mon–Fri") and hidden while the slot is empty. Turning it on or off resends
    the timer with only that changed. Unknown while the slot is empty (the set_climate_timer action or the slot's
    calendar fills it). Only with the Climate timers option on.
    """

    _attr_icon = "mdi:timer-cog-outline"
    # Under Configuration on the device page, not Controls: up to eight of them crowded the controls.
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PolestarCoordinator, slot: int) -> None:
        super().__init__(coordinator)
        self._slot = slot
        self.required_fetch = f"climate_timer_slot_{slot + 1}"
        self._max_timers = getattr(self._vehicle, "max_climate_timers", None)
        self._slot_object_id = climate_timer_label(slot, self._max_timers, "Climate timer")
        self._attr_translation_key = "climate_timer_single" if self._max_timers == 1 else "climate_timer"
        self._attr_unique_id = f"{self._vehicle.vin}_climate_timer_{slot + 1}"

    def _slot_name(self) -> str:
        return climate_timer_name(self.coordinator.climate_timer_in_slot(self._slot), self._slot, self._max_timers)

    @property
    def is_on(self) -> bool | None:
        timer = self.coordinator.climate_timer_in_slot(self._slot)
        return None if timer is None else timer.activated

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        timer = self.coordinator.climate_timer_in_slot(self._slot)
        if timer is None:
            return {"slot": self._slot + 1, "empty": True}
        return {"slot": self._slot + 1, "empty": False, **serialize_parking_climate_timer(timer)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_activated(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_activated(False)

    async def _set_activated(self, activated: bool) -> None:
        timer = self.coordinator.climate_timer_in_slot(self._slot)
        if timer is None:
            raise HomeAssistantError("This climate timer slot is empty. Use the set_climate_timer action to add one.")
        if self._max_timers == 1:
            # As the other controls of a one-timer car: a one-off timer moves to the next time the clock shows it.
            await self.coordinator.async_edit_climate_timer(dt_util.now(), activated=activated)
            return
        await self.coordinator.async_set_climate_timer(replace(timer, activated=activated))


_DAY_TRANSLATION_KEYS = {
    Weekday.MONDAY: "climate_timer_monday",
    Weekday.TUESDAY: "climate_timer_tuesday",
    Weekday.WEDNESDAY: "climate_timer_wednesday",
    Weekday.THURSDAY: "climate_timer_thursday",
    Weekday.FRIDAY: "climate_timer_friday",
    Weekday.SATURDAY: "climate_timer_saturday",
    Weekday.SUNDAY: "climate_timer_sunday",
}


def _single_timer_switches(coordinator: PolestarCoordinator) -> list[PolestarEntity]:
    """Repeat weekly and the days, as the app shows them for a car with one climate timer."""
    if getattr(coordinator.vehicle, "supports_repeated_climate_timers", None) is False:
        return []
    return [
        PolestarClimateTimerRepeatSwitch(coordinator),
        *(PolestarClimateTimerDaySwitch(coordinator, day) for day in Weekday if day != Weekday.UNSPECIFIED),
    ]


class PolestarClimateTimerRepeatSwitch(PolestarEntity, SwitchEntity):
    """The app's "Repeat weekly" on a car with one climate timer."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:repeat"
    _attr_translation_key = "climate_timer_repeat"
    required_fetch = "climate_timers"

    def __init__(self, coordinator: PolestarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_climate_timer_repeat"

    @property
    def is_on(self) -> bool | None:
        timer = self.coordinator.climate_timer_in_slot(0)
        return None if timer is None else timer.repeat

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_edit_climate_timer(dt_util.now(), repeat=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_edit_climate_timer(dt_util.now(), repeat=False)


class PolestarClimateTimerDaySwitch(PolestarEntity, SwitchEntity):
    """One of the app's day buttons; unavailable unless the timer repeats weekly."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:calendar-today"
    required_fetch = "climate_timers"

    def __init__(self, coordinator: PolestarCoordinator, day: Weekday) -> None:
        super().__init__(coordinator)
        self._day = day
        self._attr_translation_key = _DAY_TRANSLATION_KEYS[day]
        self._attr_unique_id = f"{self._vehicle.vin}_climate_timer_{day.name.lower()}"

    @property
    def available(self) -> bool:
        timer = self.coordinator.climate_timer_in_slot(0)
        return super().available and timer is not None and timer.repeat

    @property
    def is_on(self) -> bool | None:
        timer = self.coordinator.climate_timer_in_slot(0)
        return None if timer is None else self._day in timer.weekdays

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_edit_climate_timer(dt_util.now(), day=self._day, day_selected=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_edit_climate_timer(dt_util.now(), day=self._day, day_selected=False)


class PolestarChargeLocationOptimisedSwitch(ChargeLocationEntity, OptimisticStateMixin, PolestarEntity, SwitchEntity):
    """Optimised (smart) charging at a saved location, where the car offers it."""

    _attr_translation_key = "charge_location_optimised_charging"
    _attr_icon = "mdi:cash-clock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: PolestarCoordinator, location: Any) -> None:
        super().__init__(coordinator)
        self._init_location(location, "optimised_charging")

    @property
    def is_on(self) -> bool | None:
        location = self._location
        return None if location is None else self._resolve_optimistic(location.is_optimised_charging_enabled)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_change(True, optimised_charging=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_change(False, optimised_charging=False)
