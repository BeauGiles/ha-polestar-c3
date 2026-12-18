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
