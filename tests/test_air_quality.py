"""Outside air quality and pollen: parsing the REST reply, the request, and which sensors a reply calls for."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from polestar_api import discovery
from polestar_api.exceptions import ApiError, FeatureNotAvailableError, is_unsupported_feature_error
from polestar_api.models.air_quality import parse_air_quality, slug
from polestar_api.services import air_quality as service

_spec = importlib.util.spec_from_file_location(
    "air_quality_under_test", Path(__file__).parents[1] / "custom_components/polestar/air_quality.py"
)
aq = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aq)

# The live reply from 5 December 2026 (Australia), unchanged.
LIVE_REPLY = {
    "aqiData": {
        "datetime": 1796464800000,
        "aqi": -1,
        "numLevels": 3,
        "pollutants": [
            {"displayName": "PM2.5", "aqi": -1, "concentration": {"value": "5", "unit": "µg/m³", "level": 1}},
            {"displayName": "NO₂", "fullName": "Nitrogen dioxide", "aqi": -1,
             "concentration": {"value": "6", "unit": "µg/m³", "level": 1}},
            {"displayName": "O₃", "fullName": "Ozone", "aqi": -1,
             "concentration": {"value": "48", "unit": "µg/m³", "level": 1}},
            {"displayName": "PM10", "aqi": -1, "concentration": {"value": "28", "unit": "µg/m³", "level": 1}},
            {"displayName": "CO", "fullName": "Carbon monoxide", "aqi": -1,
             "concentration": {"value": "32", "unit": "µg/m³", "level": 1}},
            {"displayName": "SO₂", "fullName": "Sulfur dioxide", "aqi": -1,
             "concentration": {"value": "2", "unit": "µg/m³", "level": 1}},
        ],
    },
    "pollenData": {
        "numLevels": 6,
        "pollenTypes": [
            {"displayName": "Grass", "overallLevel": 3, "plants": [{"displayName": "Graminales", "level": 3}]}
        ],
    },
    "error": None,
}


def test_parses_the_live_reply():
    report = parse_air_quality(LIVE_REPLY)
    assert report.timestamp_epoch_millis == 1796464800000
    assert report.aqi is None  # -1: no index where the car is
    assert [p.key for p in report.pollutants] == ["pm25", "no2", "o3", "pm10", "co", "so2"]
    no2 = report.pollutant("no2")
    assert (no2.value, no2.unit, no2.level, no2.level_name, no2.full_name, no2.aqi) == (
        6.0, "µg/m³", 1, "good", "Nitrogen dioxide", None,
    )
    assert report.worst_level_name == "good"
    grass = report.pollen_type("grass")
    assert (grass.level, grass.level_name, grass.plants) == (3, "low", (("Graminales", 3),))


def test_levels_and_index():
    reply = {
        "aqiData": {"aqi": 57, "pollutants": [
            {"displayName": "PM2.5", "concentration": {"value": "40", "unit": "µg/m³", "level": 3}},
            {"displayName": "O₃", "concentration": {"value": "", "level": 0}},
        ]},
        "pollenData": {"pollenTypes": [{"displayName": "Birch", "overallLevel": 6}, {"displayName": "Oak", "overallLevel": 1}]},
    }
    report = parse_air_quality(reply)
    assert report.aqi == 57
    assert report.worst_level_name == "bad"
    o3 = report.pollutant("o3")
    assert (o3.value, o3.level, o3.level_name) == (None, None, None)
    assert report.pollen_type("birch").level_name == "very_high"
    assert report.pollen_type("oak").level_name == "none"


@pytest.mark.parametrize("reply", [None, [], {}, {"aqiData": {"aqi": -1, "pollutants": []}, "pollenData": None}])
def test_an_empty_reply_is_none(reply):
    assert parse_air_quality(reply) is None


def test_slug():
    assert [slug(n) for n in ("PM2.5", "NO₂", "O₃", "SO₂", "Grass", "Ragweed")] == [
        "pm25", "no2", "o3", "so2", "grass", "ragweed",
    ]
    reply = {"pollenData": {"pollenTypes": [{"displayName": "Graminales", "overallLevel": 2}]}}
    assert parse_air_quality(reply).pollen[0].key == "grass"


def test_weather_condition_attributes():
    report = parse_air_quality(LIVE_REPLY)
    mu = "\u03bcg/m³"  # Home Assistant's CONCENTRATION_MICROGRAMS_PER_CUBIC_METER
    assert aq.air_quality_attributes(report) == {
        "air_quality": "good",
        "air_quality_time": "2026-12-05T10:00:00+00:00",
        "pm25": 5.0, "pm25_level": "good",
        "no2": 6.0, "no2_level": "good",
        "o3": 48.0, "o3_level": "good",
        "pm10": 28.0, "pm10_level": "good",
        "co": 32.0, "co_level": "good",
        "so2": 2.0, "so2_level": "good",
        "pollutant_unit": mu,
        "pollen_grass": "low",
    }  # no air_quality_index: the provider sent -1
    with_index = parse_air_quality({"aqiData": {"aqi": 12, "pollutants": [
        {"displayName": "PM2.5", "concentration": {"value": "1", "unit": "µg/m³", "level": 2}},
        {"displayName": "CO", "concentration": {"value": "0.3", "unit": "ppm", "level": 1}},
    ]}})
    attrs = aq.air_quality_attributes(with_index)
    assert (attrs["air_quality_index"], attrs["air_quality"]) == (12, "moderate")
    assert (attrs["pm25_unit"], attrs["co_unit"]) == (mu, "ppm") and "pollutant_unit" not in attrs
    assert aq.air_quality_attributes(None) == {}


def test_the_old_air_quality_sensors_are_picked_out_for_removal():
    old = ["outside_air_quality", "outside_air_quality_index", "outside_pm25", "outside_no2", "outside_nh3",
           "pollen_grass", "pollen_planetree"]
    kept = ["outside_temperature", "weather_condition", "pm25_cabin", "battery"]
    assert all(aq.removed_unique_id_suffix(s) for s in old)
    assert not any(aq.removed_unique_id_suffix(s) for s in kept)


def test_discovery_keeps_the_rest_url(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {"c3": {"grpcHost": "cepmobtoken.kr.prod.c3.volvocars.com", "grpcPort": 443,
                           "url": "https://cepmobtoken.kr.prod.c3.volvocars.com"}}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            return FakeResponse()

    monkeypatch.setattr(discovery.httpx, "AsyncClient", FakeClient)
    import asyncio

    endpoint = asyncio.run(discovery.discover_c3_endpoint("token"))
    assert endpoint.rest_url == "https://cepmobtoken.kr.prod.c3.volvocars.com"


class _Connection:
    rest_url = "https://cepmobtoken.kr.prod.c3.volvocars.com"

    async def get_metadata(self, vin=None):
        return {"authorization": "Bearer t", "vin": vin}


def _fake_http(monkeypatch, status: int, body, captured: dict):
    class FakeResponse:
        status_code = status

        def json(self):
            return body

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            captured.update(url=url, headers=headers)
            return FakeResponse()

    monkeypatch.setattr(service.httpx, "AsyncClient", FakeClient)


@pytest.mark.asyncio
async def test_request_goes_to_the_c3_rest_host(monkeypatch):
    captured: dict = {}
    _fake_http(monkeypatch, 200, LIVE_REPLY, captured)
    report = await service.AirQualityServiceClient(_Connection(), "VIN1").get_current()
    assert captured["url"] == "https://cepmobtoken.kr.prod.c3.volvocars.com/air-quality/current-conditions/VIN1"
    assert captured["headers"]["Authorization"] == "Bearer t"
    assert captured["headers"]["vin"] == "VIN1"
    assert report.pollutant("pm10").value == 28.0


@pytest.mark.asyncio
async def test_the_read_is_counted_in_diagnostics(monkeypatch):
    """6 December: the REST read was missing from api_calls, which only counted gRPC methods."""
    from polestar_api import grpc

    _fake_http(monkeypatch, 200, LIVE_REPLY, {})
    before = grpc.CALL_COUNTS["air-quality/current-conditions"]
    await service.AirQualityServiceClient(_Connection(), "VIN1").get_current()
    assert grpc.CALL_COUNTS["air-quality/current-conditions"] == before + 1


@pytest.mark.asyncio
async def test_not_offered_marks_the_fetch_unsupported(monkeypatch):
    _fake_http(monkeypatch, 404, None, {})
    with pytest.raises(FeatureNotAvailableError) as err:
        await service.AirQualityServiceClient(_Connection(), "VIN1").get_current()
    assert is_unsupported_feature_error(err.value)

    _fake_http(monkeypatch, 500, None, {})
    with pytest.raises(ApiError) as err:
        await service.AirQualityServiceClient(_Connection(), "VIN1").get_current()
    assert not is_unsupported_feature_error(err.value)


def test_read_hourly_in_the_slow_tier(monkeypatch):
    from .test_unsupported_entities import FakeRegistry, _load

    module, _ = _load(monkeypatch, FakeRegistry())
    assert module._FETCH_ATTR_LOOKUP["air_quality"] == "get_air_quality"
    assert module._SLOW_FETCH_SECONDS["air_quality"] == 3600.0
    assert "air_quality" not in module._IN_USE_FETCH_SECONDS


def test_weather_condition_state(monkeypatch):
    from types import SimpleNamespace

    from .test_icons import _load_utils

    utils = _load_utils(monkeypatch)
    assert utils.weather_condition(SimpleNamespace(condition_code=2)) == "partly_cloudy"
    assert utils.weather_condition(SimpleNamespace(condition_code=0)) is None
    assert utils.weather_condition(SimpleNamespace(condition_code=6)) is None
    assert utils.weather_condition(None) is None


def test_weather_condition_icons_in_icons_json():
    import json

    icons = json.loads((Path(__file__).parents[1] / "custom_components/polestar/icons.json").read_text())
    weather = icons["entity"]["sensor"]["weather_condition"]
    assert weather["default"] == "mdi:weather-partly-cloudy"
    assert weather["state"] == {
        "cloudy": "mdi:weather-cloudy", "partly_cloudy": "mdi:weather-partly-cloudy", "sunny": "mdi:weather-sunny",
        "rainy": "mdi:weather-rainy", "snowy": "mdi:weather-snowy",
    }
