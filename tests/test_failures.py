"""Commands, streams and lookups that fail, and commands that are refused."""

from __future__ import annotations

import ast
import asyncio
from dataclasses import replace
from datetime import time as dt_time
from pathlib import Path
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from grpclib.const import Status
from grpclib.exceptions import GRPCError
from polestar_api.models.charging import BatteryChargeTimer, DailyTime
from polestar_api.models.climatization import HeatingIntensity
from polestar_api.models.invocation import InvocationStatus
from polestar_api.models.parking_climate_timer import ParkingClimateTimerSettings

from .test_last_command import _answer, _coordinator_for

COMPONENT = Path(__file__).parent.parent / "custom_components/polestar"


def _setup(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)
    coordinator._schedule_background_refresh = lambda *attrs: None
    coordinator._climate_started_at = coordinator._early_stop_at = None
    coordinator.climate_preferences = module.ClimateCommandPreferences()
    monkeypatch.setattr(module, "local_utc_offset_minutes", lambda *args: 0)
    return module, coordinator


# ---- climate ------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["start_climate", "stop_climate"])
async def test_climate_commands_are_refused_while_the_car_cannot_take_them(monkeypatch, name):
    module, coordinator = _setup(monkeypatch)
    monkeypatch.setattr(module, "command_blocker", lambda *args: "The car is offline")
    sent = []

    async def send(**kwargs):
        sent.append(kwargs)

    setattr(coordinator.vehicle, name, send)
    coordinator._start_background_task = lambda coro, name: coro.close()  # see test_climate_start_retry.py
    with pytest.raises(Exception, match="offline"):
        await getattr(coordinator, f"async_{name}")()
    assert sent == [] and coordinator.data.last_command.result == "failed"
    assert coordinator._climate_started_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["start_climate", "stop_climate"])
async def test_a_timed_out_climate_command_is_recorded_and_can_be_sent_again(monkeypatch, name):
    module, coordinator = _setup(monkeypatch)
    answers = [TimeoutError(), _answer(InvocationStatus.SUCCESS)]

    async def send(**kwargs):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    setattr(coordinator.vehicle, name, send)
    coordinator._start_background_task = lambda coro, name: coro.close()  # see test_climate_start_retry.py
    command = getattr(coordinator, f"async_{name}")
    with pytest.raises(module.HomeAssistantError, match="timed out"):
        await command()
    assert coordinator.data.last_command.result == "failed"
    await command()
    assert coordinator.data.last_command.result == "success"


# ---- the final outcome --------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_command_the_car_did_not_complete_becomes_failed(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    coordinator._command_failure_listeners = []
    coordinator.hass = SimpleNamespace()
    monkeypatch.setattr(module, "persistent_notification", SimpleNamespace(async_create=lambda *a, **k: None))

    async def send():
        return _answer(InvocationStatus.SENT)

    offline = SimpleNamespace(status=InvocationStatus.CAR_OFFLINE, message="")
    await coordinator.async_run_command(send, error_message="Lock command failed", require_online=False)
    coordinator._handle_invocation_result("Lock", offline)
    last = coordinator.data.last_command
    assert (last.command, last.result) == ("Lock", "failed") and "offline" in last.message

    # A later command is the last one now: an earlier one's outcome doesn't touch it.
    await coordinator.async_run_command(send, error_message="Horn command failed", require_online=False)
    coordinator._handle_invocation_result("Lock", offline)
    assert (coordinator.data.last_command.command, coordinator.data.last_command.result) == ("Horn", "sent")


def test_every_command_with_a_later_outcome_has_its_last_command_name(monkeypatch):
    module, _ = _coordinator_for(monkeypatch)
    source = "".join((COMPONENT / name).read_text() for name in ("coordinator.py", "lock.py", "button.py"))
    for names in module._INVOCATION_COMMANDS.values():
        for name in names:
            assert f'"{name} command failed"' in source or f'"{name} failed"' in source, name
    client = (COMPONENT / "vendor/polestar_api/services/invocation.py").read_text()
    methods = {part.split('"', 1)[0] for part in client.split('self._call("')[1:]}
    assert methods == set(module._INVOCATION_COMMANDS)


# ---- charging schedule --------------------------------------------------------------------------------------------


def _charge_timer(coordinator):
    sent = []

    async def set_charge_timer(timer):
        sent.append(timer)
        return _answer(InvocationStatus.SUCCESS)

    coordinator.vehicle.set_charge_timer = set_charge_timer
    return sent


