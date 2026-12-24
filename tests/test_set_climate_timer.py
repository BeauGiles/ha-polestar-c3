"""set_climate_timer always adds a new timer, in the car's first empty slot; the target only says which car.
change_climate_timer changes the targeted timer in place."""

from __future__ import annotations

import importlib.util
import sys
import types
from datetime import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from polestar_api.models.parking_climate_timer import ParkingClimateTimer

from .test_unsupported_entities import FakeRegistry, FakeVehicle, _coordinator, _load

COMPONENT = Path(__file__).parents[1] / "custom_components" / "polestar"


class ServiceValidationError(Exception):
    pass


def _stub(monkeypatch, name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def _passthrough(*args, **kwargs):
    return args[0] if args else None


def _load_services(monkeypatch, entities, devices):
    """services.py with Home Assistant and voluptuous stubbed (the tests don't install them)."""
    _stub(
        monkeypatch,
        "voluptuous",
        Schema=_passthrough, Optional=_passthrough, Required=_passthrough, Exclusive=_passthrough,
        All=_passthrough, Coerce=_passthrough, Range=_passthrough, In=_passthrough,
    )
    cv = _stub(
        monkeypatch,
        "homeassistant.helpers.config_validation",
        string=str, entity_id=str, entity_ids=list, time=time, ensure_list=list, boolean=bool,
    )
    er = _stub(monkeypatch, "homeassistant.helpers.entity_registry", async_get=lambda hass: entities)
    dr = _stub(monkeypatch, "homeassistant.helpers.device_registry", async_get=lambda hass: devices)
    _stub(monkeypatch, "homeassistant")
    _stub(monkeypatch, "homeassistant.helpers", config_validation=cv, entity_registry=er, device_registry=dr)
    _stub(monkeypatch, "homeassistant.const", ATTR_DEVICE_ID="device_id")
    _stub(monkeypatch, "homeassistant.core", HomeAssistant=object, ServiceCall=object, callback=lambda f: f)
    _stub(
        monkeypatch, "homeassistant.exceptions",
        HomeAssistantError=Exception, ServiceValidationError=ServiceValidationError,
    )
    dt = _stub(monkeypatch, "homeassistant.util.dt")
    _stub(monkeypatch, "homeassistant.util", dt=dt)

    package_name = "_polestar_services_under_test"
    package = types.ModuleType(package_name)
    package.__path__ = [str(COMPONENT)]
    monkeypatch.setitem(sys.modules, package_name, package)
    _stub(monkeypatch, f"{package_name}.coordinator", PolestarCoordinator=object)
    for name in ("const", "utils", "services"):
        spec = importlib.util.spec_from_file_location(f"{package_name}.{name}", COMPONENT / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, f"{package_name}.{name}", module)
        spec.loader.exec_module(module)
    return module


class FakeCar:
    def __init__(self, vin, free_slot):
        self.vehicle = SimpleNamespace(vin=vin)
        self.climate_timer_slots = 8
        self._free_slot = free_slot
        self.sent: list[ParkingClimateTimer] = []
        self.names: list[str] = []
        self.timers: dict[int, ParkingClimateTimer] = {}

    def check_can_add_climate_timer(self):
        pass

    def first_free_climate_timer_slot(self):
        return self._free_slot

    async def async_set_climate_timer(self, timer, *, name="Set climate timer"):
        self.sent.append(timer)
        self.names.append(name)
        return 1

    def climate_timer_in_slot(self, slot):
        return self.timers.get(slot)


def _setup(monkeypatch, free_slot=3):
    car = FakeCar("VIN1", free_slot)
    entities = FakeRegistry({
        "switch.car_climate_timer_1": SimpleNamespace(unique_id="VIN1_climate_timer_1"),
        "sensor.car_battery": SimpleNamespace(unique_id="VIN1_battery_level"),
        "switch.car_climate_timer_2": SimpleNamespace(unique_id="VIN1_climate_timer_2"),
        "calendar.car_timer_1": SimpleNamespace(unique_id="VIN1_parking_climate_timer_1"),
    })
    devices = SimpleNamespace(
        async_get=lambda device_id: SimpleNamespace(identifiers={("polestar", "VIN1")}) if device_id == "dev1" else None
    )
    services = _load_services(monkeypatch, entities, devices)
    hass = SimpleNamespace(data={"polestar": {"entry": {"coordinators": {"VIN1": car}}}})
    return services, hass, car


def _call(**data):
    base = {"ready_at": time(7, 30), "weekdays": ["monday"], "repeat": True, "activated": True}
    return SimpleNamespace(data={**base, **data}, target=None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "target",
    [{"device_id": ["dev1"]}, {"entity_id": ["switch.car_climate_timer_1"]}, {"entity_id": "sensor.car_battery"},
     {"vin": "VIN1"}],
)
async def test_any_target_on_the_car_adds_a_new_timer_in_the_first_empty_slot(monkeypatch, target):
    services, hass, car = _setup(monkeypatch)
    await services._async_handle_set_climate_timer(hass, _call(**target))
    (timer,) = car.sent
    assert timer.timer_id == ""  # new, never a replacement of the targeted switch's timer
    assert timer.index == 3
    assert (timer.ready_at_hour, timer.ready_at_minute, timer.repeat, timer.activated) == (7, 30, True, True)


@pytest.mark.asyncio
async def test_all_slots_in_use_says_so(monkeypatch):
    services, hass, car = _setup(monkeypatch, free_slot=None)
    with pytest.raises(ServiceValidationError, match="All 8 climate timer slots are in use"):
        await services._async_handle_set_climate_timer(hass, _call(device_id=["dev1"]))
    assert not car.sent


@pytest.mark.asyncio
async def test_a_device_that_isnt_a_polestar_car_is_refused(monkeypatch):
    services, hass, _ = _setup(monkeypatch)
    with pytest.raises(ServiceValidationError):
        await services._async_handle_set_climate_timer(hass, _call(device_id=["other"]))


def test_the_first_free_slot_skips_the_ones_in_use(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _coordinator(module, FakeVehicle({}))
    coordinator.climate_timer_slots = 4
    coordinator.data = module.PolestarVehicleData(
        climate_timers=[ParkingClimateTimer(timer_id="a", index=0), ParkingClimateTimer(timer_id="b", index=2)]
    )
    assert coordinator.first_free_climate_timer_slot() == 1
    coordinator.data = module.PolestarVehicleData(
        climate_timers=[ParkingClimateTimer(timer_id=str(i), index=i) for i in range(4)]
    )
    assert coordinator.first_free_climate_timer_slot() is None


def _with_timer(car):
    from polestar_api.models.parking_climate_timer import Weekday

    car.timers[0] = ParkingClimateTimer(
        timer_id="t1", index=0, ready_at_hour=7, ready_at_minute=0, activated=True, repeat=True,
        weekdays=(Weekday.MONDAY, Weekday.FRIDAY),
    )
    return car.timers[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity", ["switch.car_climate_timer_1", "calendar.car_timer_1"])
async def test_change_edits_only_the_given_fields_in_place(monkeypatch, entity):
    services, hass, car = _setup(monkeypatch)
    before = _with_timer(car)
    call = SimpleNamespace(data={"entity_id": [entity], "ready_at": time(8, 15)}, target=None)
    await services._async_handle_change_climate_timer(hass, call)
    (timer,) = car.sent
    assert (timer.timer_id, timer.index) == ("t1", 0)  # the same timer, edited in place
    assert (timer.ready_at_hour, timer.ready_at_minute) == (8, 15)
    assert (timer.weekdays, timer.repeat, timer.activated) == (before.weekdays, True, True)
    assert car.names == ["Change climate timer"]


@pytest.mark.asyncio
async def test_change_on_an_empty_slot_or_with_nothing_to_change_is_refused(monkeypatch):
    services, hass, car = _setup(monkeypatch)
    _with_timer(car)
    with pytest.raises(ServiceValidationError, match="slot 2 is empty"):
        await services._async_handle_change_climate_timer(
            hass, SimpleNamespace(data={"entity_id": ["switch.car_climate_timer_2"], "repeat": False}, target=None)
        )
    with pytest.raises(ServiceValidationError, match="at least one"):
        await services._async_handle_change_climate_timer(
            hass, SimpleNamespace(data={"entity_id": ["switch.car_climate_timer_1"]}, target=None)
        )
    assert not car.sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "target", [{"device_id": ["dev1"]}, {"entity_id": ["sensor.car_battery"]}, {"vin": "VIN1"}],
)
async def test_start_climate_takes_the_car_an_entity_or_a_vin(monkeypatch, target):
    services, hass, car = _setup(monkeypatch)
    starts = []

    async def start(**values):
        starts.append(values)

    car.async_start_climate = start
    await services._async_handle_start_climate(hass, SimpleNamespace(data=target, target=None))
    assert len(starts) == 1


def test_every_action_accepts_what_home_assistant_sends_as_a_target(monkeypatch):
    services, _, _ = _setup(monkeypatch)
    # With voluptuous stubbed, a schema is its plain dict: the validators are the stubs from _load_services.
    for name, schema in services.SERVICE_SCHEMAS.items():
        assert schema["entity_id"] is list, name  # cv.entity_ids: a target always arrives as a list
        if name != "change_climate_timer":  # that one needs the timer's own entity
            assert "device_id" in schema, name
