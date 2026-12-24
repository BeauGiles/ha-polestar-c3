"""The installed software version comes from the car record, not the offered OTA update (upstream #43)."""

from types import SimpleNamespace

from polestar_api.models.ota import CarSoftwareInfo, SoftwareState

from .test_unsupported_entities import FakeRegistry, _load


def _cache(module, installed, software, cached=None):
    holder = SimpleNamespace(vehicle=SimpleNamespace(installed_software_version=installed),
                             _installed_version_cache=cached)
    module.PolestarCoordinator._update_installed_version_cache(holder, software)
    return holder._installed_version_cache


def test_an_offered_update_does_not_count_as_installed(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    offered = CarSoftwareInfo(new_sw_version="4.3.0", state=SoftwareState.DOWNLOAD_READY)
    # As in #43: a Polestar 4 on 4.2.11 with 4.3.0 offered.
    assert _cache(module, "4.2.11", offered) == "4.2.11"


def test_the_car_record_wins_over_an_old_cache(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    # Installed in the car without OTA ever saying "completed": the re-read car record updates it.
    assert _cache(module, "5.2.16", None, cached="5.1.9") == "5.2.16"


def test_ota_is_used_only_without_a_car_record_version(monkeypatch):
    module, _ = _load(monkeypatch, FakeRegistry())
    done = CarSoftwareInfo(new_sw_version="5.2.16", state=SoftwareState.INSTALLATION_COMPLETED)
    assert _cache(module, None, done) == "5.2.16"
    pending = CarSoftwareInfo(new_sw_version="5.2.16", state=SoftwareState.DOWNLOAD_READY)
    assert _cache(module, None, pending, cached="5.1.9") == "5.1.9"


def test_the_device_page_never_shows_the_offered_version(monkeypatch):
    import sys

    _load(monkeypatch, FakeRegistry())
    entity = sys.modules["_polestar_unsupported_under_test.entity"]
    monkeypatch.setattr(entity, "DeviceInfo", dict)
    offered = SimpleNamespace(software=CarSoftwareInfo(new_sw_version="4.3.0", state=SoftwareState.DOWNLOAD_READY))
    car = SimpleNamespace(vin="TESTVIN0000123456", model_name="Polestar 4", model_year="2026")
    for installed in (None, "4.2.11"):
        holder = SimpleNamespace(_vehicle=car, coordinator=SimpleNamespace(installed_version_cache=installed, data=offered))
        assert entity.PolestarEntity.device_info.fget(holder)["sw_version"] == installed


def test_a_downloaded_or_scheduled_update_can_be_installed():
    # Home Assistant refuses Install while an update is in progress.
    import ast
    from pathlib import Path

    source = (Path(__file__).parents[1] / "custom_components/polestar/update.py").read_text()
    states = next(node.value for node in ast.parse(source).body
                  if isinstance(node, ast.Assign) and node.targets[0].id == "_IN_PROGRESS_STATES")
    assert {item.attr for item in states.elts} == {
        "DOWNLOAD_STARTED", "INSTALLATION_INITIATED", "INSTALLATION_STARTED", "INSTALLATION_SCHEDULE_TRIGGERED",
    }
