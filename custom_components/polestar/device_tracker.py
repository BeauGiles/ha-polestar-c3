"""Device tracker platform for Polestar integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import PolestarEntity, async_remove_registered_entities
from .zone_only import zones_containing

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PolestarTrackerDescription(EntityDescription):
    """Tracker description."""

    data_attr: str = ""


LIVE_KEY = "location"

TRACKERS: tuple[PolestarTrackerDescription, ...] = (
    PolestarTrackerDescription(key=LIVE_KEY, translation_key="location", data_attr="location"),
    PolestarTrackerDescription(key="parked_location", translation_key="parked_location", data_attr="parked_location"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Polestar device trackers.

    Every car has Parked location. Location is added once the car has given a live position while driving.
    """
    data = hass.data[DOMAIN][entry.entry_id]
    for coordinator in data["coordinators"].values():
        async_add_entities(
            [PolestarDeviceTracker(coordinator, d) for d in TRACKERS if d.key != LIVE_KEY or coordinator.live_location]
        )
        if not coordinator.live_location:
            # Earlier versions gave every car the tracker.
            async_remove_registered_entities(hass, "device_tracker", [f"{coordinator.vehicle.vin}_{LIVE_KEY}"])
            _add_when_live(entry, coordinator, async_add_entities)


def _add_when_live(entry: ConfigEntry, coordinator, async_add_entities: AddEntitiesCallback) -> None:
    added = False

    @callback
    def _check() -> None:
        nonlocal added
        if added or not coordinator.live_location:
            return
        added = True
        async_add_entities([PolestarDeviceTracker(coordinator, d) for d in TRACKERS if d.key == LIVE_KEY])

    entry.async_on_unload(coordinator.async_add_listener(_check))


class PolestarDeviceTracker(PolestarEntity, TrackerEntity):
    """Polestar GPS device tracker."""

    def __init__(self, coordinator, description: PolestarTrackerDescription) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{self._vehicle.vin}_{description.key}"

    @property
    def force_update(self) -> bool:
        """Write the state only when the position, its attributes or the zone change."""
        # TrackerEntity returns True for non-polling entities and ignores
        # _attr_force_update, so every coordinator update would reset last_changed.
        return False

    @property
    def source_type(self) -> SourceType:
        return SourceType.GPS

    @property
    def location_data(self):
        if self.coordinator.data is None:
            return None
        return getattr(self.coordinator.data, self.entity_description.data_attr)

    @property
    def _zone_only(self) -> bool:
        return getattr(self.coordinator, "zone_only", False)

    @property
    def in_zones(self) -> list[str] | None:
        """With Zone only location, the zones the car is in, in place of its coordinates."""
        if not self._zone_only:
            return None
        location = self.location_data
        coord = location.coordinate if location else None
        if coord is None or coord.latitude is None or coord.longitude is None:
            return None
        return zones_containing(self.hass, coord.latitude, coord.longitude)

    @property
    def latitude(self) -> float | None:
        if self._zone_only:
            return None
        location = self.location_data
        coord = location.coordinate if location else None
        return coord.latitude if coord else None

    @property
    def longitude(self) -> float | None:
        if self._zone_only:
            return None
        location = self.location_data
        coord = location.coordinate if location else None
        return coord.longitude if coord else None

    @property
    def extra_state_attributes(self) -> dict[str, int | None]:
        location = self.location_data
        if location is None or self._zone_only:
            return {}
        return {
            "heading": location.heading,
            "speed": location.speed,
            "altitude": location.altitude,
        }
