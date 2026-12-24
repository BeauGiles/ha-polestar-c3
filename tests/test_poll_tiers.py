"""Which attrs a scheduled poll reads, the poll interval rules, and the "too many requests" pause."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from grpclib.const import Status
from grpclib.exceptions import GRPCError

from polestar_api.models.availability import Availability, AvailabilityStatus, UnavailableReason, UsageMode

from .test_unsupported_entities import FakeRegistry, FakeVehicle, _coordinator, _load


class Clock:
    def __init__(self) -> None:
        self.t = 100_000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def setup(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    clock = Clock()
    monkeypatch.setattr(module.time, "monotonic", clock)
    coordinator = _coordinator(module, FakeVehicle({}))
    coordinator._idle_interval, coordinator._active_interval = 600.0, 120.0
    coordinator._post_trip_until, coordinator._was_driving = 0.0, False
    coordinator.update_interval = timedelta(seconds=600)
    coordinator.rate_limit = module.RateLimit(clock)
    return module, coordinator, clock


def _running_task():
    return SimpleNamespace(done=lambda: False)


def _read_everything(module, coordinator, clock):
    coordinator._fetched_at = {attr: clock.t for attr in module._FETCH_ATTR_LOOKUP}


def test_first_poll_reads_everything_then_slow_attrs_wait(setup):
    module, coordinator, clock = setup
    assert set(coordinator._attrs_due(None)) == set(module._FETCH_ATTR_LOOKUP)
    data = module.PolestarVehicleData()
    _read_everything(module, coordinator, clock)
    clock.t += 600
    due = set(coordinator._attrs_due(data))
    assert {"battery", "exterior", "availability"} <= due
    assert not due & {"software", "ota_schedule", "weather", "health", "charge_locations", "connectivity"}
    clock.t += 3600
    assert {"software", "weather", "health"} <= set(coordinator._attrs_due(data))


def test_an_awake_car_reads_weather_and_health_more_often(setup):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.DRIVING))
    _read_everything(module, coordinator, clock)
    clock.t += 301
    due = set(coordinator._attrs_due(data))
    assert {"weather", "health", "dashboard"} <= due
    assert "software" not in due


def test_health_is_read_every_5_minutes_not_every_poll_while_in_use(setup):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.DRIVING))
    _read_everything(module, coordinator, clock)
    clock.t += 120
    assert "health" not in set(coordinator._attrs_due(data))


def test_settings_every_30_minutes_parked_and_5_in_use_or_plugged_in(setup):
    module, coordinator, clock = setup
    settings = {"charge_timer", "climate_timers", "target_soc", "amp_limit"}
    parked = module.PolestarVehicleData()
    plugged = module.PolestarVehicleData(
        battery=SimpleNamespace(is_charging=False, charger_connection_status=SimpleNamespace(name="CONNECTED"))
    )
    driving = module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.DRIVING))
    _read_everything(module, coordinator, clock)
    clock.t += 301
    assert not settings & set(coordinator._attrs_due(parked))
    assert settings <= set(coordinator._attrs_due(plugged))
    assert settings <= set(coordinator._attrs_due(driving))
    clock.t += 1500
    assert settings <= set(coordinator._attrs_due(parked))


def test_a_working_stream_replaces_the_poll_read(setup):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData()
    _read_everything(module, coordinator, clock)
    coordinator._streamed_attrs = {"battery", "exterior"}
    coordinator._stream_tasks = {"battery": _running_task()}  # the exterior stream has stopped
    clock.t += 600
    due = set(coordinator._attrs_due(data))
    assert "battery" not in due and "exterior" in due
    clock.t += 1200
    assert "battery" in set(coordinator._attrs_due(data))  # the 30 minute safety net
    coordinator._stream_last_data = {"battery": clock.t}  # but a fresh push counts as a read
    assert "battery" not in set(coordinator._attrs_due(data))


def test_refresh_button_reads_everything_and_the_car_record(setup):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData()
    _read_everything(module, coordinator, clock)
    seen = []

    async def refresh():
        seen.append(set(coordinator._attrs_due(data)))

    coordinator.async_request_refresh = refresh
    asyncio.run(coordinator.async_full_refresh())
    assert seen == [set(module._FETCH_ATTR_LOOKUP)]

    loads = []

    async def load():
        loads.append(1)

    coordinator.vehicle.async_load_car_information = load
    coordinator._car_record_read_at = clock.t
    asyncio.run(coordinator._maybe_reread_car_record(data))
    assert loads == []  # read today already
    asyncio.run(coordinator._maybe_reread_car_record(data, force=True))
    assert loads == [1]
    clock.t += 24 * 3600
    asyncio.run(coordinator._maybe_reread_car_record(data))
    assert loads == [1, 1]  # and once a day


def test_charging_needs_the_fast_poll_only_without_a_battery_stream(setup):
    module, coordinator, _ = setup
    data = module.PolestarVehicleData(battery=SimpleNamespace(is_charging=True))
    coordinator._adapt_poll_interval(data)
    assert coordinator.update_interval.total_seconds() == 120
    coordinator._streamed_attrs = {"battery"}
    coordinator._stream_tasks = {"battery": _running_task()}
    coordinator._adapt_poll_interval(data)
    assert coordinator.update_interval.total_seconds() == 600


def test_an_unreachable_car_is_polled_less_after_an_hour(setup):
    module, coordinator, clock = setup
    asleep = Availability(
        availability_status=AvailabilityStatus.UNAVAILABLE, unavailable_reason=UnavailableReason.POWER_SAVING_MODE
    )
    data = module.PolestarVehicleData(availability=asleep)
    coordinator._adapt_poll_interval(data)
    assert coordinator.update_interval.total_seconds() == 600
    clock.t += 3600
    coordinator._adapt_poll_interval(data)
    assert coordinator.update_interval.total_seconds() == 1800
    coordinator._adapt_poll_interval(module.PolestarVehicleData(availability=Availability()))
    assert coordinator.update_interval.total_seconds() == 600


def test_unreachable_is_not_in_use(setup):
    module, _, _ = setup
    in_use = Availability(availability_status=AvailabilityStatus.UNAVAILABLE, unavailable_reason=UnavailableReason.CAR_IN_USE)
    offline = Availability(availability_status=AvailabilityStatus.UNAVAILABLE, unavailable_reason=UnavailableReason.NO_INTERNET)
    assert module.unreachable(offline) and not module.unreachable(in_use)
    assert not module.unreachable(Availability(availability_status=AvailabilityStatus.AVAILABLE))
    assert not module.unreachable(None)


def test_too_many_requests_pauses_polls_and_keeps_the_data(setup):
    module, coordinator, clock = setup

    class Vehicle(FakeVehicle):
        async def get_battery(self):
            raise GRPCError(Status.RESOURCE_EXHAUSTED, "slow down")

    coordinator.vehicle = Vehicle({})
    previous = module.PolestarVehicleData(battery="old")
    values, ok = asyncio.run(coordinator._async_fetch_values(("battery",), previous))
    assert ok == 0 and values["battery"] == "old"
    assert coordinator.rate_limit.remaining() == 300

    coordinator.data = previous
    assert asyncio.run(coordinator._async_update_data()) is previous  # nothing is read while paused
    assert coordinator.update_interval.total_seconds() == 600
    clock.t += 301
    assert coordinator.rate_limit.hit() == 600  # again: doubles


def test_at_a_charge_location_is_only_asked_with_saved_locations(setup):
    module, coordinator, clock = setup
    _read_everything(module, coordinator, clock)
    clock.t += 600
    assert "current_charge_location" not in coordinator._attrs_due(module.PolestarVehicleData(charge_locations=[]))
    assert "current_charge_location" in coordinator._attrs_due(module.PolestarVehicleData(charge_locations=["home"]))


def test_charge_now_is_read_every_poll_only_while_plugged_in(setup):
    from polestar_api.models.battery import ChargerConnectionStatus

    module, coordinator, clock = setup
    _read_everything(module, coordinator, clock)
    clock.t += 600
    unplugged = module.PolestarVehicleData(battery=SimpleNamespace(is_charging=False, charger_connection_status=ChargerConnectionStatus.DISCONNECTED))
    plugged = module.PolestarVehicleData(battery=SimpleNamespace(is_charging=False, charger_connection_status=ChargerConnectionStatus.CONNECTED))
    assert "charge_now" not in coordinator._attrs_due(unplugged)
    assert "charge_now" in coordinator._attrs_due(plugged)
    clock.t += 3000
    assert "charge_now" in coordinator._attrs_due(unplugged)  # hourly


def test_live_updates_off_starts_no_streams(setup):
    module, coordinator, _ = setup
    coordinator._live_updates = False
    coordinator._stream_tasks = {}
    coordinator._availability_task = SimpleNamespace(done=lambda: False)  # the availability loop is polling, not a stream
    asyncio.run(coordinator.async_start_streams())
    asyncio.run(coordinator._restart_dead_streams())
    assert coordinator._stream_tasks == {}


def test_the_settings_check_interval_applies_while_parked_and_unplugged(setup):
    module, coordinator, clock = setup
    coordinator._settings_seconds = 600.0
    parked = module.PolestarVehicleData()
    _read_everything(module, coordinator, clock)
    clock.t += 601
    assert {"target_soc", "charge_timer"} <= set(coordinator._attrs_due(parked))
    assert coordinator._fetch_due_in("target_soc", in_use=True) == 300.0


def test_a_trip_ending_drops_the_parked_location_and_re_reads_it_twice(setup, monkeypatch):
    module, coordinator, clock = setup
    reads, sleeps, started = [], [], []
    coordinator._fetched_at = {"parked_location": clock.t}

    async def refresh(*attrs):
        reads.append(attrs)

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    coordinator.async_request_attrs_refresh = refresh
    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)
    coordinator.hass = object()
    coordinator.config_entry = SimpleNamespace(async_create_background_task=lambda hass, coro, name: started.append(coro))
    coordinator._was_driving = True
    coordinator._adapt_poll_interval(module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.INACTIVE)))
    assert "parked_location" not in coordinator._fetched_at
    assert len(started) == 1
    asyncio.run(started[0])
    assert sleeps == [60, 120] and reads == [("parked_location",), ("parked_location",)]
    assert "parked_location" not in module.PolestarCoordinator._STREAMS


def test_charging_errors_are_listened_for_only_after_plugging_in_or_a_command(setup):
    module, coordinator, clock = setup
    coordinator._last_command_at = clock.t - 1000
    coordinator.data = module.PolestarVehicleData()
    assert coordinator._errors_matter() is False
    coordinator.data = module.PolestarVehicleData(
        battery=SimpleNamespace(is_charging=False, charger_connection_status=SimpleNamespace(name="CONNECTED"))
    )
    assert coordinator._errors_matter() is False  # it has been plugged in for a while
    coordinator._last_command_at = clock.t - 200
    assert coordinator._errors_matter() is True  # within 5 minutes of a command
    clock.t += 120
    assert coordinator._errors_matter() is False


def test_plugging_in_opens_the_error_stream_for_5_minutes(setup):
    module, coordinator, clock = setup
    coordinator._last_command_at = clock.t - 1000
    coordinator._idle_interval, coordinator._active_interval = 600.0, 120.0
    coordinator.update_interval = None
    plugged = module.PolestarVehicleData(
        battery=SimpleNamespace(is_charging=True, charger_connection_status=SimpleNamespace(name="CONNECTED"))
    )
    for data, waited, listening in (
        (module.PolestarVehicleData(), 0, False), (plugged, 60, True), (plugged, 200, True), (plugged, 100, False),
        (module.PolestarVehicleData(), 60, False), (plugged, 60, True),  # plugged in again
    ):
        clock.t += waited
        coordinator.data = data
        coordinator._adapt_poll_interval(data)
        assert coordinator._errors_matter() is listening
    assert coordinator.charging_error_listener()["reason"] == "just plugged in"


def test_odometer_climate_and_air_purification_wait_while_driving(setup):
    module, coordinator, _ = setup
    coordinator.data = module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.DRIVING))
    held = []

    async def hold():
        held.append(1)

    coordinator._wait_until_trip_ends = hold
    for attr in ("odometer", "climate", "precleaning"):
        asyncio.run(coordinator._resubscribe_pause(0.0, attr))
    asyncio.run(coordinator._resubscribe_pause(0.0, "battery"))  # keeps resubscribing at once while driving
    assert held == [1, 1, 1]
    coordinator.data = module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.INACTIVE))
    assert coordinator._driving() is False


def test_a_trip_ending_wakes_the_held_streams(setup):
    module, coordinator, _ = setup
    woken = []
    coordinator._wake_streams = lambda reason="": woken.append(1)
    coordinator._start_post_trip_parked_reads = lambda: None
    coordinator._was_driving = True
    coordinator._adapt_poll_interval(module.PolestarVehicleData(availability=Availability(usage_mode=UsageMode.INACTIVE)))
    assert woken


def test_diagnostics_count_pushed_updates_and_say_why_errors_are_listened_for(setup):
    module, coordinator, clock = setup
    values = iter([1, 2, 3])

    async def stream():
        for v in values:
            yield v

    coordinator.data = module.PolestarVehicleData()
    coordinator._last_command_at = clock.t - 1000
    coordinator._merge_partial_update = lambda attr, prev, value: value
    coordinator._async_apply_values = lambda values, generation: False
    coordinator.next_fetch_generation = lambda: 0

    async def stop(wait, attr=""):
        raise asyncio.CancelledError

    coordinator._resubscribe_pause = stop
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(coordinator._async_run_stream("battery", stream))
    assert coordinator.stream_counts["battery"] == {"readings": 3, "pushed_updates": 2}
    assert coordinator.charging_error_listener() == {
        "listening": False, "reason": "waiting: no plug-in or command in the last 5 min"
    }


def test_a_slow_tier_stays_on_the_poll_grid(setup):
    """6 December: a read stored a moment after its poll started made the matching later poll miss it by
    milliseconds, so hourly attrs came every 70 minutes and 30 minute ones every 40."""
    module, coordinator, clock = setup
    data = module.PolestarVehicleData()
    reads = {"air_quality": [], "climate_timers": [], "weather": []}
    start = clock.t
    for poll in range(13):  # two hours of 10 minute polls, each read finishing 0.8 s after its poll starts
        clock.t = start + poll * 600.0 - (0.4 if poll % 2 else 0.0)  # Home Assistant may start a poll a bit early
        due = set(coordinator._attrs_due(data))  # nothing read yet: everything on the first poll
        clock.t += 0.8
        for attr in due:
            coordinator._fetched_at[attr] = clock.t
            if attr in reads:
                reads[attr].append(poll)
    assert reads == {"air_quality": [0, 6, 12], "climate_timers": [0, 3, 6, 9, 12], "weather": [0, 2, 4, 6, 8, 10, 12]}


def test_a_read_between_polls_counts_from_the_poll_before(setup):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData()
    _read_everything(module, coordinator, clock)
    coordinator._attrs_due(data)  # a poll now
    clock.t += 250
    coordinator._fetched_at["climate_timers"] = clock.t  # a command's follow-up read
    clock.t += 1800 - 250
    assert "climate_timers" in coordinator._attrs_due(data)  # 30 minutes after that poll, not 40


def test_a_short_trip_waits_for_the_odometer_but_wakes_the_held_streams(setup):
    from polestar_api.models.odometer import OdometerStatus

    module, coordinator, clock = setup
    reads, woken = [], []
    coordinator._start_post_trip_parked_reads = lambda: reads.append(1)
    coordinator._wake_streams = lambda reason="": woken.append(reason)

    def step(mode, metres):
        coordinator._adapt_poll_interval(module.PolestarVehicleData(
            availability=Availability(usage_mode=mode), odometer=OdometerStatus(odometer_meters=metres)))

    step(UsageMode.INACTIVE, 1000)
    step(UsageMode.DRIVING, 1000)
    clock.t += 15
    step(UsageMode.INACTIVE, 1000)
    assert reads == [] and coordinator._post_trip_until <= clock.t and woken == ["short trip ended"]
    step(UsageMode.INACTIVE, 1100)  # it did move
    assert reads == [1] and coordinator._post_trip_until > clock.t and woken[-1] == "trip just ended"


def test_the_climate_countdown_is_not_activity(setup):
    from polestar_api.models.climate import ClimatizationInfo, ClimatizationRunningStatus

    module, _, _ = setup
    only = module._only_countdown_changed
    on = ClimatizationInfo(running_status=ClimatizationRunningStatus.ACTIVE, time_remaining=20, ending_at=500)
    assert only(on, module.replace(on, time_remaining=19, ending_at=501)) is True
    assert only(on, module.replace(on, time_remaining=0, running_status=ClimatizationRunningStatus.IDLE)) is False
    assert only(on, module.replace(on, errors=("battery_low",))) is False
    assert only(None, on) is False


def test_an_unmapped_field_is_recorded_and_kept_current(setup):
    from polestar_api.models.battery import Battery

    module, coordinator, _ = setup
    coordinator.async_update_listeners = lambda: None
    coordinator.data = None

    def apply(raw):
        return coordinator._async_apply_values({"battery": Battery.from_bytes(raw)}, coordinator.next_fetch_generation())

    level = bytes([4 << 3, 80])
    field_32 = bytes([0x80, 0x02, 1])
    apply(level)
    assert apply(level + field_32) is False  # entities don't change
    assert module._unmapped_fields(coordinator.data.battery) == {"unknown_32": 1}
    apply(level)
    assert module._unmapped_fields(coordinator.data.battery) == {}
    lines = [line.split(" ", 1)[1] for line in coordinator.events.lines()]
    assert [line for line in lines if line.startswith("unmapped")] == [
        "unmapped field battery.unknown_32: not sent -> 1", "unmapped field battery.unknown_32: 1 -> not sent",
    ]


def test_a_door_or_lock_change_keeps_the_streams_live_for_3_minutes(setup):
    module, coordinator, clock = setup
    coordinator.data = module.PolestarVehicleData()
    coordinator._wake = asyncio.Event()
    coordinator._note_activity("exterior")
    clock.t += 179
    assert coordinator._streams_lively("availability")
    clock.t += 2
    assert not coordinator._streams_lively("availability")


@pytest.mark.parametrize("mode", [UsageMode.INACTIVE, UsageMode.DRIVING])
def test_the_parked_location_is_read_every_30_minutes(setup, mode):
    module, coordinator, clock = setup
    data = module.PolestarVehicleData(availability=Availability(usage_mode=mode))
    _read_everything(module, coordinator, clock)
    clock.t += 1500
    assert "parked_location" not in coordinator._attrs_due(data)
    clock.t += 301
    assert "parked_location" in coordinator._attrs_due(data)


def _exterior(lock, front_right, windows=None):
    from polestar_api.models.exterior import CentralLockStatus, DoorsStatus, DoorStatus, ExteriorStatus

    return ExteriorStatus(
        central_lock=CentralLockStatus(lock_status=lock),
        doors=DoorsStatus(front_right=DoorStatus(open_status=front_right)),
        windows=windows,
    )


def _lookout_lines(coordinator):
    return [line.split(" ", 1)[1] for line in coordinator.events.lines() if "lookout change" in line]


def test_the_event_history_names_every_door_and_lock_that_changed(setup):
    from polestar_api.models.exterior import LockStatus, OpenStatus, WindowsStatus, WindowStatus

    module, coordinator, _ = setup
    coordinator.data = None
    coordinator.async_update_listeners = lambda: None
    coordinator._event("start")
    coordinator._async_apply_values({"exterior": _exterior(LockStatus.LOCKED, OpenStatus.CLOSED)}, 1)
    assert _lookout_lines(coordinator) == []  # the first reading is not a change
    opened = _exterior(LockStatus.UNLOCKED, OpenStatus.OPEN)
    coordinator._async_apply_values({"exterior": opened}, 2)
    expected = [
        "lookout change: exterior.central_lock.lock_status: LOCKED -> UNLOCKED",
        "lookout change: exterior.doors.front_right.open_status: CLOSED -> OPEN",
    ]
    assert _lookout_lines(coordinator) == expected
    coordinator._async_apply_values({"exterior": opened}, 3)  # the same again
    # A part that is only now sent, but says nothing, is no change either.
    silent = WindowsStatus(front_left=WindowStatus())
    coordinator._async_apply_values({"exterior": _exterior(LockStatus.UNLOCKED, OpenStatus.OPEN, silent)}, 4)
    assert _lookout_lines(coordinator) == expected


@pytest.mark.asyncio
async def test_a_door_change_found_by_a_poll_is_named_too(setup):
    from polestar_api.models.exterior import LockStatus, OpenStatus

    module, coordinator, _ = setup
    coordinator.data = module.PolestarVehicleData(exterior=_exterior(LockStatus.LOCKED, OpenStatus.CLOSED))

    async def fetch(*args, **kwargs):
        return {"exterior": _exterior(LockStatus.LOCKED, OpenStatus.OPEN)}, 1

    async def nothing(*args, **kwargs):
        return None

    coordinator._async_fetch_values = fetch
    coordinator._unsupported_commands = set()
    coordinator._restart_dead_streams = coordinator._maybe_reread_car_record = nothing
    await coordinator._async_update_data()
    assert _lookout_lines(coordinator) == ["lookout change: exterior.doors.front_right.open_status: CLOSED -> OPEN"]
