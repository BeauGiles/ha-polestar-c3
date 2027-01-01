"""Number platform for Polestar integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .charge_location_entity import ChargeLocationEntity, async_add_charge_location_entities
from .const import DOMAIN
from .coordinator import PolestarCoordinator
from .entity import OptimisticStateMixin, PolestarEntity, async_filter_supported_entities
from .utils import updated_at_attributes
from polestar_api.models.charging import ChargeTargetLevelSettingType
from polestar_api.models.parking_climate_timer import ParkingClimateTimerSettings

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class PolestarNumberDescription(NumberEntityDescription):
    """Number description with value extractor and setter."""

    value_fn: Callable[[PolestarCoordinator], float | None]
    set_fn: Callable[[PolestarCoordinator, float], Awaitable[Any] | None]
    restore_state: bool = False
    fetch_attr: str | None = None
    attrs_fn: Callable[[PolestarCoordinator], dict[str, Any]] | None = None


def _target_soc_attributes(target: Any) -> dict[str, Any]:
    """When and by whom the target was changed, and ``pending_target`` while the car hasn't confirmed a new one."""
    attrs = updated_at_attributes(getattr(target, "updated_at", 0), getattr(target, "source", ""))
    if pending := getattr(target, "pending_level", None):
        attrs["pending_target"] = pending
    return attrs


