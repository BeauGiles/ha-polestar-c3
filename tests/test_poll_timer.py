"""Stream and command updates must not restart the coordinator's poll timer."""

from __future__ import annotations

import asyncio

import pytest

from .test_unsupported_entities import FakeRegistry, FakeVehicle, _coordinator, _load, _unsupported


def _push_coordinator(module):
    coordinator = _coordinator(module, FakeVehicle({}))
    coordinator.data = None
    coordinator.last_update_success = False
    coordinator.listener_calls = 0

    def update_listeners() -> None:
        coordinator.listener_calls += 1

    def set_updated_data(data) -> None:
        raise AssertionError("async_set_updated_data restarts the poll timer")

    coordinator.async_update_listeners = update_listeners
    coordinator.async_set_updated_data = set_updated_data
    return coordinator


def test_apply_values_updates_data_and_notifies_without_resetting_timer(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    generation = coordinator.next_fetch_generation()

    coordinator._async_apply_values({"battery": "battery-1"}, generation)

    assert coordinator.data.battery == "battery-1"
    assert coordinator.last_update_success is True
    assert coordinator.listener_calls == 1


def test_apply_values_with_an_unchanged_value_does_not_notify(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(battery="battery-1")

    coordinator._async_apply_values({"battery": "battery-1"}, coordinator.next_fetch_generation())

    assert coordinator.listener_calls == 0


@pytest.mark.asyncio
async def test_stream_updates_do_not_reset_poll_timer(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)

    async def stream():
        yield "battery-1"
        yield "battery-2"
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        async with asyncio.timeout(5):
            await coordinator._async_run_stream("battery", stream)

    assert coordinator.data.battery == "battery-2"
    assert coordinator.listener_calls == 2


@pytest.mark.asyncio
async def test_post_command_refresh_skips_unsupported_endpoints(monkeypatch):
    """A command's follow-up refreshes must not re-call an UNIMPLEMENTED endpoint.

    Each command schedules several follow-up refreshes; with probing on by
    default a command touching an endpoint the car doesn't serve would call
    it that many extra times. Re-probing is left to the scheduled daily probe.
    """
    module, _ = _load(monkeypatch, FakeRegistry())
    vehicle = FakeVehicle({"amp_limit": _unsupported("AMP_LIMIT")})
    coordinator = _push_coordinator(module)
    coordinator.vehicle = vehicle

    values, successful = await coordinator._async_fetch_values(
        ("amp_limit", "battery"), module.PolestarVehicleData()
    )
    assert "amp_limit" in coordinator._unsupported_fetches

    vehicle.calls.clear()
    await coordinator.async_request_attrs_refresh("amp_limit", "battery")

    assert vehicle.calls == ["battery"]


@pytest.mark.asyncio
async def test_post_command_refresh_stops_once_the_value_changes(monkeypatch):
    """Stop polling once the car has reported back, rather than running the
    whole fixed schedule regardless."""
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(battery="old")

    async def get_battery():
        return "new"

    coordinator.vehicle.get_battery = get_battery

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)

    await coordinator.async_refresh_after_command("battery")

    assert sleeps == [module._POST_COMMAND_REFRESH_DELAYS[0]]
    assert coordinator.data.battery == "new"


@pytest.mark.asyncio
async def test_post_command_refresh_runs_the_full_schedule_without_a_change(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(battery="battery")  # FakeVehicle's default

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)

    await coordinator.async_refresh_after_command("battery")

    assert sleeps == list(module._POST_COMMAND_REFRESH_DELAYS)


@pytest.mark.asyncio
async def test_streamed_attr_only_gets_the_late_fallback_refreshes(monkeypatch):
    """A running stream reports the change itself; skip the early steps."""
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(battery="battery")
    coordinator._stream_tasks["battery"] = asyncio.get_event_loop().create_future()

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)

    await coordinator.async_refresh_after_command("battery")

    assert sleeps == list(module._STREAMED_POST_COMMAND_REFRESH_DELAYS)


@pytest.mark.asyncio
async def test_resubscribe_after_clean_close_respects_the_floor(monkeypatch):
    """A server closing the stream after every message must not become a tight loop."""
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)

    clock = [1_000.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)
    coordinator._last_command_at = clock[0]  # something is happening: resubscribe at the floor

    calls = 0

    async def stream():
        nonlocal calls
        calls += 1
        if calls > 2:
            raise asyncio.CancelledError
        yield f"battery-{calls}"

    with pytest.raises(asyncio.CancelledError):
        async with asyncio.timeout(5):
            await coordinator._async_run_stream("battery", stream)

    assert calls == 3
    assert sleeps == [module.STREAM_MIN_RESUBSCRIBE_INTERVAL] * 2


