"""A climate stop sent before the car has begun a just-sent start is sent again when the car starts anyway."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from polestar_api.models.climate import ClimatizationRunningStatus

from .test_live_climate import _climate_coordinator

IDLE = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.IDLE)
STARTING = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.START_ATTEMPT)
RUNNING = SimpleNamespace(is_active=True, running_status=ClimatizationRunningStatus.ACTIVE)


def _watching(coordinator):
    sent = []
    coordinator._schedule_resend_stop = lambda: sent.append(True)
    return sent


@pytest.mark.asyncio
async def test_stop_before_the_car_starts_is_sent_again_when_it_starts(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()

    assert coordinator._check_early_stop(STARTING) is True
    assert sent == [True]
    assert coordinator._check_early_stop(STARTING) is False  # once while it starts


@pytest.mark.asyncio
async def test_a_stop_ignored_while_starting_is_sent_again_once_it_runs(monkeypatch):
    """25 Dec 2026: a Polestar 2 ignored a stop 2 s after a start and the one sent again at "start attempt"."""
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    for climate, stops in ((STARTING, 1), (RUNNING, 2), (RUNNING, 2)):
        coordinator.data = SimpleNamespace(climate=climate)
        coordinator._check_early_stop(climate)
        assert len(sent) == stops
        await coordinator._async_resend_stop()  # sending it doesn't start or end the watch
    assert coordinator._early_stop_at is None


@pytest.mark.asyncio
async def test_a_stop_sent_while_starting_is_sent_again_once_it_runs(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, STARTING)
    sent = _watching(coordinator)
    await coordinator.async_stop_climate()
    assert coordinator._check_early_stop(STARTING) is False
    assert coordinator._check_early_stop(RUNNING) is True
    assert sent == [True]


@pytest.mark.asyncio
async def test_a_stop_that_worked_leaves_a_later_start_alone(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    for climate in (IDLE, STARTING, IDLE, STARTING, RUNNING):  # the second start is from the app
        coordinator._check_early_stop(climate)
    assert sent == [True]


@pytest.mark.asyncio
async def test_a_climate_that_runs_while_the_stop_is_sent_is_stopped_again(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    stop = vehicle.stop_climate

    async def slow_stop():
        coordinator.data.climate = RUNNING
        return await stop()

    vehicle.stop_climate = slow_stop
    await coordinator.async_stop_climate()
    assert sent == [True]


@pytest.mark.asyncio
async def test_stop_after_the_car_reported_running_is_not_watched(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, RUNNING)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()

    assert coordinator._early_stop_at is None
    assert coordinator._check_early_stop(RUNNING) is False
    assert sent == []


@pytest.mark.asyncio
async def test_stop_long_after_a_start_is_not_watched(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    coordinator._climate_started_at = time.monotonic() - 120
    await coordinator.async_stop_climate()

    assert coordinator._early_stop_at is None


@pytest.mark.asyncio
async def test_the_watch_ends_after_a_while(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    coordinator._early_stop_at = time.monotonic() - 200

    assert coordinator._check_early_stop(RUNNING) is False
    assert sent == []
    assert coordinator._early_stop_at is None


@pytest.mark.asyncio
async def test_a_new_start_cancels_the_watch(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    await coordinator.async_start_climate()

    assert coordinator._check_early_stop(RUNNING) is False
    assert sent == []


@pytest.mark.asyncio
async def test_the_resend_stops_the_climate(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    coordinator.data = SimpleNamespace(climate=RUNNING)

    await coordinator._async_resend_stop()

    assert vehicle.stops == 2


@pytest.mark.asyncio
async def test_a_climate_update_from_the_car_triggers_the_resend(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    module = __import__(type(coordinator).__module__, fromlist=["PolestarVehicleData"])
    coordinator.data = module.PolestarVehicleData(climate=IDLE)
    coordinator._adapt_poll_interval = lambda data: False

    coordinator._apply_values({"climate": STARTING}, coordinator.next_fetch_generation())

    assert sent == [True]


@pytest.mark.asyncio
@pytest.mark.parametrize("only_if_on", [True, False])
async def test_a_stop_while_the_start_is_still_being_sent(monkeypatch, only_if_on):
    """A stop asked for before the start was answered is sent, and the start's answer doesn't undo it."""
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    followed = []
    coordinator._follow_climate_start = followed.append
    start, stop = vehicle.start_climate, vehicle.stop_climate
    answer, stops = asyncio.Event(), []

    async def slow_start(**values):
        await answer.wait()
        return await start(**values)

    async def counted_stop():
        stops.append(True)
        return await stop()

    vehicle.start_climate, vehicle.stop_climate = slow_start, counted_stop
    starting = asyncio.create_task(coordinator.async_start_climate(only_if_off=True))
    await asyncio.sleep(0)
    await coordinator.async_stop_climate(only_if_on=only_if_on)
    answer.set()
    await starting

    assert stops == [True]
    assert followed == []  # nothing waits to send the start again
    assert coordinator._check_early_stop(STARTING) is True  # the car starts anyway: stop it
    assert sent == [True]


@pytest.mark.asyncio
async def test_a_slow_stop_does_not_undo_a_newer_start(monkeypatch):
    """On, off, on again before the off is answered: the last one asked for stands."""
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    sent = _watching(coordinator)
    await coordinator.async_start_climate(only_if_off=True)
    stop = vehicle.stop_climate
    answer = asyncio.Event()

    async def slow_stop():
        await answer.wait()
        return await stop()

    vehicle.stop_climate = slow_stop
    stopping = asyncio.create_task(coordinator.async_stop_climate(only_if_on=True))
    await asyncio.sleep(0)
    await coordinator.async_start_climate(only_if_off=True)
    answer.set()
    await stopping

    assert coordinator.is_climate_running
    assert coordinator._check_early_stop(STARTING) is False  # the newer start is left alone
    assert sent == []
