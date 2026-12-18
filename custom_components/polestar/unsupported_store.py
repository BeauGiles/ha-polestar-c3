"""Keep what a car answered "not supported" to across restarts, so startup doesn't ask again.

Saved per car (per config entry), not per model: two cars of one model can differ by software, market or access.
The daily re-probe and the Refresh button still ask again, so a feature added later is picked up.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.storage import Store

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

STORAGE_VERSION = 1


class UnsupportedStore:
    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.unsupported.{entry_id}")
        self._last: dict[str, Any] | None = None

    async def load(self) -> dict[str, Any] | None:
        data = await self._store.async_load()
        if isinstance(data, dict):
            self._last = {k: v for k, v in data.items() if k != "saved_at"}
            return data
        return None

    async def save_if_changed(self, learned: dict[str, Any]) -> None:
        if learned == self._last:
            return
        self._last = learned
        await self._store.async_save({**learned, "saved_at": time.time()})

    async def remove(self) -> None:
        await self._store.async_remove()
