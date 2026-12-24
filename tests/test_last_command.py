"""The Last command sensor: each command sent from Home Assistant and how the car answered."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from grpclib.exceptions import StreamTerminatedError
from polestar_api.models.invocation import InvocationStatus

from .test_poll_timer import _push_coordinator
from .test_unsupported_entities import FakeRegistry, _load


def _answer(status):
    return SimpleNamespace(response=SimpleNamespace(status=status, message=""))


def _coordinator_for(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData()
    coordinator._unsupported_commands = set()
    return module, coordinator


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "result"),
    [(InvocationStatus.SUCCESS, "success"), (InvocationStatus.DELIVERED, "delivered"), (InvocationStatus.SENT, "sent")],
)
async def test_a_command_records_the_cars_answer(monkeypatch, status, result):
    module, coordinator = _coordinator_for(monkeypatch)

    async def unlock():
        return _answer(status)

    await coordinator.async_run_command(unlock, error_message="Unlock command failed", require_online=False)
    last = coordinator.data.last_command
    assert (last.command, last.result, last.message) == ("Unlock", result, "")
    assert last.at.tzinfo is not None
    assert coordinator.listener_calls == 1


@pytest.mark.asyncio
async def test_a_refused_command_records_why(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)

    async def honk():
        return _answer(InvocationStatus.CAR_OFFLINE)

    with pytest.raises(Exception) as err:
        await coordinator.async_run_command(honk, error_message="Horn command failed", require_online=False)
    last = coordinator.data.last_command
    assert (last.command, last.result) == ("Horn", "failed")
    assert last.message == str(err.value) and last.message


@pytest.mark.asyncio
async def test_a_timed_out_command_is_failed(monkeypatch):
    import asyncio

    module, coordinator = _coordinator_for(monkeypatch)

    async def slow():
        await asyncio.sleep(1)

    with pytest.raises(Exception):
        await coordinator.async_run_command(slow, error_message="Lock with reduced alarm failed", timeout=0.01, require_online=False)
    last = coordinator.data.last_command
    assert (last.command, last.result) == ("Lock with reduced alarm", "failed")
    assert "timed out" in last.message



@pytest.mark.asyncio
async def test_climate_timer_changes_are_recorded(monkeypatch):
    """6 December: setting, deleting or switching a timer left Last command at "unknown" (Volvo C3 records them)."""
    from polestar_api.models.parking_climate_timer import ParkingClimateTimer, Weekday

    module, coordinator = _coordinator_for(monkeypatch)
    coordinator.has_climate_timers = True
    coordinator.climate_timers = True
    coordinator._schedule_background_refresh = lambda *attrs: None
    forgotten = []
    coordinator.one_off_timers = SimpleNamespace(forget=forgotten.append)
    sent = []

    async def set_timer(timer):
        sent.append(timer)
        return 1

    async def delete_timer(timer_id):
        raise RuntimeError("Timer not found")

    coordinator.vehicle.set_climate_timer = set_timer
    coordinator.vehicle.delete_climate_timer = delete_timer
    timer = ParkingClimateTimer(timer_id="1", weekdays=(Weekday.MONDAY,), repeat=True, activated=True)
    assert await coordinator.async_set_climate_timer(timer) == 1
    assert forgotten == ["1"]  # its day is worked out afresh
    last = coordinator.data.last_command
    assert (last.command, last.result, last.message) == ("Set climate timer", "success", "")

    with pytest.raises(module.HomeAssistantError):
        await coordinator.async_delete_climate_timer("9")
    last = coordinator.data.last_command
    assert (last.command, last.result, last.message) == (
        "Delete climate timer", "failed", "Delete climate timer failed (Timer not found)"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [StreamTerminatedError("Connection lost"), OSError("Connection lost")])
async def test_a_command_on_a_dropped_connection_is_failed(monkeypatch, error):
    module, coordinator = _coordinator_for(monkeypatch)

    async def dropped():
        raise error

    with pytest.raises(module.HomeAssistantError, match="Connection lost"):
        await coordinator.async_run_command(dropped, error_message="Lock command failed", require_online=False)
    last = coordinator.data.last_command
    assert (last.command, last.result, last.message) == ("Lock", "failed", "Lock command failed (Connection lost)")


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["set_timer", "delete_timer"])
async def test_a_climate_timer_change_without_a_reply_is_not_a_success(monkeypatch, name):
    from polestar_api.exceptions import NetworkError
    from polestar_api.models.parking_climate_timer import ParkingClimateTimer, Weekday
    from polestar_api.services import parking_climate_timer as service

    async def silent(*args, **kwargs):
        return
        yield

    async def get_metadata(vin):
        return {}

    monkeypatch.setattr(service, "grpc_call", SimpleNamespace(unary_stream=silent))
    connection = SimpleNamespace(
        channel=None, get_metadata=get_metadata, backend=SimpleNamespace(parking_climate_timer_svc="/svc")
    )
    client = service.ParkingClimateTimerServiceClient(connection, "VIN")
    timer = ParkingClimateTimer(timer_id="1", weekdays=(Weekday.MONDAY,), repeat=True, activated=True)
    call = getattr(client, name)
    argument = timer if name == "set_timer" else "1"
    with pytest.raises(NetworkError):
        await call(argument)

    module, coordinator = _coordinator_for(monkeypatch)
    coordinator.has_climate_timers = coordinator.climate_timers = True
    refreshes = []
    coordinator._schedule_background_refresh = lambda *attrs: refreshes.append(attrs)
    coordinator.vehicle.set_climate_timer = coordinator.vehicle.delete_climate_timer = call
    change = coordinator.async_set_climate_timer if name == "set_timer" else coordinator.async_delete_climate_timer
    with pytest.raises(module.HomeAssistantError, match="no reply"):
        await change(argument)
    assert coordinator.data.last_command.result == "failed"
    assert refreshes and "climate_timers" in refreshes[0]  # it may have worked: look
