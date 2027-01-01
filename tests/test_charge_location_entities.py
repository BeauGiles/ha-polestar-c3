"""Per-location charge settings entities: which are added, when they are available, and what a change sends."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from polestar_api.models.charge_location import ChargeLocation


def _load(monkeypatch):
    for name, attrs in (("homeassistant", {}), ("homeassistant.core", {"callback": lambda f: f})):
        module = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        monkeypatch.setitem(sys.modules, name, module)
    path = Path(__file__).parents[1] / "custom_components" / "polestar" / "charge_location_entity.py"
    spec = importlib.util.spec_from_file_location("_charge_location_entity_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _coordinator(*locations):
    listeners = []
    coordinator = SimpleNamespace(
        data=SimpleNamespace(charge_locations=list(locations)),
        async_add_listener=lambda listener: listeners.append(listener) or (lambda: None),
    )
    return coordinator, listeners


def test_each_location_is_added_once_and_new_ones_when_saved(monkeypatch):
    module = _load(monkeypatch)
    home, work = ChargeLocation(location_id="a"), ChargeLocation(location_id="b")
    coordinator, listeners = _coordinator(home)
    added = []

    module.async_add_charge_location_entities(
        SimpleNamespace(async_on_unload=lambda _: None),
        coordinator,
        added.extend,
        lambda location: [SimpleNamespace(unique_id=location.location_id)],
    )
    listeners[0]()
    coordinator.data.charge_locations = [home, work]
    listeners[0]()

    assert [entity.unique_id for entity in added] == ["a", "b"]


class _Base:
    available = True

    def __init__(self, coordinator):
        self.coordinator = coordinator
        self._vehicle = SimpleNamespace(vin="VIN1")
        self.shown = []

    def _set_optimistic(self, value):
        self.shown.append(value)

    def _clear_optimistic(self):
        self.shown.clear()


def _entity(module, coordinator, location):
    entity = type("Entity", (module.ChargeLocationEntity, _Base), {})(coordinator)
    entity._init_location(location, "minimum_soc")
    return entity


def test_unavailable_once_the_location_is_gone(monkeypatch):
    module = _load(monkeypatch)
    location = ChargeLocation(location_id="a", location_alias="Home")
    coordinator, _ = _coordinator(location)
    entity = _entity(module, coordinator, location)

    assert entity.available
    assert entity._attr_unique_id == "VIN1_charge_location_a_minimum_soc"
    assert entity._attr_translation_placeholders == {"location": "Home"}
    coordinator.data.charge_locations = []
    assert not entity.available


@pytest.mark.asyncio
async def test_a_refused_change_is_not_left_showing(monkeypatch):
    module = _load(monkeypatch)
    location = ChargeLocation(location_id="a")
    coordinator, _ = _coordinator(location)
    sent = []

    async def update(**change):
        sent.append(change)
        raise RuntimeError("refused")

    coordinator.async_update_charge_location = update
    entity = _entity(module, coordinator, location)

    with pytest.raises(RuntimeError):
        await entity._async_change(30, minimum_soc=30)

    assert sent == [{"location_id": "a", "minimum_soc": 30}]
    assert entity.shown == []