@pytest.mark.asyncio
async def test_the_schedule_is_not_sent_before_it_has_been_read(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    sent = _charge_timer(coordinator)
    for change in ({"start": dt_time(7, 0)}, {"activated": True}, {"activated": False}):
        with pytest.raises(module.HomeAssistantError, match="hasn't been read"):
            await coordinator.async_set_charge_timer(**change)
    assert sent == []

    await coordinator.async_set_charge_timer(start=dt_time(22, 0), stop=dt_time(6, 0))  # nothing left to lose
    assert (sent[0].start.hour, sent[0].stop.hour, sent[0].activated) == (22, 6, True)


@pytest.mark.asyncio
async def test_a_schedule_change_keeps_the_rest(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    sent = _charge_timer(coordinator)
    timer = BatteryChargeTimer(start=DailyTime(hour=1), stop=DailyTime(hour=2), activated=False)
    coordinator.data = module.PolestarVehicleData(charge_timer=SimpleNamespace(timer=timer))
    await coordinator.async_set_charge_timer(start=dt_time(7, 0))
    assert (sent[0].start.hour, sent[0].stop.hour, sent[0].activated) == (7, 2, False)


@pytest.mark.asyncio
async def test_quick_schedule_changes_build_on_each_other(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    sent = _charge_timer(coordinator)

    def reading(start, stop, activated=False):
        timer = BatteryChargeTimer(start=DailyTime(hour=start), stop=DailyTime(hour=stop), activated=activated)
        coordinator.data = module.PolestarVehicleData(charge_timer=SimpleNamespace(timer=timer))

    reading(9, 15)
    await asyncio.gather(  # nothing has been read back in between
        coordinator.async_set_charge_timer(start=dt_time(11, 0)),
        coordinator.async_set_charge_timer(stop=dt_time(14, 0)),
    )
    reading(11, 15)  # the first change shows up before the second
    await coordinator.async_set_charge_timer(activated=True)
    assert [(t.start.hour, t.stop.hour, t.activated) for t in sent] == [(11, 15, False), (11, 14, False), (11, 14, True)]

    reading(20, 23)  # changed in the app
    await coordinator.async_set_charge_timer(stop=dt_time(22, 0))
    assert (sent[-1].start.hour, sent[-1].stop.hour, sent[-1].activated) == (20, 22, False)


@pytest.mark.asyncio
async def test_a_refused_schedule_change_is_not_built_on(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    timer = BatteryChargeTimer(start=DailyTime(hour=9), stop=DailyTime(hour=15), activated=False)
    coordinator.data = module.PolestarVehicleData(charge_timer=SimpleNamespace(timer=timer))

    async def refused(timer):
        return _answer(InvocationStatus.CAR_OFFLINE)

    coordinator.vehicle.set_charge_timer = refused
    with pytest.raises(module.HomeAssistantError):
        await coordinator.async_set_charge_timer(start=dt_time(11, 0))
    sent = _charge_timer(coordinator)
    await coordinator.async_set_charge_timer(stop=dt_time(14, 0))
    assert (sent[0].start.hour, sent[0].stop.hour) == (9, 14)


@pytest.mark.asyncio
async def test_quick_climate_timer_settings_changes_build_on_each_other(monkeypatch):
    module, coordinator = _setup(monkeypatch)
    sent = []

    async def set_climate_timer_settings(settings):
        sent.append(settings)
        return 1

    coordinator.vehicle.set_climate_timer_settings = set_climate_timer_settings
    change = coordinator.async_change_climate_timer_settings
    await change(lambda s: replace(s, temperature_celsius=22.0))
    assert sent == []  # not read yet

    coordinator.data = module.PolestarVehicleData(climate_timer_settings=ParkingClimateTimerSettings())
    await change(lambda s: replace(s, temperature_celsius=22.0))
    await change(lambda s: replace(s, steering_wheel_heating=HeatingIntensity.LEVEL2))
    assert (sent[-1].temperature_celsius, sent[-1].steering_wheel_heating) == (22.0, HeatingIntensity.LEVEL2)

    async def no_answer(settings):
        raise TimeoutError

    coordinator.vehicle.set_climate_timer_settings = no_answer
    with pytest.raises(module.HomeAssistantError, match="timed out"):
        await change(lambda s: s)
    assert not coordinator._sent_settings["climate_timer_settings"].lock.locked()


# ---- too many requests --------------------------------------------------------------------------------------------


def test_a_stream_waits_out_the_pause_after_too_many_requests_and_never_gives_up(monkeypatch):
    module, coordinator = _coordinator_for(monkeypatch)
    slept = []

    async def sleep(seconds):
        slept.append(seconds)
        if len(slept) == module.STREAM_MAX_RETRIES + 5:
            raise asyncio.CancelledError

    async def refused():
        raise GRPCError(Status.RESOURCE_EXHAUSTED, "slow down")
        yield

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(coordinator._async_run_stream("battery", refused))
    assert min(slept) > 290
    assert coordinator._rate_limit().hits == 1  # one burst


def test_addresses_are_looked_up_at_most_once_a_minute():
    tree = ast.parse((COMPONENT / "sensor.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PolestarLocationAddress")
    node.bases = []
    node.body = [n for n in node.body if getattr(n, "name", "") != "__init__"]
    lookups, clock = [], [5.0]  # just after a restart

    class Refused:
        status = 429

        async def __aenter__(self):
            await asyncio.sleep(0)
            return self

        async def __aexit__(self, *args):
            return None

    def get(*args, **kwargs):
        lookups.append(1)
        return Refused()

    scope = {
        "Any": object, "callback": lambda f: f, "time": SimpleNamespace(monotonic=lambda: clock[0]),
        "geocode": SimpleNamespace(zone_name=lambda *args: None, NOMINATIM_URL=""),
        "async_get_clientsession": lambda hass: SimpleNamespace(get=get),
    }
    exec(compile(ast.Module([node], []), "sensor.py", "exec"), scope)
    address = scope["PolestarLocationAddress"]()
    address.hass = address._cached = address._last_key = address._last_lookup = None
    address._position, address._zones = lambda: (-34.0, 151.0), lambda: []

    async def updates():
        await asyncio.gather(*(address._maybe_geocode() for _ in range(5)))
        clock[0] += 30
        await address._maybe_geocode()
        assert len(lookups) == 1
        clock[0] += 31
        await address._maybe_geocode()

    asyncio.run(updates())
    assert len(lookups) == 2


# ---- changing the account -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("email", "cleared"), [("new@example.test", ["tokens", "unsupported"]), ("old@example.test", [])])
def test_reconfigure_with_another_account_drops_the_old_ones_tokens(email, cleared):
    tree = ast.parse((COMPONENT / "config_flow.py").read_text())
    step = next(n for n in ast.walk(tree) if getattr(n, "name", None) == "async_step_reconfigure")
    step.returns, step.args.args[1].annotation = None, None
    calls = []

    def store(name):
        async def remove():
            calls.append(name)

        return lambda hass, entry_id: SimpleNamespace(remove=remove)

    scope = {"CONF_EMAIL": "email", "CONF_PASSWORD": "password", "CONF_VIN": "vin",
             "HassTokenStore": store("tokens"), "UnsupportedStore": store("unsupported")}
    exec(compile(ast.Module([step], []), "config_flow.py", "exec"), scope)

    async def check(*args):
        return None

    entry = SimpleNamespace(entry_id="1", data={"email": "old@example.test", "vin": "VIN1"})
    flow = SimpleNamespace(
        hass=None, _get_reconfigure_entry=lambda: entry, _async_check_car=check,
        async_update_reload_and_abort=lambda entry, data_updates: calls.append("reload"),
    )
    asyncio.run(scope["async_step_reconfigure"](flow, {"email": email, "password": "x"}))
    assert calls == [*cleared, "reload"]


@pytest.mark.parametrize(("zone", "shown"), [(None, "Away"), ("Work", "Work")])
def test_with_address_lookup_off_nothing_is_sent(zone, shown):
    tree = ast.parse((COMPONENT / "sensor.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PolestarLocationAddress")
    node.bases = []
    node.body = [n for n in node.body if getattr(n, "name", "") != "__init__"]

    def session(hass):
        raise AssertionError("looked an address up")

    scope = {
        "Any": object, "callback": lambda f: f, "AWAY": "Away", "async_get_clientsession": session,
        "geocode": SimpleNamespace(zone_name=lambda *args: zone),
    }
    exec(compile(ast.Module([node], []), "sensor.py", "exec"), scope)
    address = scope["PolestarLocationAddress"]()
    address.coordinator = SimpleNamespace(zone_only=False, address_lookup=False)
    address.async_write_ha_state = lambda: None
    address._position, address._zones = lambda: (-34.0, 151.0), lambda: []

    asyncio.run(address._maybe_geocode())
    assert address._cached == shown


@pytest.mark.parametrize(("usage", "parked_at", "shown"), [
    (False, -34.0, "2026-11-28T02:47:43+00:00"),
    (True, -34.0, None),  # driving: the parked spot is the one it left
    (False, -33.9, None),  # just after a trip: the address is of somewhere else
])
def test_parked_since_is_only_given_for_the_spot_the_address_is_of(usage, parked_at, shown):
    tree = ast.parse((COMPONENT / "sensor.py").read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PolestarLocationAddress")
    node.bases = []
    node.body = [n for n in node.body if getattr(n, "name", "") != "__init__"]
    scope = {
        "Any": object, "callback": lambda f: f, "datetime": datetime, "UTC": UTC, "MOVED_METRES": 200.0,
        "driving": lambda mode: mode,
        "geocode": SimpleNamespace(distance_m=lambda a, b, c, d: abs(a - c) * 111_000),
    }
    exec(compile(ast.Module([node], []), "sensor.py", "exec"), scope)
    address = scope["PolestarLocationAddress"]()
    parked = SimpleNamespace(
        coordinate=SimpleNamespace(latitude=parked_at, longitude=151.0),
        timestamp=SimpleNamespace(seconds=1795834063),
    )
    address.coordinator = SimpleNamespace(
        data=SimpleNamespace(parked_location=parked, availability=SimpleNamespace(usage_mode=usage))
    )
    address._cached_attrs, address._position = {"zone": "Work"}, lambda: (-34.0, 151.0)

    assert address.extra_state_attributes.get("parked_since") == shown
    assert address.extra_state_attributes["zone"] == "Work"
