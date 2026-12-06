"""The same command is not sent twice in quick succession, and lock, climate and charging commands are not sent when
the car is already in the state asked for."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from polestar_api.models.battery import ChargerConnectionStatus
from polestar_api.models.climate import ClimatizationRunningStatus
from polestar_api.models.invocation import InvocationStatus

from .test_last_command import _coordinator_for
from .test_live_climate import _climate_coordinator

IDLE = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.IDLE)
UNKNOWN = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.UNDEFINED)
STARTING = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.START_ATTEMPT)
RUNNING = SimpleNamespace(is_active=True, running_status=ClimatizationRunningStatus.ACTIVE)


def _guard_module():
    path = Path(__file__).parents[1] / "custom_components" / "polestar" / "command_guard.py"
    spec = importlib.util.spec_from_file_location("_polestar_command_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_guard_skips_while_sending_and_just_after_it_worked():
    clock = Clock()
    guard = _guard_module().CommandGuard(cooldown=10, clock=clock)
    assert guard.skip_reason("lock") is None
    guard.start("lock")
    assert guard.skip_reason("lock") == "the same command is still being sent"
    assert guard.skip_reason("unlock") is None
    guard.finish("lock", worked=True)
    clock.now += 4
    assert guard.skip_reason("lock") == "the same command worked 4 s ago"
    clock.now += 6
    assert guard.skip_reason("lock") is None


def test_guard_sends_again_after_a_failure_or_another_command():
    guard = _guard_module().CommandGuard(cooldown=10, clock=Clock())
    guard.start("lock")
    guard.finish("lock", worked=False)
    assert guard.skip_reason("lock") is None

    guard.start("lock")
    guard.finish("lock", worked=True)
    guard.start("unlock")
    guard.finish("unlock", worked=True)
    assert guard.skip_reason("lock") is None
    assert guard.skip_reason("unlock") is not None


def _answer():
    return SimpleNamespace(response=SimpleNamespace(status=InvocationStatus.SUCCESS, message=""))


@pytest.mark.asyncio
async def test_a_double_tap_sends_one_command(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)
    sent = []
    release = asyncio.Event()

    async def honk():
        sent.append("honk")
        await release.wait()
        return _answer()

    run = dict(error_message="Horn command failed", require_online=False)
    first = asyncio.ensure_future(coordinator.async_run_command(honk, **run))
    await asyncio.sleep(0)
    assert await coordinator.async_run_command(honk, **run) is module.COMMAND_SKIPPED
    release.set()
    await first
    assert await coordinator.async_run_command(honk, **run) is module.COMMAND_SKIPPED
    assert sent == ["honk"]


@pytest.mark.asyncio
async def test_a_failed_command_can_be_sent_again(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)
    sent = []

    async def honk():
        sent.append("honk")
        raise TimeoutError

    run = dict(error_message="Horn command failed", require_online=False, timeout=1)
    for _ in range(2):
        with pytest.raises(module.HomeAssistantError):
            await coordinator.async_run_command(honk, **run)
    assert sent == ["honk", "honk"]


@pytest.mark.asyncio
async def test_a_setting_with_another_value_is_sent(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)
    sent = []

    def setter(value):
        async def run():
            sent.append(value)
            return _answer()

        return run

    for value in (16, 16, 32):
        await coordinator.async_run_command(
            setter(value), error_message="Set amp limit command failed", repeat_key=("amp", value), require_online=False
        )
    assert sent == [16, 32]


@pytest.mark.asyncio
async def test_the_climate_switch_sends_no_start_while_running(monkeypatch):
    for climate in (RUNNING, STARTING):
        coordinator, vehicle = _climate_coordinator(monkeypatch, climate)
        await coordinator.async_start_climate(only_if_off=True)
        assert vehicle.starts == []


@pytest.mark.asyncio
async def test_a_second_start_with_the_same_settings_is_not_sent(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_start_climate()
    await coordinator.async_start_climate()
    assert len(vehicle.starts) == 1


@pytest.mark.asyncio
async def test_the_climate_switch_sends_no_stop_while_off(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_stop_climate(only_if_on=True)
    assert vehicle.stops == 0


@pytest.mark.asyncio
async def test_a_stop_is_sent_when_the_climate_state_is_unknown_or_just_started(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, UNKNOWN)
    await coordinator.async_stop_climate(only_if_on=True)
    assert vehicle.stops == 1

    # Started from here moments ago, and the car still reports it off: the stop goes (the early stop).
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate(only_if_on=True)
    assert vehicle.stops == 1


@pytest.mark.asyncio
async def test_start_stop_start_all_go(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    await coordinator.async_start_climate()
    assert len(vehicle.starts) == 1 + 1 and vehicle.stops == 1


@pytest.mark.asyncio
async def test_the_early_stop_is_sent_again_right_after_the_first(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_stop_climate()
    await coordinator.async_stop_climate(repeat_ok=True)
    assert vehicle.stops == 2


def _charging_coordinator(monkeypatch, *, charging: bool, connection: ChargerConnectionStatus):
    module, coordinator = _coordinator_for(monkeypatch)
    battery = SimpleNamespace(
        is_charging=charging,
        is_plugged_in=connection == ChargerConnectionStatus.CONNECTED,
        charger_connection_status=connection,
    )
    coordinator.data = SimpleNamespace(battery=battery)
    coordinator.vehicle = SimpleNamespace(vin="TESTVIN", start_charging=None, stop_charging=None)
    sent = []

    async def run_command(command, **kwargs):
        sent.append(kwargs["error_message"])
        return 0

    coordinator.async_run_command = run_command
    coordinator._schedule_background_refresh = lambda *attrs: None
    return module, coordinator, sent


@pytest.mark.asyncio
async def test_charging_commands_skip_when_the_car_is_already_there(monkeypatch):
    module, coordinator, sent = _charging_coordinator(
        monkeypatch, charging=True, connection=ChargerConnectionStatus.CONNECTED
    )
    assert await coordinator.async_start_charging() is module.COMMAND_SKIPPED
    await coordinator.async_stop_charging()
    assert sent == ["Stop charging command failed"]

    module, coordinator, sent = _charging_coordinator(
        monkeypatch, charging=False, connection=ChargerConnectionStatus.DISCONNECTED
    )
    assert await coordinator.async_stop_charging() is module.COMMAND_SKIPPED
    assert sent == []

    # Plugged in but not charging (waiting for a timer, say): a stop still goes.
    module, coordinator, sent = _charging_coordinator(
        monkeypatch, charging=False, connection=ChargerConnectionStatus.CONNECTED
    )
    await coordinator.async_stop_charging()
    assert sent == ["Stop charging command failed"]
