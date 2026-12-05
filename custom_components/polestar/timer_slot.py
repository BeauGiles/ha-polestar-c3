"""Naming and hiding shared by the parking climate timer switches and calendars."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from .utils import climate_timer_in_slot


class ClimateTimerSlotEntity:
    """Mixin for a parking climate timer slot (switch or calendar): named after its timer, hidden while empty.

    The name follows the timer, as the app lists timers by time and days ("Climate 07:00 Mon–Fri"); the entity ID
    stays the slot's (``climate_timer_3``), so automations keep working when the timer changes. An empty slot is hidden
    rather than disabled, so the set_climate_timer action can still fill it, and is shown again once it holds a timer.
    A slot the user hid themselves is left alone. Put it before the entity base classes.
    """

    _slot: int
    _slot_object_id: str

    def _slot_name(self) -> str:
        raise NotImplementedError

    def _slot_empty(self) -> bool | None:
        """Whether the slot is empty; None while the timers haven't been read."""
        coordinator = self.coordinator  # type: ignore[attr-defined]
        if coordinator.data is None or not coordinator.has_read("climate_timers"):
            return None
        return climate_timer_in_slot(coordinator.data, self._slot) is None

    @property
    def name(self) -> str:
        return self._slot_name()

    @property
    def suggested_object_id(self) -> str:
        return self._slot_object_id

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()  # type: ignore[misc]
        self._sync_slot_hidden()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._sync_slot_hidden()
        super()._handle_coordinator_update()  # type: ignore[misc]

    @callback
    def _sync_slot_hidden(self) -> None:
        entry = getattr(self, "registry_entry", None)
        empty = self._slot_empty()
        if empty is None or entry is None or entry.hidden_by not in (None, er.RegistryEntryHider.INTEGRATION):
            return
        wanted = er.RegistryEntryHider.INTEGRATION if empty else None
        if entry.hidden_by != wanted:
            er.async_get(self.hass).async_update_entity(entry.entity_id, hidden_by=wanted)  # type: ignore[attr-defined]
