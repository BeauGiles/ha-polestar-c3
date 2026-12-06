"""Regression test for ClimateServiceClient._parse_digital_twin's wire mapping.

Field 11/12 seat order was originally rear-right-then-rear-left; verified
wrong against a real car's per-seat heating state by
ericyew/unofficial-polestar-api, which found the wire order is actually
front-left, front-right, rear-left, rear-right (i.e. 11 -> rear_left,
12 -> rear_right).
"""

from __future__ import annotations

from polestar_api.codec import encode
from polestar_api.models.climatization import HeatingIntensity
from polestar_api.services.climate import ClimateServiceClient


def _digital_twin_payload(**fields: int | float | bool) -> bytes:
    schema = {name: (num, "int64") for name, num in _FIELD_NUMBERS.items()}
    # Temperatures are doubles.
    schema["current_temperature_celsius"] = (7, "double")
    schema["target_temperature_celsius"] = (8, "double")
    return encode(schema, fields)


_FIELD_NUMBERS = {
    "running_status": 2,
    "time_remaining": 3,
    "front_left_seat": 9,
    "front_right_seat": 10,
    "rear_left_seat": 11,
    "rear_right_seat": 12,
    "steering_wheel": 13,
    "request_type": 15,
    "ventilation": 6,
}


def test_seats_are_not_swapped():
    data = _digital_twin_payload(
        front_left_seat=2,  # LEVEL1
        front_right_seat=3,  # LEVEL2
        rear_left_seat=4,  # LEVEL3
        rear_right_seat=1,  # OFF
    )
    info = ClimateServiceClient._parse_digital_twin(data)

    assert info.front_left_seat == HeatingIntensity.LEVEL1
    assert info.front_right_seat == HeatingIntensity.LEVEL2
    assert info.rear_left_seat == HeatingIntensity.LEVEL3
    assert info.rear_right_seat == HeatingIntensity.OFF


def test_temperatures_are_decoded():
    data = _digital_twin_payload(current_temperature_celsius=21.5, target_temperature_celsius=22.0)
    info = ClimateServiceClient._parse_digital_twin(data)

    assert info.current_temperature_celsius == 21.5
    assert info.target_temperature_celsius == 22.0


def test_missing_optional_fields_are_none():
    data = _digital_twin_payload(time_remaining=5)
    info = ClimateServiceClient._parse_digital_twin(data)

    assert info.current_temperature_celsius is None
    assert info.front_left_seat is None
    assert info.started_at is None
    assert info.ending_at is None


def test_ventilation_is_what_the_climate_does():
    """Field 6 is the car's Ventilation enum: 1 cooling, 2 heating, 3 neutral (fans only)."""
    from polestar_api.models.climate import HeatOrCoolAction

    for value, want in ((1, HeatOrCoolAction.COOLING), (2, HeatOrCoolAction.HEATING), (3, HeatOrCoolAction.VENTILATION_ONLY)):
        info = ClimateServiceClient._parse_digital_twin(_digital_twin_payload(ventilation=value))
        assert info.heat_or_cool_action == want
    # Without it, compare the cabin and target temperatures.
    info = ClimateServiceClient._parse_digital_twin(
        _digital_twin_payload(current_temperature_celsius=30.0, target_temperature_celsius=22.0)
    )
    assert info.heat_or_cool_action == HeatOrCoolAction.COOLING


def test_start_reason_4_is_keep_climate():
    from polestar_api.models.climate import ClimatizationRequestType

    info = ClimateServiceClient._parse_digital_twin(_digital_twin_payload(request_type=4))
    assert info.request_type == ClimatizationRequestType.KEEP_CLIMATE


def test_errors_and_warnings_are_named():
    from polestar_api.codec import encode_packed_varints

    data = _digital_twin_payload(running_status=2) + encode_packed_varints(4, [2, 8, 42]) + encode_packed_varints(5, [2])
    info = ClimateServiceClient._parse_digital_twin(data)
    assert info.errors == ("battery_low", "reached_max_runtime", "error_42")
    assert info.warnings == ("run_time_nearing_limit",)

    # Unpacked repeated values arrive as plain numbers.
    from polestar_api.codec import encode_int32

    info = ClimateServiceClient._parse_digital_twin(encode_int32(4, 3) + encode_int32(4, 6))
    assert info.errors == ("not_connected_to_power", "temporarily_not_available")
    assert ClimateServiceClient._parse_digital_twin(_digital_twin_payload(time_remaining=5)).errors == ()
