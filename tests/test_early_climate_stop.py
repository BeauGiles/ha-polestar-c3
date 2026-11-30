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
    # Only once.
    assert coordinator._check_early_stop(RUNNING) is False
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
async def test_the_resend_stops_the_climate_and_ends_the_watch(monkeypatch):
    coordinator, vehicle = _climate_coordinator(monkeypatch, IDLE)
    await coordinator.async_start_climate()
    await coordinator.async_stop_climate()
    coordinator.data = SimpleNamespace(climate=RUNNING)

    await coordinator._async_resend_stop()

    assert vehicle.stops == 2
    assert coordinator._early_stop_at is None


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
