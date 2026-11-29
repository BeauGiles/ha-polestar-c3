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
