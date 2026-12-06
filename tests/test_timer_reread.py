"""When a climate a timer started ends, the timers are read again so a one-off timer shows off without waiting."""

from __future__ import annotations

from types import SimpleNamespace

from polestar_api.models.climate import ClimatizationRequestType

from .test_live_climate import _climate_coordinator

TIMER_RUN = SimpleNamespace(is_active=True, request_type=ClimatizationRequestType.TIMER)
APP_RUN = SimpleNamespace(is_active=True, request_type=ClimatizationRequestType.NOW_FROM_REMOTE)
OFF = SimpleNamespace(is_active=False, request_type=ClimatizationRequestType.UNDEFINED)
ONE_OFF = SimpleNamespace(activated=True, repeat=False)
WEEKLY = SimpleNamespace(activated=True, repeat=True)


def _data(climate, timers):
    return SimpleNamespace(climate=climate, climate_timers=timers)


def _coordinator(monkeypatch):
    coordinator, _ = _climate_coordinator(monkeypatch, OFF)
    coordinator.climate_timers = True
    reads = []
    coordinator._schedule_background_refresh = lambda *attrs: reads.append(attrs)
    return coordinator, reads


def test_timer_climate_ending_rereads_one_off_timers(monkeypatch):
    coordinator, reads = _coordinator(monkeypatch)
    assert coordinator._reread_timers_after_timer_climate(_data(TIMER_RUN, [ONE_OFF]), _data(OFF, [ONE_OFF])) is True
    assert reads == [("climate_timers",)]


def test_no_reread_otherwise(monkeypatch):
    coordinator, reads = _coordinator(monkeypatch)
    check = coordinator._reread_timers_after_timer_climate
    assert check(_data(APP_RUN, [ONE_OFF]), _data(OFF, [ONE_OFF])) is False  # not started by a timer
    assert check(_data(TIMER_RUN, [WEEKLY]), _data(OFF, [WEEKLY])) is False  # weekly timers stay on
    assert check(_data(TIMER_RUN, [ONE_OFF]), _data(TIMER_RUN, [ONE_OFF])) is False  # still running
    assert check(_data(None, [ONE_OFF]), _data(OFF, [ONE_OFF])) is False
    coordinator.climate_timers = False
    assert check(_data(TIMER_RUN, [ONE_OFF]), _data(OFF, [ONE_OFF])) is False  # timers option off
    assert reads == []
