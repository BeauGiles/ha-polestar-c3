"""Stream and command updates must not restart the coordinator's poll timer."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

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


def test_the_charging_error_listener_waits_quietly_while_the_streams_wake_stays_set(monkeypatch):
    # 22 December: the streams' wake stays set until one of them reconnects, and the listener spun on it, keeping a
    # processor core busy after every trip.
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    checks = []
    matters = [False]

    def errors_matter():
        checks.append(1)
        return matters[0]

    coordinator._errors_matter = errors_matter

    async def scenario():
        coordinator._stream_wake = asyncio.Event()
        coordinator._wake_streams("before it listens")
        listener = asyncio.create_task(coordinator._wait_until_errors_matter())
        await asyncio.sleep(0)
        coordinator._wake_streams("trip just ended")
        await asyncio.sleep(0.05)
        assert coordinator._stream_wake.is_set()
        assert len(checks) <= 3
        assert not listener.done()
        matters[0] = True
        coordinator._wake_streams("plugged in")
        await asyncio.wait_for(listener, 1)  # still wakes at once

    asyncio.run(scenario())


def test_readings_while_driving_are_not_counted_as_wakes(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _push_coordinator(module)
    driving = [True]
    coordinator._driving = lambda: driving[0]

    async def scenario():
        coordinator._stream_wake = asyncio.Event()
        held = asyncio.create_task(coordinator._wait_until_trip_ends())
        for _ in range(3):
            await asyncio.sleep(0.01)
            coordinator._wake_streams("a reading while driving")
        assert not held.done()
        driving[0] = False
        await asyncio.sleep(0.01)
        coordinator._wake_streams("trip just ended")
        await asyncio.wait_for(held, 1)  # the trip ending still releases it at once

    asyncio.run(scenario())
    assert coordinator.stream_pacing()["wakes"] == {}


def _streaming_coordinator(monkeypatch, vehicle):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _coordinator(module, vehicle)
    coordinator.data = None
    coordinator._idle_interval = 600
    coordinator._unsupported_streams = set()
    coordinator._STREAMS = {"odometer": "stream_odometer"}
    return module, coordinator


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("open_for", "restarted"),
    [(None, False), (5, False), (2000, True)],
    ids=["held while driving", "just reopened after a long hold", "open but silent"],
)
async def test_only_an_open_stream_that_went_silent_is_restarted(monkeypatch, caplog, open_for, restarted):
    # 22 December: streams held during a drive of over 30 minutes were restarted, with a warning, on every poll.
    import time

    vehicle = FakeVehicle({})
    vehicle.vin = "YSMTEST0000000001"
    module, coordinator = _streaming_coordinator(monkeypatch, vehicle)
    now = time.monotonic()
    task = asyncio.create_task(asyncio.sleep(60))
    coordinator._stream_tasks = {"odometer": task}
    coordinator._stream_last_data = {"odometer": now - 2000}
    coordinator._stream_open_since = {} if open_for is None else {"odometer": now - open_for}
    await coordinator._restart_dead_streams()
    assert task.cancelled() is restarted
    assert ("delivered nothing" in caplog.text) is restarted
    assert "YSMTEST0000000001" not in caplog.text  # logs name the car by the last 6 characters
    task.cancel()


@pytest.mark.asyncio
async def test_a_stream_counts_as_open_only_while_subscribed(monkeypatch):
    _, coordinator = _streaming_coordinator(monkeypatch, FakeVehicle({}))
    coordinator._async_apply_values = lambda values, generation: False
    seen = []

    async def stream():
        seen.append("odometer" in coordinator._stream_open_since)
        yield SimpleNamespace(odometer_meters=1)

    async def pause(wait, attr=""):
        seen.append("odometer" in coordinator._stream_open_since)
        raise asyncio.CancelledError

    coordinator._resubscribe_pause = pause
    coordinator.data = SimpleNamespace(odometer=None)
    with pytest.raises(asyncio.CancelledError):
        await coordinator._async_run_stream("odometer", stream)
    assert seen == [True, False]


def test_a_fresh_boot_is_not_taken_for_a_command_just_sent(monkeypatch):
    """The monotonic clock starts near 0 when the host boots, so "never" can't be stored as 0."""
    from types import SimpleNamespace

    module, _ = _load(monkeypatch, FakeRegistry())
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: 60.0, time=lambda: 1_800_000_000.0))
    coordinator = module.PolestarCoordinator(None, FakeVehicle({}), SimpleNamespace(options={}, entry_id="entry"))
    coordinator.data = module.PolestarVehicleData()

    assert not coordinator._streams_lively("odometer")
    assert coordinator._lively_reason("odometer") is None
    assert not coordinator._errors_matter()

    coordinator._note_command()
    assert coordinator._streams_lively("odometer")
    assert coordinator._errors_matter()


@pytest.mark.asyncio
async def test_last_successful_update_moves_on_every_successful_poll_only(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    coordinator = _polling_coordinator(module)
    seen = []
    coordinator.async_add_poll_listener(lambda: seen.append(coordinator.last_successful_update))

    await coordinator._async_update_data()
    await coordinator._async_update_data()  # nothing new: the listener is still told
    assert len(seen) == 2 and seen[1] >= seen[0]

    async def nothing(attrs, previous, **kwargs):
        return {}, 0

    coordinator._async_fetch_values = nothing
    await coordinator._async_update_data()
    assert len(seen) == 2 and coordinator.last_successful_update == seen[1]
