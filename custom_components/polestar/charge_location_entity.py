"""Entities for the settings of each saved charge location."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback


class ChargeLocationEntity:
    """Mixin for one setting of one saved charge location. Put it before the entity base classes.

    Unavailable once the location is no longer among the saved ones. Named after the location's alias as it was when
    the entity was added; a rename shows after a reload.
    """

    required_fetch = "charge_locations"

    def _init_location(self, location: Any, key: str) -> None:
        self._location_id = location.location_id
        self._attr_translation_placeholders = {"location": location.location_alias or "Saved location"}
        vin = self._vehicle.vin  # type: ignore[attr-defined]
        self._attr_unique_id = f"{vin}_charge_location_{location.location_id}_{key}"

    @property
    def _location(self) -> Any:
        data = self.coordinator.data  # type: ignore[attr-defined]
        for location in (data.charge_locations if data else None) or ():
            if location.location_id == self._location_id:
                return location
        return None

    @property
    def available(self) -> bool:
        return super().available and self._location is not None  # type: ignore[misc]

    async def _async_change(self, value: Any, **change: Any) -> None:
        """Show ``value`` at once and send the change."""
        self._set_optimistic(value)  # type: ignore[attr-defined]
        try:
            await self.coordinator.async_update_charge_location(  # type: ignore[attr-defined]
                location_id=self._location_id, **change
            )
        except Exception:
            self._clear_optimistic()  # type: ignore[attr-defined]
            raise


def async_add_charge_location_entities(
    entry: Any,
    coordinator: Any,
    async_add_entities: Callable[[list[Any]], None],
    factory: Callable[[Any], Iterable[Any]],
) -> None:
    """Add ``factory(location)`` for each saved charge location, now and as new ones are saved."""
    added: set[str] = set()

    @callback
    def _check() -> None:
        entities: list[Any] = []
        for location in (coordinator.data.charge_locations if coordinator.data else None) or ():
            new = [entity for entity in factory(location) if entity.unique_id not in added]
            added.update(entity.unique_id for entity in new)
            entities.extend(new)
        if entities:
            async_add_entities(entities)

    _check()
    entry.async_on_unload(coordinator.async_add_listener(_check))
