"""Climate timer switch: reads its slot through the real utils helper and flips only `activated`."""

from __future__ import annotations

import importlib.util
import sys
import types
from dataclasses import dataclass
from datetime import timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from polestar_api.models.common import Weekday
from polestar_api.models.parking_climate_timer import ParkingClimateTimer


class FakeHomeAssistantError(Exception):
    """Test stand-in for Home Assistant's service error."""


@dataclass(frozen=True, kw_only=True)
class FakeSwitchEntityDescription:
    key: str
    translation_key: str | None = None
    entity_category: str | None = None
    icon: str | None = None


class FakeSwitchEntity:
    """Stand-in for SwitchEntity."""


class FakeOptimisticStateMixin:
    """Stand-in for the integration's optimistic state mixin."""


class FakeEntity:
    def __init__(self, coordinator) -> None:
        self.coordinator = coordinator
        self._vehicle = coordinator.vehicle


class FakeCoordinator:
    def __init__(self, timers=()) -> None:
        self.vehicle = SimpleNamespace(vin="TESTVIN123", max_climate_timers=8)
        self.data = SimpleNamespace(climate_timers=list(timers))
        self.set_timers: list[ParkingClimateTimer] = []

    async def async_set_climate_timer(self, timer: ParkingClimateTimer) -> int:
        self.set_timers.append(timer)
        return 1


def _stub_module(monkeypatch, name: str, **attributes):
    module = types.ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _load(monkeypatch, name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def _load_switch(monkeypatch):
    for name in ("homeassistant", "homeassistant.components", "homeassistant.helpers"):
        _stub_module(monkeypatch, name)
    _stub_module(
        monkeypatch,
        "homeassistant.components.switch",
        SwitchEntity=FakeSwitchEntity,
        SwitchEntityDescription=FakeSwitchEntityDescription,
    )
    _stub_module(monkeypatch, "homeassistant.config_entries", ConfigEntry=object)
    _stub_module(monkeypatch, "homeassistant.core", HomeAssistant=object)
    _stub_module(monkeypatch, "homeassistant.exceptions", HomeAssistantError=FakeHomeAssistantError)
    _stub_module(monkeypatch, "homeassistant.helpers.entity", EntityCategory=SimpleNamespace(CONFIG="config"))
    _stub_module(monkeypatch, "homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    _stub_module(
        monkeypatch,
        "homeassistant.util",
        dt=SimpleNamespace(DEFAULT_TIME_ZONE=timezone.utc, as_local=lambda value: value),
    )

    package_name = "_polestar_switch_under_test"
    component_dir = Path(__file__).parents[1] / "custom_components" / "polestar"
    package = types.ModuleType(package_name)
    package.__path__ = [str(component_dir)]
    monkeypatch.setitem(sys.modules, package_name, package)
    _stub_module(monkeypatch, f"{package_name}.const", DOMAIN="polestar")
    _stub_module(
        monkeypatch,
        f"{package_name}.coordinator",
        PolestarCoordinator=FakeCoordinator,
        PolestarVehicleData=object,
    )
    _stub_module(
        monkeypatch,
        f"{package_name}.entity",
        PolestarEntity=FakeEntity,
        OptimisticStateMixin=FakeOptimisticStateMixin,
        async_filter_supported_entities=lambda *args, **kwargs: [],
    )
    # The real helpers: a stub here is what let switch.py call a helper that no longer existed.
    _load(monkeypatch, f"{package_name}.utils", component_dir / "utils.py")
    return _load(monkeypatch, f"{package_name}.switch", component_dir / "switch.py")


def _timer(**changes) -> ParkingClimateTimer:
    values = dict(timer_id="a", index=1, ready_at_hour=7, activated=True, repeat=True, weekdays=(Weekday.MONDAY,))
    values.update(changes)
    return ParkingClimateTimer(**values)


def test_a_slot_with_a_timer_reports_it(monkeypatch):
    switch = _load_switch(monkeypatch)
    entity = switch.PolestarClimateTimerSwitch(FakeCoordinator((_timer(activated=False),)), 1)

    assert entity.is_on is False
    assert entity.extra_state_attributes["empty"] is False
    assert entity.extra_state_attributes["slot"] == 2
    assert entity._attr_entity_registry_enabled_default is True


def test_an_empty_slot_is_unknown_and_off_by_default(monkeypatch):
    switch = _load_switch(monkeypatch)
    entity = switch.PolestarClimateTimerSwitch(FakeCoordinator((_timer(),)), 0)

    assert entity.is_on is None
    assert entity.extra_state_attributes == {"slot": 1, "empty": True}
    assert entity._attr_entity_registry_enabled_default is False


async def test_turning_off_resends_the_timer_with_only_activated_changed(monkeypatch):
    switch = _load_switch(monkeypatch)
    coordinator = FakeCoordinator((_timer(),))
    entity = switch.PolestarClimateTimerSwitch(coordinator, 1)

    await entity.async_turn_off()

    assert coordinator.set_timers == [_timer(activated=False)]


async def test_turning_on_an_empty_slot_is_refused(monkeypatch):
    switch = _load_switch(monkeypatch)
    entity = switch.PolestarClimateTimerSwitch(FakeCoordinator(), 3)

    with pytest.raises(FakeHomeAssistantError, match="empty"):
        await entity.async_turn_on()
