"""The diagnostics event history: what is recorded, and how much is kept."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_PATH = Path(__file__).resolve().parents[1] / "custom_components/polestar/events.py"
_spec = importlib.util.spec_from_file_location("polestar_events_under_test", _PATH)
events = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = events
_spec.loader.exec_module(events)


def test_keeps_at_most_max_events_dropping_the_oldest():
    history = events.EventHistory(max_events=3, max_age=1e9)
    for n in range(5):
        history.add(f"event {n}", now=1000.0 + n)
    lines = history.lines(now=1010.0)
    assert [line.split(" ", 1)[1] for line in lines] == ["event 2", "event 3", "event 4"]


def test_drops_events_older_than_max_age():
    history = events.EventHistory(max_events=100, max_age=60)
    history.add("old", now=1000.0)
    history.add("new", now=1050.0)
    assert [line.split(" ", 1)[1] for line in history.lines(now=1070.0)] == ["new"]
    assert len(history) == 1


def test_defaults_are_a_day_and_5000_lines():
    assert events.MAX_EVENTS == 5000
    assert events.MAX_AGE_SECONDS == 24 * 60 * 60


def test_lines_start_with_a_local_iso_time():
    history = events.EventHistory()
    history.add("availability stream: subscribing", now=1797567890.0)
    stamp, text = history.lines(now=1797567900.0)[0].split(" ", 1)
    assert "T" in stamp and text == "availability stream: subscribing"


def _shared(name):
    import importlib.util
    import sys
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "custom_components/polestar" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_shared_under_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_only_unusual_stream_connects_and_closes_are_logged():
    log = _shared("events").StreamLog()
    assert log.opened("battery") is True  # the first
    assert log.closed("battery", 120) is False
    assert log.opened("battery") is False and log.closed("battery", 120) is False  # routine
    assert log.closed("battery", 22) is True and log.opened("battery") is True  # early, then back
    assert log.closed("battery", 120) is False
    log.failed("battery")
    assert log.opened("battery") is True
    assert log.opened("exterior") is True  # each stream on its own


def test_unmapped_field_changes_are_logged_without_values_that_could_identify():
    watch = _shared("events").FieldWatch()
    assert watch.changes("battery", {}) == []  # the baseline
    assert watch.changes("battery", {"unknown_32": 1}) == ["unmapped field battery.unknown_32: not sent -> 1"]
    assert watch.changes("battery", {"unknown_32": 1}) == []
    assert watch.changes("battery", {}) == ["unmapped field battery.unknown_32: 1 -> not sent"]
    assert watch.changes("battery", {"mode": "CHARGING_MODE_X"}) == [
        "unmapped field battery.mode: not sent -> CHARGING_MODE_X"
    ]
    secret = watch.changes("battery", {"mode": "YV1ABCDEFGH123456", "place": -3387654, "raw": b"abc"})
    assert len(secret) == 3 and not any(s in str(secret) for s in ("YV1", "3387654", "abc"))
    lines = [line for n in range(60) for line in watch.changes("clock", {"t": n})]
    assert len(lines) == 20 and lines[-1].endswith("(further changes not listed)")


def test_a_short_trip_counts_only_once_the_odometer_moves():
    trips = _shared("trips")
    watch = trips.TripWatch()
    watch.started(0, 1000)
    assert watch.ended(25, 1000) is False
    assert watch.moved(26, 1000) is False
    assert watch.moved(30, 1100) is True and watch.moved(31, 1100) is False  # once
    watch.started(100, 1100)
    assert watch.ended(110, 1200) is True  # moved already
    watch.started(200, 1200)
    assert watch.ended(300, 1200) is True  # a long one always counts
    watch.started(400, None)
    assert watch.ended(405, None) is True  # odometer unknown
    assert trips.TripWatch().ended(5, 1200) is True  # the start was missed
    watch.started(500, 1200)
    assert watch.ended(510, 1200) is False
    assert watch.moved(811, 1300) is False  # too late to belong to it
    # Two short ones in a row, the odometer arriving during the second
    watch.started(900, 1300)
    assert watch.ended(910, 1300) is False
    watch.started(915, 1400)
    assert watch.ended(920, 1400) is True
