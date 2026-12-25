"""A climate stop sent before the car has begun a just-sent start is sent again when the car starts anyway."""

from __future__ import annotations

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