NUMBERS: tuple[PolestarNumberDescription, ...] = (
    PolestarNumberDescription(
        key="target_soc",
        translation_key="target_soc",
        icon="mdi:battery-charging-high",
        native_unit_of_measurement=PERCENTAGE,
        native_min_value=20,
        native_max_value=100,
        native_step=10,
        value_fn=lambda c: c.data.target_soc.target_level if c.data and c.data.target_soc else None,
        set_fn=lambda c, val: c.async_set_target_soc(int(val)),
        attrs_fn=lambda c: _target_soc_attributes(c.data.target_soc) if c.data else {},
    ),
    PolestarNumberDescription(
        key="amp_limit",
        fetch_attr="amp_limit",
        translation_key="amp_limit",
        icon="mdi:current-ac",
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        native_min_value=6,
        native_max_value=32,
        native_step=1,
        value_fn=lambda c: c.data.amp_limit.amperage_limit if c.data and c.data.amp_limit else None,
        set_fn=lambda c, val: c.async_set_amp_limit(int(val)),
        attrs_fn=lambda c: updated_at_attributes(getattr(c.data.amp_limit, "updated_at", 0), getattr(c.data.amp_limit, "source", ""))
        if c.data
        else {},
    ),
    PolestarNumberDescription(
        key="climate_target_temperature",
        fetch_attr="climate_settings",
        translation_key="climate_target_temperature",
        icon="mdi:thermometer-auto",
        device_class=NumberDeviceClass.TEMPERATURE,
        entity_category=EntityCategory.CONFIG,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=0,
        native_max_value=30,
        native_step=0.5,
        value_fn=lambda c: (
            c.data.climate.target_temperature_celsius
            if c.data and c.data.climate and c.data.climate.target_temperature_celsius is not None
            else c.climate_preferences.target_temperature
        ),
        set_fn=lambda c, val: None,
        restore_state=True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Polestar number entities."""
    data = hass.data[DOMAIN][entry.entry_id]
    for coordinator in data["coordinators"].values():
        entities = []
        for desc in NUMBERS:
            entities.append(PolestarNumber(coordinator, desc))
        entities.append(PolestarTimerTemperatureNumber(coordinator))
        async_add_entities(async_filter_supported_entities(hass, coordinator, "number", entities))
        async_add_charge_location_entities(
            entry,
            coordinator,
            async_add_entities,
            lambda location, coordinator=coordinator: (
                PolestarChargeLocationMinSocNumber(coordinator, location),
                PolestarChargeLocationAmpLimitNumber(coordinator, location),
            ),
        )


class PolestarNumber(OptimisticStateMixin, PolestarEntity, RestoreEntity, NumberEntity):
    """Polestar number entity."""

    entity_description: PolestarNumberDescription

    def __init__(self, coordinator: PolestarCoordinator, description: PolestarNumberDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self.required_fetch = description.fetch_attr
        self._attr_unique_id = f"{self._vehicle.vin}_{description.key}"

    async def async_added_to_hass(self) -> None:
        """Restore helper state for non-API-backed number entities."""
        await super().async_added_to_hass()
        if not self.entity_description.restore_state:
            return

        last_state = await self.async_get_last_state()
        if last_state is None or last_state.state in {"unknown", "unavailable"}:
            return

        try:
            restored = float(last_state.state)
        except ValueError:
            return

        if self.entity_description.key == "climate_target_temperature":
            self.coordinator.climate_preferences.target_temperature = restored

    @property
    def available(self) -> bool:
        if self.entity_description.key == "target_soc":
            # The slider only sets a value in CUSTOM mode; lock it otherwise.
            # The Target SOC sensor still shows the active target value.
            mode = self.coordinator.target_soc_setting_type
            if mode is not None and mode != ChargeTargetLevelSettingType.CUSTOM:
                return False
        return super().available

    @property
    def native_min_value(self) -> float:
        if self.entity_description.key == "target_soc" and self._vehicle.target_soc_min:
            # The car's own limit (40 % on a Polestar 2). It refuses anything lower.
            return float(self._vehicle.target_soc_min)
        if self.entity_description.key == "amp_limit" and self._vehicle.amp_limit_min:
            return float(self._vehicle.amp_limit_min)
        return super().native_min_value

    @property
    def native_max_value(self) -> float:
        if self.entity_description.key == "amp_limit" and self._vehicle.amp_limit_max:
            # The car's own limit: 32 A in Australia, up to 48 A on North American cars.
            return float(self._vehicle.amp_limit_max)
        return super().native_max_value

    @property
    def native_value(self) -> float | None:
        try:
            real_value = self.entity_description.value_fn(self.coordinator)
        except (AttributeError, TypeError):
            return None
        return self._resolve_optimistic(real_value)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        if fn is None:
            return None
        try:
            return fn(self.coordinator) or None
        except (AttributeError, TypeError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        if self.entity_description.key == "climate_target_temperature":
            self.coordinator.climate_preferences.target_temperature = value
            self._set_optimistic(value)
            await self.coordinator.async_update_running_climate("temperature")
            return

        self._set_optimistic(value)
        result = self.entity_description.set_fn(self.coordinator, value)
        if result is not None:
            try:
                await result
            except Exception:
                self._clear_optimistic()
                raise


class PolestarTimerTemperatureNumber(OptimisticStateMixin, PolestarEntity, NumberEntity):
    """API-backed number entity for parking climate timer target temperature."""

    _attr_translation_key = "timer_target_temperature"
    _attr_icon = "mdi:thermometer-auto"
    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = 15.0
    _attr_native_max_value = 30.0
    _attr_native_step = 0.5
    required_fetch = "climate_timer_settings"

    def __init__(self, coordinator: PolestarCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._vehicle.vin}_timer_target_temperature"

    @property
    def _settings(self) -> ParkingClimateTimerSettings | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.climate_timer_settings

    @property
    def available(self) -> bool:
        return super().available and self._settings is not None

    @property
    def native_value(self) -> float | None:
        settings = self._settings
        if settings is None:
            return None
        return self._resolve_optimistic(settings.temperature_celsius)

    async def async_set_native_value(self, value: float) -> None:
        if self._settings is None:
            return
        self._set_optimistic(value)
        try:
            await self.coordinator.async_change_climate_timer_settings(
                lambda settings: replace(settings, temperature_celsius=value, is_temperature_requested=True)
            )
        except Exception:
            self._clear_optimistic()
            raise


class PolestarChargeLocationMinSocNumber(ChargeLocationEntity, OptimisticStateMixin, PolestarEntity, NumberEntity):
    """The level the car charges to straight away at a saved location, before following its schedule."""

    _attr_translation_key = "charge_location_minimum_soc"
    _attr_icon = "mdi:battery-arrow-up"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_native_min_value = 0
    _attr_native_step = 1

    def __init__(self, coordinator: PolestarCoordinator, location: Any) -> None:
        super().__init__(coordinator)
        self._init_location(location, "minimum_soc")

    @property
    def native_max_value(self) -> float:
        return float(getattr(self._vehicle, "charge_location_min_soc_max", None) or 100)

    @property
    def native_value(self) -> float | None:
        location = self._location
        return None if location is None else self._resolve_optimistic(location.minimum_soc)

    async def async_set_native_value(self, value: float) -> None:
        await self._async_change(int(value), minimum_soc=int(value))


class PolestarChargeLocationAmpLimitNumber(ChargeLocationEntity, OptimisticStateMixin, PolestarEntity, NumberEntity):
    """The charging current limit at a saved location; unknown while none is set."""

    _attr_translation_key = "charge_location_amp_limit"
    _attr_icon = "mdi:current-ac"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_step = 1

    def __init__(self, coordinator: PolestarCoordinator, location: Any) -> None:
        super().__init__(coordinator)
        self._init_location(location, "amp_limit")

    @property
    def native_min_value(self) -> float:
        return float(self._vehicle.amp_limit_min or 6)

    @property
    def native_max_value(self) -> float:
        return float(self._vehicle.amp_limit_max or 32)

    @property
    def native_value(self) -> float | None:
        location = self._location
        return None if location is None else self._resolve_optimistic(location.amp_limit or None)

    async def async_set_native_value(self, value: float) -> None:
        await self._async_change(int(value), amp_limit=int(value))
