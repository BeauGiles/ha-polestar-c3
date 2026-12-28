"""Zone only location: the car's zone is reported, never its coordinates."""

from __future__ import annotations

from types import SimpleNamespace

from .test_device_tracker import _load_tracker


def _zone(entity_id, lat, lon, radius):
    return SimpleNamespace(entity_id=entity_id, attributes={"latitude": lat, "longitude": lon, "radius": radius})


ZONES = [_zone("zone.home", -33.8688, 151.2093, 100), _zone("zone.city", -33.87, 151.21, 5000),
         SimpleNamespace(entity_id="zone.bad", attributes={})]
HASS = SimpleNamespace(states=SimpleNamespace(async_all=lambda domain: ZONES))


def _trackers(monkeypatch, zone_only, lat=-33.8688, lon=151.2093):
    module = _load_tracker(monkeypatch)
    location = SimpleNamespace(
        coordinate=SimpleNamespace(latitude=lat, longitude=lon), heading=90, speed=0, altitude=12
    )
    coordinator = SimpleNamespace(
        vehicle=SimpleNamespace(vin="TESTVIN"),
        data=SimpleNamespace(location=location, parked_location=location),
        zone_only=zone_only,
    )
    trackers = [module.PolestarDeviceTracker(coordinator, d) for d in module.TRACKERS]
    for tracker in trackers:
        tracker.hass = HASS
    return trackers


def test_trackers_give_zones_and_no_position(monkeypatch):
    for tracker in _trackers(monkeypatch, True):
        assert (tracker.latitude, tracker.longitude, tracker.extra_state_attributes) == (None, None, {})
        assert tracker.in_zones == ["zone.home", "zone.city"]


def test_outside_every_zone_is_an_empty_list(monkeypatch):
    assert _trackers(monkeypatch, True, lat=10.0, lon=10.0)[0].in_zones == []


def test_off_by_default_keeps_the_position(monkeypatch):
    tracker = _trackers(monkeypatch, False)[0]
    assert (tracker.latitude, tracker.in_zones) == (-33.8688, None)
    assert tracker.extra_state_attributes["altitude"] == 12


def test_without_position_strips_nested_coordinates(monkeypatch):
    _trackers(monkeypatch, True)
    import sys

    zone_only = sys.modules["_polestar_unsupported_under_test.zone_only"]
    attrs = {"latitude": 1, "locations": [{"longitude": 2, "alias": "Home"}]}
    assert zone_only.without_position(attrs) == {"locations": [{"alias": "Home"}]}
