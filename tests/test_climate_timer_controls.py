"""Controls for a car with one climate timer."""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, time as dt_time

import pytest

from polestar_api.models.common import Weekday
from polestar_api.models.parking_climate_timer import ParkingClimateTimer

from types import SimpleNamespace

from .test_climate_timer_switch import _load_switch
from .test_unsupported_entities import FakeRegistry, FakeVehicle, _load

# A Monday, 11:46
NOW = datetime(2026, 11, 30, 11, 46)
STORED = ParkingClimateTimer(timer_id="a", ready_at_hour=14, ready_at_minute=25, weekdays=(Weekday.SATURDAY,))


def _utils(monkeypatch):
    _load_switch(monkeypatch)
    return sys.modules["_polestar_switch_under_test.utils"]


@pytest.mark.parametrize(("departure", "day"), [(dt_time(11, 50), Weekday.MONDAY), (dt_time(7, 0), Weekday.TUESDAY)])
def test_a_one_off_runs_the_next_time_the_clock_shows_it(monkeypatch, departure, day):
    timer = _utils(monkeypatch).edited_climate_timer(STORED, NOW, departure=departure)

    assert (timer.timer_id, timer.weekdays, timer.activated) == ("a", (day,), False)


def test_only_a_departure_time_starts_a_timer(monkeypatch):
    utils = _utils(monkeypatch)

    with pytest.raises(ValueError, match="departure time first"):
        utils.edited_climate_timer(None, NOW, activated=True)
    timer = utils.edited_climate_timer(None, NOW, departure=dt_time(12, 0))
    assert (timer.activated, timer.repeat, timer.weekdays) == (True, False, (Weekday.MONDAY,))


def test_days_need_repeat_and_one_must_stay(monkeypatch):
    utils = _utils(monkeypatch)

    with pytest.raises(ValueError, match="repeat weekly"):
        utils.edited_climate_timer(STORED, NOW, day=Weekday.MONDAY)
    repeating = utils.edited_climate_timer(STORED, NOW, repeat=True)
    assert repeating.weekdays == (Weekday.SATURDAY,)
    both = utils.edited_climate_timer(repeating, NOW, day=Weekday.MONDAY)
    assert both.weekdays == (Weekday.MONDAY, Weekday.SATURDAY)
    with pytest.raises(ValueError, match="at least one day"):
        utils.edited_climate_timer(repeating, NOW, day=Weekday.SATURDAY, day_selected=False)


async def test_quick_changes_build_on_each_other_before_the_timers_are_read_back(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    sent: list[ParkingClimateTimer] = []

    class Vehicle(FakeVehicle):
        max_climate_timers = 1

        async def set_climate_timer(self, timer):
            await asyncio.sleep(0)
            sent.append(timer)
            return 1

    coordinator = module.PolestarCoordinator(None, Vehicle({}), SimpleNamespace(options={"climate_timers": True}))
    stored = ParkingClimateTimer(
        timer_id="a", ready_at_hour=7, activated=True, repeat=True, weekdays=(Weekday.MONDAY,)
    )
    coordinator.data = SimpleNamespace(climate_timers=[stored])
    coordinator._record_command = lambda *args: None
    coordinator._schedule_background_refresh = lambda *args: None
    coordinator.async_update_listeners = lambda: None

    await asyncio.gather(
        coordinator.async_edit_climate_timer(NOW, day=Weekday.TUESDAY),
        coordinator.async_edit_climate_timer(NOW, day=Weekday.FRIDAY),
    )

    assert sent[-1].weekdays == (Weekday.MONDAY, Weekday.TUESDAY, Weekday.FRIDAY)
    assert coordinator.climate_timer_in_slot(0).weekdays == sent[-1].weekdays
    assert coordinator.climate_timer_in_slot(0).sync_status == "pending"

    # Once the timers read back agree, they are shown again.
    coordinator.data.climate_timers = [sent[-1]]
    assert coordinator.climate_timer_in_slot(0) is sent[-1]
