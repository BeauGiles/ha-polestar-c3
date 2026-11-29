"""Weather condition at the car, and the offered update's install time and scheduling rules."""

from polestar_api.models.ota import CarSoftwareInfo
from polestar_api.models.weather import WeatherReport

from .test_climate_sync import utils  # noqa: F401  (the utils.py loader fixture)


def _var(field: int, value: int) -> bytes:
    out = bytearray([field << 3])
    while True:
        b = value & 0x7F
        value >>= 7
        out.append(b | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _len(field: int, payload: bytes) -> bytes:
    return bytes([(field << 3) | 2, len(payload)]) + payload


def test_weather_condition_is_decoded_and_named(utils):
    report = WeatherReport.from_bytes(_var(1, 1795854661528) + _var(3, 4))
    assert report.condition_code == 4
    attrs = utils.weather_attributes(report)
    assert attrs["condition_code"] == 4 and attrs["condition"] == "Rainy"
    assert attrs["source"] == "weather service"
    assert utils.weather_attributes(WeatherReport(condition_code=2))["condition"] == "Partly cloudy"
    # Not sent, or a code the app doesn't name.
    assert "condition" not in utils.weather_attributes(WeatherReport(timestamp_epoch_millis=1795854661528))
    assert utils.weather_attributes(WeatherReport(condition_code=9)) == {"condition_code": 9, "condition": None}
    assert utils.weather_attributes(None) == {}


def test_install_time_and_scheduling_rules(utils):
    data = (_var(4, 9) + _len(5, _var(1, 5400)) + _len(6, b"5.2.16")
            + _len(9, _len(1, _var(1, 600)) + _len(2, _var(1, 7 * 86400)) + _len(3, _var(1, 1800))))
    software = CarSoftwareInfo.from_bytes(data)
    assert software.estimated_installation_time.seconds == 5400
    assert utils.install_time_attributes(software) == {
        "estimated_install_minutes": 90,
        "earliest_schedule_minutes_ahead": 10,
        "latest_schedule_minutes_ahead": 10080,
        "reschedule_limit_minutes": 30,
    }
    assert utils.install_time_attributes(CarSoftwareInfo.from_bytes(_var(4, 9) + _len(6, b"5.2.16"))) == {}
    assert utils.install_time_attributes(None) == {}
