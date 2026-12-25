"""A climate start the car took but never began is sent once more, then shown as failed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from polestar_api.models.climate import ClimatizationRunningStatus
from polestar_api.models.invocation import InvocationStatus

from .test_live_climate import _climate_coordinator

IDLE = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.IDLE, errors=[])
STARTING = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.START_ATTEMPT, errors=[])
RUNNING = SimpleNamespace(is_active=True, running_status=ClimatizationRunningStatus.ACTIVE, errors=[])


def _retrying(monkeypatch, *, waits=(None, None), readable=True, climate=IDLE, usage="ABANDONED"):
    """A coordinator whose waits run at once; each of ``waits`` is called in place of one wait."""
    coordinator, vehicle = _climate_coordinator(monkeypatch, climate)
    coordinator.data.availability = SimpleNamespace(
        is_available=True, usage_mode=SimpleNamespace(name=usage), unavailable_reason=None
    )
    coordinator.data.last_command = None
    coordinator._record_command = lambda *args: None
    tasks, failures, slept, steps = [], [], [], list(waits)
    coordinator._start_background_task = lambda coro, name: tasks.append(coro)
    coordinator._report_command_failure = lambda method, reason: failures.append((method, reason))

    async def sleep(seconds):
        slept.append(seconds)
        step = steps.pop(0)
        if step is not None:
            await step(coordinator)

    async def read(*attrs):
        assert attrs == ("climate",)
        if readable:
            coordinator._fetch_times()["climate"] = coordinator._fetch_times().get("climate", 0) + 1

    coordinator.async_request_attrs_refresh = read
    watch_module = __import__(type(coordinator._start_watch()).__module__, fromlist=["asyncio"])
    monkeypatch.setattr(watch_module, "asyncio", SimpleNamespace(sleep=sleep))
    return SimpleNamespace(car=coordinator, vehicle=vehicle, tasks=tasks, failures=failures, slept=slept)


def _climate_becomes(climate):
    async def step(coordinator):
        coordinator.data.climate = climate

    return step


async def _stop(coordinator):
    await coordinator.async_stop_climate(only_if_on=True)


@pytest.mark.asyncio
async def test_a_dropped_start_is_sent_again_with_the_same_settings(monkeypatch):
    run = _retrying(monkeypatch, waits=(None, _climate_becomes(RUNNING)))
    await run.car.async_start_climate(temperature=23.0)
    await run.tasks.pop()

    assert len(run.vehicle.starts) == 2 and run.vehicle.starts[0] == run.vehicle.starts[1]
    assert run.vehicle.starts[1]["temperature"] == 23.0
    assert run.failures == []
    assert run.slept == [20.0, 100.0]


@pytest.mark.asyncio
async def test_a_start_the_car_begins_is_not_sent_again(monkeypatch):
    for seen in (STARTING, RUNNING):
        run = _retrying(monkeypatch, waits=(_climate_becomes(seen),))
        await run.car.async_start_climate()
        await run.tasks.pop()
        assert len(run.vehicle.starts) == 1 and run.failures == []


@pytest.mark.asyncio
async def test_a_climate_that_began_and_ended_is_not_started_again(monkeypatch):
    async def began_and_ended(coordinator):
        module = __import__(type(coordinator).__module__, fromlist=["PolestarVehicleData"])
        coordinator._adapt_poll_interval = lambda data: False
        coordinator.data = module.PolestarVehicleData(climate=IDLE)
        for climate in (STARTING, IDLE):
            coordinator._apply_values({"climate": climate}, coordinator.next_fetch_generation())

    run = _retrying(monkeypatch, waits=(began_and_ended,))
    await run.car.async_start_climate()
    await run.tasks.pop()
    assert len(run.vehicle.starts) == 1 and run.failures == []


@pytest.mark.asyncio
async def test_a_second_dropped_start_is_reported_with_the_cars_errors(monkeypatch):
    low = SimpleNamespace(is_active=False, running_status=ClimatizationRunningStatus.IDLE,
                          errors=[SimpleNamespace(name="BATTERY_LOW")])
    run = _retrying(monkeypatch, waits=(None, _climate_becomes(low)))
    await run.car.async_start_climate()
    await run.tasks.pop()

    assert len(run.vehicle.starts) == 2
    assert run.failures == [
        ("ClimatizationStart", "the climate never started, even after a second try (the car reports: battery low)")
    ]
    assert not run.car.is_climate_running


@pytest.mark.asyncio
async def test_a_stop_cancels_the_second_start(monkeypatch):
    for waits, starts in (((_stop,), 1), ((None, _stop), 2)):
        run = _retrying(monkeypatch, waits=waits)
        await run.car.async_start_climate()
        await run.tasks.pop()
        assert len(run.vehicle.starts) == starts and run.vehicle.stops == 1
        assert run.failures == []


@pytest.mark.asyncio
async def test_a_stop_during_the_second_start_is_still_an_early_stop(monkeypatch):
    run = _retrying(monkeypatch)
    await run.car.async_start_climate()
    send = run.vehicle.start_climate

    async def stopped_meanwhile(**values):
        await run.car.async_stop_climate()
        return await send(**values)

    run.vehicle.start_climate = stopped_meanwhile
    await run.tasks.pop()
    assert run.car._climate_started_at is None
    assert run.car._early_stop_at is not None  # sent again if the car starts after all
    assert run.failures == []


@pytest.mark.asyncio
async def test_a_newer_start_replaces_the_one_followed(monkeypatch):
    async def start_again(coordinator):
        await coordinator.async_start_climate(temperature=25.0)

    run = _retrying(monkeypatch, waits=(start_again,))
    await run.car.async_start_climate(temperature=20.0)
    await run.tasks.pop(0)
    assert [s["temperature"] for s in run.vehicle.starts] == [20.0, 25.0]
    run.tasks.pop().close()


@pytest.mark.asyncio
async def test_nothing_is_sent_again_without_a_fresh_reading_or_while_the_car_is_used(monkeypatch):
    for options in ({"readable": False}, {"usage": "DRIVING"}):
        run = _retrying(monkeypatch, **options)
        await run.car.async_start_climate()
        await run.tasks.pop()
        assert len(run.vehicle.starts) == 1 and run.failures == []


@pytest.mark.asyncio
async def test_new_settings_for_a_running_climate_are_not_followed(monkeypatch):
    run = _retrying(monkeypatch, climate=RUNNING)
    await run.car.async_start_climate()
    assert len(run.vehicle.starts) == 1 and run.tasks == []


@pytest.mark.asyncio
async def test_a_failure_already_reported_ends_the_wait(monkeypatch):
    async def refused(coordinator):
        response = SimpleNamespace(status=InvocationStatus.DELIVERY_TIMEOUT, message="")
        coordinator._handle_invocation_result("ClimatizationStart", response)

    run = _retrying(monkeypatch, waits=(refused,))
    await run.car.async_start_climate()
    await run.tasks.pop()
    assert len(run.vehicle.starts) == 1 and len(run.failures) == 1


@pytest.mark.asyncio
async def test_a_second_start_that_fails_shows_only_its_own_failure(monkeypatch):
    run = _retrying(monkeypatch)
    await run.car.async_start_climate()

    async def broken(**values):
        raise ConnectionError("gone")

    run.vehicle.start_climate = broken
    await run.tasks.pop()
    assert run.slept == [20.0] and run.failures == []


@pytest.mark.asyncio
async def test_a_start_before_the_car_reports_a_stop_is_followed(monkeypatch):
    """25 Dec 2026: a Polestar 2 dropped a start sent 2 s after a stop, while its last reading still said running."""
    run = _retrying(monkeypatch, waits=(_climate_becomes(IDLE), _climate_becomes(RUNNING)), climate=RUNNING)
    await run.car.async_stop_climate(only_if_on=True)
    run.tasks.clear()
    await run.car.async_start_climate(only_if_off=True)
    await run.tasks.pop()
    assert len(run.vehicle.starts) == 2 and run.failures == []


@pytest.mark.asyncio
async def test_a_restart_the_car_begins_is_not_sent_again(monkeypatch):
    run = _retrying(monkeypatch, waits=(_climate_becomes(RUNNING),), climate=RUNNING)
    await run.car.async_stop_climate(only_if_on=True)
    run.tasks.clear()
    await run.car.async_start_climate(only_if_off=True)
    await run.tasks.pop()
    assert len(run.vehicle.starts) == 1 and run.failures == []
