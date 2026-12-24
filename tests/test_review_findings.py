"""Faults found in the December 2026 review: each test failed before its fix."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import dateutil.parser  # noqa: F401 - loaded before the calendar tests stub dateutil
import dateutil.rrule
import dateutil.tz  # noqa: F401
import pytest
from grpclib.const import Status
from grpclib.exceptions import GRPCError
from polestar_api.exceptions import ApiError
from polestar_api.models.battery import Battery, ChargerConnectionStatus, ChargingStatus
from polestar_api.models.common import ResponseStatusCode, Timestamp

from . import test_calendar, test_ha_setup, test_lock, test_repeat_commands
from .test_unsupported_entities import FakeRegistry, FakeVehicle, _coordinator, _load

_DATEUTIL = {name: module for name, module in sys.modules.items() if name.startswith("dateutil")}
_COMPONENT = Path(__file__).parents[1] / "custom_components" / "polestar"


def _guard(clock):
    spec = importlib.util.spec_from_file_location("polestar_guard_review", _COMPONENT / "command_guard.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CommandGuard(clock=clock)


def test_an_opposite_command_counts_until_the_command_itself_is_sent_or_the_car_has_had_time():
    now = SimpleNamespace(value=1000.0)
    guard = _guard(lambda: now.value)
    assert not guard.undone_by("unlock", "lock")
    guard.start("lock")
    assert guard.undone_by("unlock", "lock") and not guard.undone_by("lock", "unlock")
    guard.finish("lock", worked=False)  # it may have worked all the same
    now.value += 5
    guard.start(("horn", 1))  # an unrelated command in between changes nothing
    assert guard.undone_by("unlock", "lock")
    now.value += 1
    guard.start("unlock")
    assert not guard.undone_by("unlock", "lock") and guard.undone_by("lock", "unlock")
    now.value += 130
    assert not guard.undone_by("lock", "unlock")


@pytest.mark.asyncio
@pytest.mark.parametrize(("locked", "first", "second"), [(False, "lock", "unlock"), (True, "unlock", "lock")])
async def test_the_opposite_lock_command_is_sent_before_the_car_has_reported(monkeypatch, locked, first, second):
    module = test_lock._load_lock(monkeypatch, test_lock.Timers())
    entity, _ = test_lock._lock(module, locked=locked)
    coordinator = entity.coordinator
    guard = _guard(lambda: 0.0)
    coordinator.undone_by = guard.undone_by
    run = coordinator.async_run_command

    async def run_command(command, **kwargs):
        guard.start(kwargs["error_message"])
        return await run(command, **kwargs)

    coordinator.async_run_command = run_command
    await getattr(entity, f"async_{first}")()
    await getattr(entity, f"async_{second}")()
    assert coordinator.sent == [f"{first.title()} command failed", f"{second.title()} command failed"]


@pytest.mark.asyncio
async def test_climate_and_charging_start_again_right_after_a_stop(monkeypatch):
    coordinator, vehicle = test_repeat_commands._climate_coordinator(monkeypatch, test_repeat_commands.RUNNING)
    await coordinator.async_stop_climate(only_if_on=True)
    await coordinator.async_start_climate(only_if_off=True)
    assert vehicle.stops == 1 and len(vehicle.starts) == 1

    _, coordinator, sent = test_repeat_commands._charging_coordinator(
        monkeypatch, charging=True, connection=ChargerConnectionStatus.CONNECTED
    )
    coordinator.command_guard.start("Stop charging command failed")
    await coordinator.async_start_charging()
    assert sent == ["Start charging command failed"]


@pytest.mark.asyncio
async def test_a_new_timestamp_does_not_end_the_reads_after_a_command(monkeypatch):
    module = _load(monkeypatch, FakeRegistry())[0]
    monkeypatch.setattr(module, "_POST_COMMAND_REFRESH_DELAYS", (0,) * 6)
    coordinator = _coordinator(module, FakeVehicle({}))
    coordinator._stream_running = lambda attr: False

    def battery(read):
        status = ChargingStatus.CHARGING if read >= 3 else ChargingStatus.IDLE
        return Battery(timestamp=Timestamp(seconds=100 + read), charging_status=status)

    coordinator.data = module.PolestarVehicleData(battery=battery(0))
    reads = []

    async def refresh(*attrs):
        reads.append(attrs)
        coordinator.data = replace(coordinator.data, battery=battery(len(reads)))

    coordinator.async_request_attrs_refresh = refresh
    await coordinator.async_refresh_after_command("battery")
    assert len(reads) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "call"),
    [("schedule_ota", "async_schedule_ota"), ("install_ota_now", "async_install_ota_now"), ("cancel_ota", "async_cancel_ota")],
)
async def test_a_failed_update_command_is_readable_and_recorded(monkeypatch, method, call):
    module = _load(monkeypatch, FakeRegistry())[0]
    coordinator = _coordinator(module, FakeVehicle({}))
    recorded = []
    coordinator._require_software_id = lambda: "sw"
    coordinator._record_command = lambda name, result, message="": recorded.append(result)
    coordinator._schedule_background_refresh = lambda *attrs: None

    async def fails(*args, **kwargs):
        raise GRPCError(Status.UNAVAILABLE, "down")

    async def works(*args, **kwargs):
        return "scheduler"

    setattr(coordinator.vehicle, method, fails)
    with pytest.raises(module.HomeAssistantError, match="update failed"):
        await getattr(coordinator, call)()
    setattr(coordinator.vehicle, method, works)
    assert await getattr(coordinator, call)() == "scheduler"
    assert recorded == ["failed", "success"]


@pytest.mark.parametrize("until", ["20270101", "20270101T000000", "20270101T000000Z"])
def test_a_calendar_event_with_an_end_date_says_so(monkeypatch, until):
    module = test_calendar._load_calendar(monkeypatch)
    for name, real in _DATEUTIL.items():
        monkeypatch.setitem(sys.modules, name, real)
    module.rrulestr = dateutil.rrule.rrulestr
    start = datetime(2026, 12, 28, 8, 30, tzinfo=ZoneInfo("Australia/Sydney"))
    with pytest.raises(test_calendar.FakeHomeAssistantError, match="end date"):
        module._parse_weekdays(start, f"FREQ=WEEKLY;UNTIL={until}")


@pytest.mark.asyncio
async def test_a_failed_first_refresh_closes_the_connection_and_the_streams(monkeypatch):
    component = test_ha_setup._load_component(monkeypatch)
    api = test_ha_setup._fake_api_class(ApiError("x"))
    monkeypatch.setattr(component, "PolestarApi", api)
    shutdowns = []

    class Coordinator(test_ha_setup.FakeCoordinator):
        async def async_config_entry_first_refresh(self):
            raise test_ha_setup.FakeConfigEntryNotReady("down")

        async def async_shutdown(self):
            shutdowns.append(True)

    monkeypatch.setattr(component, "PolestarCoordinator", Coordinator)
    with pytest.raises(test_ha_setup.FakeConfigEntryNotReady):
        await component.async_setup_entry(test_ha_setup.FakeHass(), test_ha_setup.FakeEntry())
    assert api.instances[0].closed and shutdowns == [True]


@pytest.mark.asyncio
async def test_the_demo_car_has_an_odometer_and_takes_charging_commands():
    spec = importlib.util.spec_from_file_location("polestar_demo_review", _COMPONENT / "demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    car = demo.DemoVehicle()
    assert (await car.get_odometer()).odometer_km == 12450
    assert await car.start_charging() == await car.stop_charging() == ResponseStatusCode.SUCCESS
