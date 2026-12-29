"""Does this car report a live position while it is driven?

The Location tracker is only created for a car that does. A car that reports only where it parked gives the same
position all through a drive.
"""

from __future__ import annotations

from typing import Any

from .geocode import distance_m

# Readings count once the drive has lasted this long: just after parking or setting off, the live and parked
# positions can differ for a minute or two on a car with no live position.
DRIVING_SECONDS = 120.0
# How far apart two positions must be. More than GPS drift.
MOVED_METRES = 200.0


def _position(location: Any) -> tuple[float, float] | None:
    coord = getattr(location, "coordinate", None)
    lat, lon = getattr(coord, "latitude", None), getattr(coord, "longitude", None)
    if lat is None or lon is None or not (lat or lon):
        return None
    return lat, lon


class LiveLocationWatch:
    """Looks for the position moving during one drive."""

    def __init__(self) -> None:
        self._since: float | None = None
        self._first: tuple[float, float] | None = None

    def seen(self, now: float, *, driving: bool, location: Any, parked: Any) -> bool:
        """``location`` is a new live reading, or None. True once two readings from the same drive, both away
        from the parked spot, are also away from each other."""
        if not driving:
            self._since = self._first = None
            return False
        if self._since is None:
            self._since = now
        position = _position(location)
        if position is None or now - self._since < DRIVING_SECONDS:
            return False
        parked_at = _position(parked)
        if parked_at is not None and distance_m(*position, *parked_at) <= MOVED_METRES:
            return False
        if self._first is None:
            self._first = position
            return False
        return distance_m(*position, *self._first) > MOVED_METRES
