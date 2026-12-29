"""Location is only added for a car that reports a live position while driven."""

from __future__ import annotations

from types import SimpleNamespace

from .test_device_tracker import _load_tracker

PARKED = (-33.8700, 151.2100)
ON_THE_ROAD = (-33.8500, 151.2100)
FURTHER = (-33.8300, 151.2100)


def _at(position):
    return SimpleNamespace(coordinate=SimpleNamespace(latitude=position[0], longitude=position[1]))


def _watch(monkeypatch):
    _load_tracker(monkeypatch)
    from _polestar_unsupported_under_test.live_location import LiveLocationWatch

    watch = LiveLocationWatch()

    def seen(now, position, *, driving=True, parked=PARKED):
        location = _at(position) if position else None
        return watch.seen(now, driving=driving, location=location, parked=_at(parked))

    return seen


def test_a_position_that_moves_during_a_drive_is_live(monkeypatch):
    seen = _watch(monkeypatch)
    assert not seen(0, PARKED)
    assert not seen(130, ON_THE_ROAD)
    assert seen(190, FURTHER)


def test_a_parked_only_car_is_not_live(monkeypatch):
    seen = _watch(monkeypatch)
    assert not any(seen(now, PARKED) for now in range(0, 3600, 60))


def test_one_stale_reading_is_not_live(monkeypatch):
    seen = _watch(monkeypatch)
    seen(0, None)
    assert not any(seen(now, ON_THE_ROAD) for now in range(130, 600, 60))


def test_the_first_two_minutes_do_not_count(monkeypatch):
    seen = _watch(monkeypatch)
    assert not seen(0, ON_THE_ROAD)
    assert not seen(60, FURTHER)


def test_readings_from_two_drives_are_not_compared(monkeypatch):
    seen = _watch(monkeypatch)
    seen(0, None)
    assert not seen(130, ON_THE_ROAD)
    assert not seen(200, ON_THE_ROAD, driving=False)
    seen(300, None)
    assert not seen(430, FURTHER)


def test_location_is_added_once_the_car_reports_live(monkeypatch):
    module = _load_tracker(monkeypatch)
    removed, added, listeners = [], [], []
    monkeypatch.setattr(module, "async_remove_registered_entities", lambda hass, domain, ids: removed.extend(ids))
    coordinator = SimpleNamespace(
        vehicle=SimpleNamespace(vin="TESTVIN"), data=None, live_location=False,
        async_add_listener=lambda listener: listeners.append(listener),
    )
    hass = SimpleNamespace(data={module.DOMAIN: {"entry": {"coordinators": {"TESTVIN": coordinator}}}})
    entry = SimpleNamespace(entry_id="entry", async_on_unload=lambda unsubscribe: None)

    import asyncio

    asyncio.run(module.async_setup_entry(hass, entry, added.extend))
    assert [t.entity_description.key for t in added] == ["parked_location"]
    assert removed == ["TESTVIN_location"]

    listeners[0]()
    assert len(added) == 1
    coordinator.live_location = True
    listeners[0]()
    listeners[0]()
    assert [t.entity_description.key for t in added] == ["parked_location", "location"]


def test_a_car_known_to_be_live_keeps_location(monkeypatch):
    module = _load_tracker(monkeypatch)
    removed, added = [], []
    monkeypatch.setattr(module, "async_remove_registered_entities", lambda hass, domain, ids: removed.extend(ids))
    coordinator = SimpleNamespace(vehicle=SimpleNamespace(vin="TESTVIN"), data=None, live_location=True)
    hass = SimpleNamespace(data={module.DOMAIN: {"entry": {"coordinators": {"TESTVIN": coordinator}}}})

    import asyncio

    asyncio.run(module.async_setup_entry(hass, SimpleNamespace(entry_id="entry"), added.extend))
    assert [t.entity_description.key for t in added] == ["location", "parked_location"]
    assert not removed