@pytest.mark.asyncio
async def test_a_parked_car_waits_5_minutes_to_resubscribe_unless_something_happens(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData()
    waits: list[float] = []
    real_wait_for = asyncio.wait_for

    async def fake_wait_for(awaitable, timeout):
        waits.append(timeout)
        return await real_wait_for(awaitable, 1)

    monkeypatch.setattr(module.asyncio, "wait_for", fake_wait_for)
    task = asyncio.create_task(coordinator._resubscribe_pause(0.0))
    await asyncio.sleep(0)
    assert waits == [module.STREAM_PARKED_RESUBSCRIBE_SECONDS]
    coordinator._note_command()  # a command ends the wait at once
    await asyncio.wait_for(task, 0.5)


@pytest.mark.asyncio
async def test_partial_refresh_after_command_does_not_reset_poll_timer(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)

    await coordinator.async_request_attrs_refresh("battery")

    assert coordinator.data.battery == "battery"
    assert coordinator.listener_calls == 1


# Ported from ericyew/unofficial-polestar-api 0da9bc1: a full poll must not
# clear values it did not fetch, such as an odometer that only streams.


def _polling_coordinator(module, during_fetch=lambda coordinator: None, polled=None):
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(odometer="before-poll")
    async def no_restart():
        return None

    coordinator._restart_dead_streams = no_restart
    coordinator._unsupported_commands = set()
    coordinator._update_installed_version_cache = lambda software: None
    coordinator._adapt_poll_interval = lambda data: None

    async def fetch(attrs, previous, **kwargs):
        during_fetch(coordinator)
        return dict(polled or {"battery": "polled"}), 1

    coordinator._async_fetch_values = fetch
    return coordinator


@pytest.mark.asyncio
async def test_full_poll_keeps_stream_only_odometer(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())

    data = await _polling_coordinator(module)._async_update_data()

    assert data.odometer == "before-poll"
    assert data.battery == "polled"


@pytest.mark.asyncio
async def test_full_poll_keeps_odometer_pushed_while_it_was_running(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())

    def push(coordinator):
        coordinator._async_apply_values(
            {"odometer": "during-poll"}, coordinator.next_fetch_generation()
        )

    data = await _polling_coordinator(module, push)._async_update_data()

    assert data.odometer == "during-poll"


def test_unsupported_poll_keeps_a_streamed_value_but_clears_others(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    previous = module.PolestarVehicleData(odometer="streamed", weather="old")
    coordinator.data = previous
    coordinator._streamed_attrs.add("odometer")

    assert coordinator._unsupported_value("odometer", previous) == "streamed"
    assert coordinator._unsupported_value("weather", previous) is None


@pytest.mark.asyncio
async def test_the_doors_stream_keeps_resubscribing_every_30_seconds_while_parked(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData()
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)
    await coordinator._resubscribe_pause(0.0, "exterior")
    assert sleeps == [module.STREAM_LOOKOUT_RESUBSCRIBE_SECONDS]


def test_charging_only_keeps_the_battery_error_and_climate_streams_lively(monkeypatch):
    from types import SimpleNamespace

    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData(battery=SimpleNamespace(is_charging=True))
    assert coordinator._streams_lively("battery")
    assert coordinator._streams_lively("charging_error")
    assert coordinator._streams_lively("climate")
    for attr in ("availability", "odometer", "location", "precleaning"):
        assert not coordinator._streams_lively(attr)
    # Climate running keeps everything lively, charging or not.
    coordinator.data = module.PolestarVehicleData(
        battery=SimpleNamespace(is_charging=True), climate=SimpleNamespace(is_active=True)
    )
    assert coordinator._streams_lively("odometer")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("attr", "seconds"),
    [("battery", "STREAM_BATTERY_PARKED_RESUBSCRIBE_SECONDS"), ("odometer", "STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS"), ("location", "STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS"),
     ("climate", "STREAM_CLIMATE_PARKED_RESUBSCRIBE_SECONDS"), ("availability", "STREAM_PARKED_RESUBSCRIBE_SECONDS"), ("precleaning", "STREAM_QUIET_PARKED_RESUBSCRIBE_SECONDS")],
)
async def test_each_stream_has_its_own_wait_while_parked(monkeypatch, attr, seconds):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData()
    waits: list[float] = []

    async def fake_wait_for(awaitable, timeout):
        waits.append(timeout)
        awaitable.close()

    monkeypatch.setattr(module.asyncio, "wait_for", fake_wait_for)
    await coordinator._resubscribe_pause(0.0, attr)
    assert waits == [getattr(module, seconds)]


@pytest.mark.asyncio
async def test_the_parked_battery_wait_is_counted_in_seconds_and_ends_on_activity(monkeypatch):
    import asyncio

    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator.data = module.PolestarVehicleData()
    waiting = asyncio.create_task(coordinator._resubscribe_pause(0.0, "battery"))
    await asyncio.sleep(0)
    coordinator._wake_streams("command")
    await asyncio.wait_for(waiting, 1)

    async def timed_out(awaitable, timeout):
        awaitable.close()
        raise TimeoutError

    monkeypatch.setattr(module.asyncio, "wait_for", timed_out)
    await coordinator._resubscribe_pause(0.0, "battery")
    assert coordinator._reconnects == {"parked wait cut short: command": 1, "parked wait (30 s)": 1}


def test_battery_updates_while_charging_do_not_wake_the_parked_streams(monkeypatch):
    from types import SimpleNamespace

    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    woken = []
    coordinator._wake_streams = lambda reason="other": woken.append(reason)

    def apply(attr, value):
        coordinator._async_apply_values({attr: value}, coordinator.next_fetch_generation())

    apply("battery", SimpleNamespace(is_charging=True, charge_level=85))
    apply("battery", SimpleNamespace(is_charging=True, charge_level=86))
    assert "car active" not in woken
    apply("climate", SimpleNamespace(is_active=True))  # something else is happening: wake them
    assert woken[-1] == "car active"


@pytest.mark.asyncio
async def test_a_push_that_changes_nothing_is_counted_but_not_in_the_history(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    coordinator._streamed_attrs, coordinator._stream_last_data = set(), {}

    async def stream():
        for value in ("a", "a", "b"):
            yield value
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await coordinator._async_run_stream("precleaning", stream)
    lines = [line.split(" ", 1)[1] for line in coordinator.events.lines()]
    assert "precleaning stream: pushed a change" in lines
    assert not any("no change" in line for line in lines)
    assert coordinator.stream_counts["precleaning"] == {"readings": 3, "pushed_updates": 2}
