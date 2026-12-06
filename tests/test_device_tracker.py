"""The location trackers don't force a state write on every coordinator update."""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from .test_unsupported_entities import FakeRegistry, _load, _stub

PACKAGE = "_polestar_unsupported_under_test"


class FakeTrackerEntity:
    """Mirrors Home Assistant's TrackerEntity.force_update."""

    should_poll = False

    @property
    def force_update(self) -> bool:
        return not self.should_poll


@dataclass(frozen=True, kw_only=True)
class FakeEntityDescription:
    key: str
    translation_key: str | None = None


def _load_tracker(monkeypatch):
    _load(monkeypatch, FakeRegistry())
    _stub(monkeypatch, "homeassistant.components")
    _stub(
        monkeypatch,
        "homeassistant.components.device_tracker",
        SourceType=SimpleNamespace(GPS="gps"),
        TrackerEntity=FakeTrackerEntity,
    )
    _stub(monkeypatch, "homeassistant.helpers.entity", EntityDescription=FakeEntityDescription)
    _stub(monkeypatch, "homeassistant.config_entries", ConfigEntry=object)
    _stub(monkeypatch, "homeassistant.helpers.entity_platform", AddEntitiesCallback=object)
    path = Path(__file__).parents[1] / "custom_components" / "polestar" / "device_tracker.py"
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.device_tracker", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, f"{PACKAGE}.device_tracker", module)
    spec.loader.exec_module(module)
    return module


def test_trackers_do_not_force_update(monkeypatch):
    module = _load_tracker(monkeypatch)
    coordinator = SimpleNamespace(vehicle=SimpleNamespace(vin="TESTVIN"), data=None)
    for description in module.TRACKERS:
        tracker = module.PolestarDeviceTracker(coordinator, description)
        assert tracker.force_update is False, description.key
